"""Split the AI-generated stills into a clean background and movable layers.

The stills share one scene, so what a hand hides in one still is visible in another.
Writes stills/layers/*.png. Needs opencv-python-headless and scipy.
"""
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage as nd

ROOT = Path(__file__).parent
W, H = 1280, 720


def load(name):
    im = cv2.imread(str(ROOT / "stills" / f"{name}.png"))
    s = max(W / im.shape[1], H / im.shape[0])
    im = cv2.resize(im, (round(im.shape[1] * s), round(im.shape[0] * s)), interpolation=cv2.INTER_AREA)
    y, x = (im.shape[0] - H) // 2, (im.shape[1] - W) // 2
    return im[y:y + H, x:x + W]


def poly(*pts):
    m = np.zeros((H, W), np.uint8)
    cv2.fillPoly(m, [np.array(pts, np.int32)], 1)
    return m.astype(bool)


def mask(im, area, pen=False, keep=1):
    """Pixels in `area` that differ from the gray-blue blanket: skin, cap, wipe, sleeve or pen."""
    b, g, r = [c.astype(int) for c in cv2.split(cv2.GaussianBlur(im, (0, 0), 1.0))]
    light = (r + g + b) / 3
    # The sleeve is much darker than its shadow; smoothing drops the shadow's ragged edge.
    disc = lambda n: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))
    dark = np.pad((cv2.GaussianBlur(light.astype(np.float32), (0, 0), 2) < 38).astype(np.uint8), 40, mode="edge")
    dark = cv2.morphologyEx(cv2.morphologyEx(dark, cv2.MORPH_CLOSE, disc(9)), cv2.MORPH_OPEN, disc(41))
    m = (r - b > 16) | dark[40:-40, 40:-40].astype(bool)
    if pen:
        m |= b - r > 18
    m &= area
    m = nd.binary_closing(np.pad(m, 8, mode="edge"), iterations=4)[8:-8, 8:-8] & area
    m = nd.binary_opening(m, iterations=1)
    lab, n = nd.label(m)
    if n > keep:
        m = np.isin(lab, np.argsort(nd.sum(m, lab, range(1, n + 1)))[-keep:] + 1)
    # Fill pinholes only: real gaps between fingers must stay open.
    holes, n = nd.label(~m)
    for i, size in enumerate(nd.sum(~m, holes, range(1, n + 1)), 1):
        if size < 250:
            m |= holes == i
    return m


def sprite(im, m, grow=0):
    m = nd.binary_erosion(m, iterations=1, border_value=1) if grow == 0 else m
    a = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 0.9)
    return np.dstack([im, (a * 255).astype(np.uint8)])


if __name__ == "__main__":
    out = ROOT / "stills" / "layers"
    out.mkdir(exist_ok=True)
    s = {k: load(k) for k in ("ready", "scrub", "dry", "touch", "pen")}
    m = {
        "hand_wipe": mask(s["scrub"], poly((742, 140), (900, 130), (1060, 160), (1280, 470), (1280, 720), (900, 720), (740, 420))),
        "hand_pen": mask(s["pen"], poly((752, 160), (1050, 60), (1150, 90), (1085, 200), (1280, 440), (1280, 720), (980, 720), (820, 330), (752, 225)), pen=True),
        "rest": mask(s["dry"], poly((820, 370), (1080, 370), (1280, 650), (1280, 720), (820, 720))),
        "wipe": mask(s["dry"], poly((910, 150), (1120, 150), (1165, 350), (930, 360))),
        "pen": mask(s["dry"], poly((1130, 180), (1190, 180), (1280, 380), (1280, 420), (1220, 420)), pen=True),
        "left": mask(s["dry"], poly((150, 720), (330, 560), (455, 440), (470, 290), (600, 270), (720, 100), (775, 110), (775, 270), (720, 480), (520, 720))),
    }
    for k, v in m.items():
        ys, xs = np.nonzero(v)
        print(k, v.sum(), (xs.min(), ys.min(), xs.max(), ys.max()))
    src = {"hand_wipe": "scrub", "hand_pen": "pen"}
    for k, v in m.items():
        cv2.imwrite(str(out / f"{k}.png"), sprite(s[src.get(k, "dry")], v))
    np.savez_compressed(out / "masks.npz", **m)
