"""Build the four practice clips from AI-generated stills.

Hard cuts only: no fades and no motion, so every segment length is exact.
Writes clips/<name>.mp4 (analysis source) and site/videos/<name>.mp4 (web copy).
"""
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).parent
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
FPS = 30

# (still, seconds). This file is never sent to the model.
TIMELINES = {
    "clean": [("ready", 3), ("scrub", 17), ("dry", 17), ("pen", 3)],
    "short_scrub": [("ready", 6), ("scrub", 8), ("dry", 18), ("pen", 8)],
    "short_dry": [("ready", 4), ("scrub", 17), ("dry", 7), ("pen", 12)],
    "cap_touch": [("ready", 3), ("scrub", 16), ("dry", 16), ("touch", 3), ("pen", 2)],
}


def build(name: str) -> str:
    segments = TIMELINES[name]
    cmd = [FFMPEG, "-y", "-loglevel", "error"]
    for still, seconds in segments:
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", str(seconds),
                "-i", str(ROOT / "stills" / f"{still}.png")]
    # Scale until the frame is covered, then crop the few spare pixels: no stretching.
    fit = ("scale=1280:720:force_original_aspect_ratio=increase:flags=lanczos,"
           "crop=1280:720,setsar=1,format=yuv420p")
    parts = [f"[{i}:v]{fit}[v{i}]" for i in range(len(segments))]
    joined = "".join(f"[v{i}]" for i in range(len(segments)))
    graph = ";".join(parts) + f";{joined}concat=n={len(segments)}:v=1:a=0[out]"
    clip = ROOT / "clips" / f"{name}.mp4"
    clip.parent.mkdir(exist_ok=True)
    subprocess.run(cmd + ["-filter_complex", graph, "-map", "[out]", "-an",
                          "-map_metadata", "-1", "-r", str(FPS), "-c:v", "libx264",
                          "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "veryfast",
                          str(clip)], check=True)
    web = ROOT / "site" / "videos" / f"{name}.mp4"
    web.parent.mkdir(parents=True, exist_ok=True)
    # -an drops audio; -map_metadata -1 drops all metadata, including location.
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(clip), "-an",
                    "-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "copy",
                    "-fflags", "+bitexact", "-movflags", "+faststart", str(web)], check=True)
    return f"{name}: {sum(s for _, s in segments)}s, {web.stat().st_size / 1e6:.2f} MB"


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        for line in pool.map(build, TIMELINES):
            print(line)
