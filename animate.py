"""Stop motion poses made by moving layers cut from the AI-generated stills."""
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage as nd

from layers import H, W, load, poly, sprite

ROOT = Path(__file__).parent
PINCH = (690, 322)   # where the fingers hold the line
ELBOW = (1420, 900)  # the right arm swings from here, outside the picture


def grow(a, n):
    return cv2.dilate(a.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))).astype(bool)


def blur_known(im, known, sigma):
    """Blur that only averages known pixels, and how much was known around each one."""
    k = known.astype(np.float32)
    w = cv2.GaussianBlur(k, (0, 0), sigma)
    return cv2.GaussianBlur(im.astype(np.float32) * k[..., None], (0, 0), sigma) / np.maximum(w, 1e-6)[..., None], w


def rebuild(im, hole, blanket):
    """Fill `hole` with blanket: smooth light from around it, fabric texture from a clear patch."""
    known = blanket & ~hole
    low = blur_known(im, known, 90)[0]
    for sigma in (45, 22, 11):
        finer, w = blur_known(im, known, sigma)
        t = np.clip(w * 2.2, 0, 1)[..., None]
        low = finer * t + low * (1 - t)
    low = cv2.GaussianBlur(low, (0, 0), 6)
    # Texture is laid down as many small overlapping swatches, so no pattern repeats.
    patch = im[530:705, 610:800].astype(np.float32)
    patch -= cv2.GaussianBlur(patch, (0, 0), 10)
    rng, n = np.random.default_rng(7), 72
    window = np.outer(np.hanning(n), np.hanning(n)).astype(np.float32)[..., None]
    tex, power = np.zeros((H + n, W + n, 3), np.float32), np.full((H + n, W + n, 1), 1e-4, np.float32)
    for y in range(0, H, n // 3):
        for x in range(0, W, n // 3):
            py, px = rng.integers(patch.shape[0] - n), rng.integers(patch.shape[1] - n)
            tex[y:y + n, x:x + n] += patch[py:py + n, px:px + n] * window
            power[y:y + n, x:x + n] += window ** 2
    tex = (tex / np.sqrt(power))[n // 2:n // 2 + H, n // 2:n // 2 + W]
    a = cv2.GaussianBlur(grow(hole, 5).astype(np.float32), (0, 0), 3)[..., None]
    return im * (1 - a) + (low + tex) * a


@lru_cache(1)
def parts():
    m = dict(np.load(ROOT / "stills" / "layers" / "masks.npz"))
    s = {k: load(k) for k in ("scrub", "dry", "touch", "pen")}
    cap = m["left"] & poly((690, 100), (790, 100), (790, 300), (694, 320), (684, 312))
    hole = grow(m["rest"], 45) | grow(m["wipe"], 31) | grow(m["pen"], 25) | grow(cap, 23)
    hole &= ~grow(m["left"] & ~cap, 3)
    bear = poly((0, 0), (460, 0), (460, 330), (330, 720), (0, 720))
    plate = rebuild(s["dry"], hole, ~(bear | grow(m["left"], 15)))
    b, g, r = [c.astype(int) for c in cv2.split(s["scrub"])]
    red = nd.binary_dilation((r > 140) & (g < 95) & (b < 95), iterations=2)
    wipe_hand = m["hand_wipe"] & ~(red & poly((700, 150), (749, 150), (749, 290), (700, 290)))
    b, g, r = [c.astype(int) for c in cv2.split(s["pen"])]
    red = nd.binary_dilation((r > 140) & (g < 80) & (b < 80), iterations=2)
    pen_hand = m["hand_pen"] & ~(red & poly((700, 150), (772, 150), (772, 290), (700, 290)))
    near = poly((330, 720), (420, 480), (455, 330), (600, 270), (740, 215), (880, 215), (880, 380), (720, 480), (560, 720))
    return {"plate": plate, "cap": sprite(s["dry"], cap),
            "hand_wipe": sprite(s["scrub"], wipe_hand), "hand_pen": sprite(s["pen"], pen_hand),
            "wipe": sprite(s["dry"], m["wipe"]), "pen": sprite(s["dry"], m["pen"]),
            "touch": s["touch"], "near": cv2.GaussianBlur(near.astype(np.float32), (0, 0), 9)[..., None]}


def put(frame, layer, about=(0, 0), turn=0, dx=0, dy=0, shadow=(8, 12, 12, .34)):
    M = cv2.getRotationMatrix2D(about, turn, 1)
    M[:, 2] += (dx, dy)
    # Repeating the edge keeps the sleeve joined to the side of the picture.
    moved = cv2.warpAffine(layer, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    a = moved[..., 3:].astype(np.float32) / 255
    sx, sy, soft, strength = shadow
    sh = cv2.GaussianBlur(cv2.warpAffine(a, np.float32([[1, 0, sx], [0, 1, sy]]), (W, H), borderMode=cv2.BORDER_REPLICATE), (0, 0), soft)
    frame = frame * (1 - strength * sh[..., None])
    return frame * (1 - a) + moved[..., :3] * a


@lru_cache(None)
def pose(cap=0, cap_dy=0, wipe_down=True, pen_down=True, wipe_hand=None, pen_hand=None, touching=False):
    """One photo. Hands are (dx, dy, turn) from where they are in the original still."""
    p = parts()
    f = p["plate"].astype(np.float32)
    flat = (2, 4, 4, .4)
    if wipe_down:
        f = put(f, p["wipe"], shadow=flat)
    if pen_down:
        f = put(f, p["pen"], shadow=flat)
    if touching:
        f = f * (1 - p["near"]) + p["touch"] * p["near"]
    else:
        f = put(f, p["cap"], PINCH, cap, 0, cap_dy)
    if wipe_hand:
        f = put(f, p["hand_wipe"], ELBOW, wipe_hand[2], *wipe_hand[:2])
    if pen_hand:
        f = put(f, p["hand_pen"], ELBOW, pen_hand[2], *pen_hand[:2])
    return f.clip(0, 255).astype(np.uint8)


# The scrubbing loop: cloth on the cap, hand lower, hand a bit higher.
HELD = dict(wipe_down=False, cap_dy=7)
SCRUB = [dict(HELD, cap=-10, wipe_hand=(0, 0, 0)), dict(HELD, cap=-8, wipe_hand=(-3, 16, .3)),
         dict(HELD, cap=-11, wipe_hand=(3, -11, -.3))]
# Reaching in: off screen, over the folded cloth, then across to the cap.
REACH = [dict(wipe_hand=(480, 230, 0)), dict(wipe_down=False, wipe_hand=(300, 90, 0)), dict(wipe_down=False, wipe_hand=(205, 35, 0)),
         dict(wipe_down=False, wipe_hand=(130, 5, 0)), dict(wipe_down=False, cap=-4, wipe_hand=(55, -6, 0))]
# Holding still to dry, with the tiny movements a real hand makes.
DRY = [dict(cap=0), dict(cap=1), dict(cap=0, cap_dy=1), dict(cap=-1)]
LOWER = [dict(cap=-9), dict(cap=-19, cap_dy=4), dict(cap=-28, cap_dy=9)]
TOUCH = [dict(touching=True)]
PEN_IN = [dict(pen_down=False, pen_hand=(330, 170, 0)), dict(pen_down=False, cap=-4, pen_hand=(190, 70, 0)),
          dict(pen_down=False, cap=-8, pen_hand=(80, 15, 0))]
PEN = [dict(pen_down=False, cap=-12, cap_dy=20, pen_hand=(0, 0, 0)), dict(pen_down=False, cap=-13, cap_dy=20, pen_hand=(-1, 3, .2)),
       dict(pen_down=False, cap=-11, cap_dy=19, pen_hand=(1, -2, -.2))]
