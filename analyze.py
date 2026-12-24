"""Send one clip's frames to Claude and save its observations.

Usage: python analyze.py cap_touch [clean ...]

The model sees the frames and SKILL.md only. It never sees the clip name,
labels.json or the pass/fail rules.
"""
import base64
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

import anthropic
import imageio_ffmpeg
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).parent
MODEL = "claude-sonnet-5-6"
SECONDS_PER_FRAME = 0.5
MAX_TOKENS = 16000
TIMEOUT_S = 240
# USD per million tokens, from the Claude Sonnet 5.6 docs page, checked 2026-12-23.
PRICE_IN, PRICE_OUT = 2.00, 10.00
SPEND_LIMIT_USD = 5.00
LEDGER = ROOT / "results" / "spend.jsonl"

Status = Literal["seen", "not_seen", "cant_tell"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Step(Strict):
    status: Status
    start_s: Optional[float]
    end_s: Optional[float]
    what_i_saw: str


class Contact(Strict):
    time_s: Optional[float]
    touched: str
    what_i_saw: str


class CapContact(Strict):
    status: Status
    contacts: list[Contact]
    what_i_saw: str


class Observations(Strict):
    scrub: Step
    dry: Step
    cap_contact: CapContact


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props),
            "additionalProperties": False}


_STATUS = {"type": "string", "enum": ["seen", "not_seen", "cant_tell"]}
_TIME = {"type": ["number", "null"]}
_TEXT = {"type": "string"}
_STEP = _obj({"what_i_saw": _TEXT, "status": _STATUS, "start_s": _TIME, "end_s": _TIME})
SCHEMA = _obj({
    "scrub": _STEP,
    "dry": _STEP,
    "cap_contact": _obj({
        "what_i_saw": _TEXT,
        "status": _STATUS,
        "contacts": {"type": "array", "items": _obj(
            {"time_s": _TIME, "touched": _TEXT, "what_i_saw": _TEXT})},
    }),
})


def find_clip(name: str) -> Path:
    for ext in (".mp4", ".mov", ".MOV", ".MP4", ".m4v"):
        path = ROOT / "clips" / f"{name}{ext}"
        if path.exists():
            return path
    raise FileNotFoundError(f"No clip called {name} in clips/")


def extract_frames(name: str) -> list[Path]:
    out = ROOT / "frames" / name
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    # Frame n is the first video frame at or after n * 0.5s, so labels match the video.
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", str(find_clip(name)),
         "-vf", f"select='gte(t,selected_n*{SECONDS_PER_FRAME})',scale='min(1280,iw)':-2",
         "-fps_mode", "passthrough", "-q:v", "3", str(out / "%04d.jpg")], check=True)
    return sorted(out.glob("*.jpg"))


def build_content(frames: list[Path]) -> list[dict]:
    content: list[dict] = []
    for n, path in enumerate(frames):
        content.append({"type": "text", "text": f"Frame {n}, t={n * SECONDS_PER_FRAME:.1f}s"})
        content.append({"type": "image", "source": {
            "type": "base64", "media_type": "image/jpeg",
            "data": base64.standard_b64encode(path.read_bytes()).decode("ascii")}})
    content.append({"type": "text", "text":
                    "Report your observations for this practice session."})
    return content


def spent_so_far() -> float:
    if not LEDGER.exists():
        return 0.0
    return sum(json.loads(x)["cost_usd"] for x in LEDGER.read_text().splitlines() if x)


def check_times(obs: Observations, last_t: float) -> list[str]:
    """Checks a JSON schema cannot make. Problems are reported, never corrected."""
    problems = []
    for label, step in (("scrub", obs.scrub), ("dry", obs.dry)):
        for t in (step.start_s, step.end_s):
            if t is not None and not 0 <= t <= last_t:
                problems.append(f"{label} time {t} is outside the clip")
        if None not in (step.start_s, step.end_s) and step.end_s < step.start_s:
            problems.append(f"{label} ends before it starts")
    for c in obs.cap_contact.contacts:
        if c.time_s is not None and not 0 <= c.time_s <= last_t:
            problems.append(f"contact time {c.time_s} is outside the clip")
    if bool(obs.cap_contact.contacts) != (obs.cap_contact.status == "seen"):
        problems.append("contact list and contact status disagree")
    return problems


