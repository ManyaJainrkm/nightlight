"""Combine saved API observations, decide() and labels into site/data.json.

A clip with no saved API result is shown as not analyzed yet.
"""
import json
from pathlib import Path

from decide import decide

ROOT = Path(__file__).parent
CLIPS = ["clean", "short_scrub", "short_dry", "cap_touch"]
CHECKS = ["scrub", "dry", "cap_contact"]


def num(x: float) -> str:
    return f"{x:g}"


def length(step: dict):
    if step["start_s"] is None or step["end_s"] is None:
        return None
    return round(step["end_s"] - step["start_s"], 2)


def pauses(obs: dict, decision: dict) -> list[dict]:
    """Where the replay stops, and what the voice says there."""
    out = []
    if decision["scrub"] == "fail":
        out.append({"t": obs["scrub"]["end_s"], "check": "scrub", "say":
                    f"Pause. I saw {num(length(obs['scrub']))} seconds of scrubbing. "
                    "The goal is 15. There's no rush. Let's scrub it again."})
    if decision["dry"] == "fail":
        out.append({"t": obs["dry"]["end_s"], "check": "dry", "say":
                    f"Pause. I saw {num(length(obs['dry']))} seconds of drying. "
                    "The goal is 15. Let's clean it again, and give it time to dry."})
    if decision["cap_contact"] == "fail":
        contacts = obs["cap_contact"]["contacts"]
        first = min(contacts, key=lambda c: (c["time_s"] is None, c["time_s"] or 0), default=None)
        thing = first["touched"].strip().rstrip(".").lower() if first else "something"
        if first and not thing.startswith(("the ", "a ", "an ")):
            thing = "the " + thing
        out.append({"t": first["time_s"] if first else None, "check": "cap_contact", "say":
                    f"Pause. The cap touched {thing}. It happens. Let's clean it again."})
    return sorted(out, key=lambda p: (p["t"] is None, p["t"] or 0))


def closing(obs: dict) -> str:
    """Says only what was observed. Never reassures."""
    said = []
    for key, word in (("scrub", "scrubbing"), ("dry", "drying")):
        secs = length(obs[key])
        if obs[key]["status"] == "seen" and secs is not None:
            said.append(f"I saw {num(secs)} seconds of {word}.")
        elif obs[key]["status"] == "not_seen":
            said.append(f"I did not see {word}.")
        else:
            said.append(f"I can't tell how long the {word} lasted.")
    said.append({"seen": "I saw the cap touch something.",
                 "not_seen": "I did not see the cap touch anything else.",
                 "cant_tell": "I can't tell whether the cap touched anything."}
                [obs["cap_contact"]["status"]])
    return " ".join(said)


def grade(decision: dict, label: dict) -> dict:
    flagged = {c for c in CHECKS if decision[c] == "fail"}
    expected = {label["expected_failed_check"]} - {None}
    return {"correct": decision["overall"] == label["expected_result"] and flagged == expected,
            "misses": sorted(expected - flagged), "false_alarms": sorted(flagged - expected)}


def main() -> None:
    labels = json.loads((ROOT / "labels.json").read_text())
    clips = {}
    for name in CLIPS:
        entry = {"observations": None, "decision": None, "pauses": [], "closing": None,
                 "label": None, "grade": None, "run": None}
        path = ROOT / "results" / f"{name}.json"
        if path.exists():
            record = json.loads(path.read_text())
            entry["observations"] = record["observations"]
            entry["run"] = {k: record[k] for k in (
                "model", "request_id", "run_at", "frames_sent", "input_tokens", "output_tokens",
                "response_seconds", "estimated_cost_usd", "problems")}
            if record["observations"]:
                try:
                    entry["decision"] = decide(record["observations"])
                except NotImplementedError:
                    print("decide() is not written yet, so there are no decisions")
        if entry["observations"] and entry["decision"]:
            entry["pauses"] = pauses(entry["observations"], entry["decision"])
            entry["closing"] = closing(entry["observations"])
        if labels[name]["expected_result"]:
            entry["label"] = labels[name]
            if entry["decision"]:
                entry["grade"] = grade(entry["decision"], labels[name])
        clips[name] = entry

    grades = [c["grade"] for c in clips.values() if c["grade"]]
    score = {"total": len(CLIPS), "graded": len(grades),
             "correct": sum(g["correct"] for g in grades),
             "misses": sum(len(g["misses"]) for g in grades),
             "false_alarms": sum(len(g["false_alarms"]) for g in grades)}
    ledger = ROOT / "results" / "spend.jsonl"
    spent = sum(json.loads(x)["cost_usd"] for x in ledger.read_text().splitlines() if x) if ledger.exists() else 0
    (ROOT / "site" / "data.json").write_text(
        json.dumps({"score": score, "spent_usd": round(spent, 4), "clips": clips}, indent=1) + "\n")
    print(score)


if __name__ == "__main__":
    main()
