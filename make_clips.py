"""Build the four stop motion clips, and a separate soft sound track for each.

The poses come from animate.py. Segment lengths are exact: scrubbing starts with the
first pose where the cloth is on the cap, and drying starts when the cloth leaves it.
Writes clips/<name>.mp4 (analysis source), site/videos/<name>.mp4 (silent, smaller web copy)
and site/sounds/<name>.m4a.
"""
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from scipy.signal import butter, sosfilt

import animate as A

ROOT = Path(__file__).parent
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
FPS, RATE = 30, 44100

# (part, seconds). This file is never sent to the model.
TIMELINES = {
    "clean": [("ready", 3), ("scrub", 17), ("dry", 17), ("pen", 3)],
    "short_scrub": [("ready", 6), ("scrub", 8), ("dry", 18), ("pen", 8)],
    "short_dry": [("ready", 4), ("scrub", 17), ("dry", 7), ("pen", 12)],
    "cap_touch": [("ready", 3), ("scrub", 16), ("dry", 16), ("touch", 3), ("pen", 2)],
}


def loop(poses, frames, hold):
    return [(poses[(f // hold) % len(poses)], f % hold == 0) for f in range(frames)]


def storyboard(name):
    """One (pose, sound or None) for every video frame."""
    board, parts = [], TIMELINES[name]
    for i, (part, seconds) in enumerate(parts):
        n = seconds * FPS
        after = parts[i + 1][0] if i + 1 < len(parts) else None
        lead_in = {"scrub": A.REACH, "pen": A.PEN_IN, "touch": A.LOWER}.get(after, []) if part in ("ready", "dry") else []
        lead_out = A.REACH[::-1] if part == "dry" else []
        out = [(p, "cloth" if f == 0 else None) for p in lead_out for f in range(6)]
        into = [(p, "cloth" if f == 0 and after == "scrub" else None) for p in lead_in for f in range(6)]
        middle = n - len(out) - len(into)
        if part == "scrub":
            body = [(p, "rub" if new else None) for p, new in loop(A.SCRUB, middle, 6)]
        elif part == "pen":
            body = [(p, None) for p, _ in loop(A.PEN, middle, 9)]
            body[0] = (body[0][0], "click")
        elif part == "touch":
            body = [(A.TOUCH[0], "touch" if f == 0 else None) for f in range(middle)]
        else:
            body = [(p, None) for p, _ in loop(A.DRY, middle, 15)]
        board += out + body + into
    return board


def band(x, low, high):
    return sosfilt(butter(2, [low, high], "band", fs=RATE, output="sos"), x)


def soundtrack(board, seed):
    rng = np.random.default_rng(seed)
    n = len(board) * RATE // FPS
    noise = lambda k: rng.standard_normal(k)
    # A quiet room, slowly breathing.
    room = band(noise(n), 60, 420) * .010 * (1 + .25 * np.sin(np.arange(n) / RATE * .9))
    track, stroke = room, 0
    for f, (_, sound) in enumerate(board):
        if not sound:
            continue
        at = f * RATE // FPS
        if sound == "rub":  # cloth on plastic; each stroke a little different
            k = int(RATE * rng.uniform(.17, .23))
            low = (700, 1100, 900)[stroke % 3] * rng.uniform(.9, 1.1)
            s = band(noise(k), low, low * 4.2) * np.sin(np.linspace(0, np.pi, k)) ** 1.4 * rng.uniform(.045, .075)
            stroke += 1
        elif sound == "cloth":
            k = int(RATE * .22)
            s = band(noise(k), 500, 3200) * np.exp(-np.linspace(0, 5, k)) * np.minimum(1, np.arange(k) / 900) * rng.uniform(.03, .06)
        elif sound == "touch":  # a soft landing on the blanket
            k = int(RATE * .3)
            t = np.arange(k) / RATE
            s = np.sin(2 * np.pi * 95 * t) * np.exp(-t * 26) * .22 + band(noise(k), 300, 1800) * np.exp(-t * 18) * .09
        else:
            k = int(RATE * .05)
            t = np.arange(k) / RATE
            s = (np.sin(2 * np.pi * 2100 * t) * .06 + band(noise(k), 1500, 6000) * .08) * np.exp(-t * 130)
        end = min(n, at + k)
        track[at:end] += s[:end - at]
    fade = int(RATE * .4)
    track[:fade] *= np.linspace(0, 1, fade)
    track[-fade:] *= np.linspace(1, 0, fade)
    return (np.clip(track * 2.2, -1, 1) * 32767).astype("<i2").tobytes()


def run(args, data):
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", *args], input=data, check=True)


def build(name):
    board = storyboard(name)
    clip = ROOT / "clips" / f"{name}.mp4"
    web = ROOT / "site" / "videos" / f"{name}.mp4"
    sound = ROOT / "site" / "sounds" / f"{name}.m4a"
    for path in (clip, web, sound):
        path.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen([FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "1280x720",
                            "-r", str(FPS), "-i", "-", "-an", "-map_metadata", "-1", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "-crf", "21", "-preset", "veryfast", "-g", "30", str(clip)], stdin=subprocess.PIPE)
    for p, _ in board:
        enc.stdin.write(A.pose(**p).tobytes())
    enc.stdin.close()
    assert enc.wait() == 0
    # -an drops audio; -map_metadata -1 drops all metadata, including location.
    run(["-i", str(clip), "-an", "-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", "-crf", "25", "-preset", "slow", "-g", "120", "-threads", "2",
         "-fflags", "+bitexact", "-movflags", "+faststart", str(web)], None)
    run(["-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-map_metadata", "-1", "-c:a", "aac", "-b:a", "80k",
         "-fflags", "+bitexact", "-movflags", "+faststart", str(sound)], soundtrack(board, list(TIMELINES).index(name)))
    return f"{name}: {len(board) / FPS:g}s, {web.stat().st_size / 1e6:.2f} MB video, {sound.stat().st_size / 1e3:.0f} KB sound"


if __name__ == "__main__":
    with ProcessPoolExecutor(2) as pool:
        for line in pool.map(build, TIMELINES):
            print(line)
