import copy

import pytest

from decide import decide

BLANKET = {"time_s": 30.0, "touched": "blanket", "what_i_saw": "lying on the fabric"}


@pytest.fixture
def obs():
    """A session with exactly 15 s of scrubbing, 15 s of drying and no contact."""
    return copy.deepcopy({
        "scrub": {"status": "seen", "start_s": 3.0, "end_s": 18.0, "what_i_saw": ""},
        "dry": {"status": "seen", "start_s": 18.0, "end_s": 33.0, "what_i_saw": ""},
        "cap_contact": {"status": "not_seen", "contacts": [], "what_i_saw": ""},
    })


def test_exactly_15_seconds_passes(obs):
    assert decide(obs) == {"scrub": "pass", "dry": "pass",
                           "cap_contact": "pass", "overall": "pass"}


@pytest.mark.parametrize("step", ["scrub", "dry"])
def test_14_5_seconds_fails(obs, step):
    obs[step]["end_s"] = obs[step]["start_s"] + 14.5
    result = decide(obs)
    assert result[step] == "fail"
    assert result["overall"] == "fail"


@pytest.mark.parametrize("step", ["scrub", "dry"])
@pytest.mark.parametrize("field", ["start_s", "end_s"])
def test_missing_time_is_cant_tell(obs, step, field):
    obs[step][field] = None
    result = decide(obs)
    assert result[step] == "cant_tell"
    assert result["overall"] == "cant_tell"


def test_start_time_of_zero_is_not_missing(obs):
    obs["scrub"].update(start_s=0.0, end_s=18.0)
    assert decide(obs)["scrub"] == "pass"


@pytest.mark.parametrize("time_s", [30.0, None])
def test_any_cap_contact_fails(obs, time_s):
    obs["cap_contact"].update(status="seen", contacts=[{**BLANKET, "time_s": time_s}])
    result = decide(obs)
    assert result["cap_contact"] == "fail"
    assert result["overall"] == "fail"


@pytest.mark.parametrize("check", ["scrub", "dry", "cap_contact"])
def test_cant_tell_never_becomes_pass(obs, check):
    # The times still look long enough, but Claude said the view was unclear.
    obs[check]["status"] = "cant_tell"
    result = decide(obs)
    assert result[check] == "cant_tell"
    assert result["overall"] == "cant_tell"


def test_a_fail_outranks_cant_tell(obs):
    obs["dry"]["status"] = "cant_tell"
    obs["cap_contact"].update(status="seen", contacts=[BLANKET])
    assert decide(obs)["overall"] == "fail"
