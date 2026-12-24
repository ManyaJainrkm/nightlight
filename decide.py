"""Decision logic. Claude observes; this file decides."""
from typing import Literal, Optional, TypedDict

Status = Literal["seen", "not_seen", "cant_tell"]
Verdict = Literal["pass", "fail", "cant_tell"]

MIN_SCRUB_S = 15.0
MIN_DRY_S = 15.0


class Step(TypedDict):
    status: Status
    start_s: Optional[float]
    end_s: Optional[float]
    what_i_saw: str


class Contact(TypedDict):
    time_s: Optional[float]
    touched: str
    what_i_saw: str


class CapContact(TypedDict):
    status: Status
    contacts: list[Contact]
    what_i_saw: str


class Observations(TypedDict):
    scrub: Step
    dry: Step
    cap_contact: CapContact


class Decision(TypedDict):
    scrub: Verdict
    dry: Verdict
    cap_contact: Verdict
    overall: Verdict


def judge_step(step: Step, minimum_s: float) -> Verdict:
    if step["status"] != "seen":
        return "cant_tell"
    if step["start_s"] is None or step["end_s"] is None:
        return "cant_tell"
    duration = step["end_s"] - step["start_s"]
    return "pass" if duration >= minimum_s else "fail"


def judge_contact(contact: CapContact) -> Verdict:
    if contact["status"] == "seen" or contact["contacts"]:
        return "fail"
    if contact["status"] == "not_seen":
        return "pass"
    return "cant_tell"


def decide(observations: Observations) -> Decision:
    """Turn observations into a verdict for each check, plus an overall verdict.

    scrub, dry:   15.0 seconds or more passes, anything less fails.
                  A cant_tell status or a missing time gives cant_tell.
    cap_contact:  any contact seen fails, not_seen passes, cant_tell stays cant_tell.
    overall:      fail if any check fails; otherwise cant_tell if any check is
                  cant_tell; otherwise pass.
    """
    scrub = judge_step(observations["scrub"], MIN_SCRUB_S)
    dry = judge_step(observations["dry"], MIN_DRY_S)
    cap_contact = judge_contact(observations["cap_contact"])
    checks = [scrub, dry, cap_contact]
    if "fail" in checks:
        overall = "fail"
    elif "cant_tell" in checks:
        overall = "cant_tell"
    else:
        overall = "pass"
    return {"scrub": scrub, "dry": dry, "cap_contact": cap_contact, "overall": overall}