def analyze(client: anthropic.Anthropic, name: str) -> None:
    frames = extract_frames(name)
    # Worst case: 1,196 visual tokens per 1280x720 frame, a label, and every output token.
    worst = (len(frames) * 1220 + 3000) / 1e6 * PRICE_IN + MAX_TOKENS / 1e6 * PRICE_OUT
    if spent_so_far() + worst > SPEND_LIMIT_USD:
        sys.exit(f"Stopping: this call could pass the ${SPEND_LIMIT_USD:.2f} limit.")

    print(f"{name}: sending {len(frames)} frames...", flush=True)
    started = time.monotonic()
    response = client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=(ROOT / "skills/central-line-practice/SKILL.md").read_text(),
        messages=[{"role": "user", "content": build_content(frames)}],
        output_config={"effort": "medium",
                       "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    seconds = time.monotonic() - started
    usage = response.usage
    cost = usage.input_tokens / 1e6 * PRICE_IN + usage.output_tokens / 1e6 * PRICE_OUT
    raw = "".join(b.text for b in response.content if b.type == "text")

    # Save before validating, so a bad answer is kept and its cost is counted.
    record = {
        "clip": name, "model": response.model,
        "request_id": response._request_id, "message_id": response.id,
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "frames_sent": len(frames), "stop_reason": response.stop_reason,
        "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
        "usage": usage.model_dump(mode="json"),
        "response_seconds": round(seconds, 1), "estimated_cost_usd": round(cost, 4),
        "raw_output": raw, "observations": None, "problems": [],
    }
    LEDGER.parent.mkdir(exist_ok=True)
    with LEDGER.open("a") as f:
        f.write(json.dumps({"clip": name, "request_id": response._request_id, "run_at": record["run_at"], "cost_usd": cost}) + "\n")
    try:
        if response.stop_reason != "end_turn":
            raise ValueError(f"stop_reason was {response.stop_reason}")
        obs = Observations.model_validate_json(raw)
        record["observations"] = obs.model_dump()
        record["problems"] = check_times(obs, (len(frames) - 1) * SECONDS_PER_FRAME)
    except ValueError as err:  # pydantic's ValidationError is a ValueError
        record["problems"] = [f"unusable answer: {err}"]
    out = ROOT / "results" / f"{name}.json"
    out.write_text(json.dumps(record, indent=2) + "\n")
    print(out.read_text())
    if record["observations"] is None:
        sys.exit(f"Stopping: {record['problems'][0]}")
    print(f"This call ${cost:.4f}. Total so far ${spent_so_far():.4f}.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    # Only the key in .env is used, and only the real API address.
    key = (dotenv_values(ROOT / ".env").get("ANTHROPIC_API_KEY") or "").strip()
    if not key:
        sys.exit("Stopping: ANTHROPIC_API_KEY is missing from .env. No call was made.")
    # The SDK retries connection errors, 408, 409, 429 and 5xx by itself.
    api = anthropic.Anthropic(api_key=key, base_url="https://api.anthropic.com",
                              timeout=TIMEOUT_S, max_retries=2)
    for clip in sys.argv[1:]:
        try:
            analyze(api, clip)
        except anthropic.AuthenticationError:
            sys.exit("The API key was rejected. Check ANTHROPIC_API_KEY in .env.")
        except anthropic.APIStatusError as err:
            sys.exit(f"API error {err.status_code}: {err.message}")
        except anthropic.APIConnectionError as err:
            sys.exit(f"Could not reach the API: {err}")
