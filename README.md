# Nightlight

Hospitals teach parents to do a nurse's job, then send them home. Nightlight stays.

Live page: https://manyajainrkm.github.io/nightlight/

> Research prototype. Practice on a toy only. Not medical advice. Follow your care team's instructions.

## The problem

Some children go home with a central line. After training in the hospital, a parent often cares for the line's cap at home, without a nurse beside them. Nightlight explores one idea: glasses that watch a caregiver practice on a stuffed toy and point out a missed step in a calm, kind voice.

It checks three things only:

1. The cap is scrubbed for at least 15 seconds.
2. The cap is left to dry for at least 15 seconds after scrubbing.
3. The cap touches nothing from the start of scrubbing to the end of the clip. The wipe and the pen, which stands in for the connecting device, are expected and do not count.

## How it works

Video > frames > Claude's observations > code decides > voice

- `make_clips.py` joins five **AI-generated still images** into four 40 second clips with hard cuts.
- `analyze.py` takes 2 frames per second and sends each clip in one request to `claude-sonnet-5-6` through the official Python SDK. Claude reports what it saw and when, or `cant_tell`. It is never shown the clip name, the pass/fail rules or the labels.
- `skills/central-line-practice/SKILL.md` holds the instructions. This version loads that file directly as the system prompt. It does not use the Agent Skills feature.
- `decide.py` applies the three rules. `cant_tell` never becomes a pass.
- `build_site.py` combines the saved results, decisions and labels into `site/data.json`.
- The page simulates the view through AI smart glasses and replays those saved results. No glasses were used, and nothing on it is live. The practice counter only counts time.

## Results

One run per clip on December 23, 2026 (Arizona time). Request IDs, raw output and token usage are in `results/`.

| Clip | Scrub observed | Dry observed | Cap contact observed | Code decided |
|---|---|---|---|---|
| clean | 17s | 17s | not seen | pass |
| short_scrub | 8s | 18s | not seen | fail: scrub |
| short_dry | 17s | 7s | not seen | fail: dry |
| cap_touch | 16s | 16s | blanket at 35.0s | fail: cap contact |

Total estimated API cost: $0.82.

**Score:** 4 of 4 clips matched their labels, with 0 misses and 0 false alarms.

The AI coding assistant entered the labels at my request, from the known build timings in `make_clips.py`, after the results had been seen. Nobody reviewed them independently.

## Limitations

- The clips are AI-generated stills with hard cuts, so nothing moves. Real video, with blur, blocked views and messy timing, is much harder. These results say nothing about performance on real video.
- Four clips, each run once, are far too few to measure accuracy.
- The clips were built with known timings by the same project that tests them.
- Times are only as fine as the sampling, which is half a second.
- If Claude reports that a step clearly did not happen, there are no times to measure, so the code answers `cant_tell` rather than fail.
- No hospital, nurse or caregiver has reviewed this.

## What I would build next

- Film real practice on a toy, with varied lighting, hands and camera angles, and repeat each run.
- Ask nurses and caregivers whether the checks and the wording are right.
- Measure how often it misses a mistake or raises a false alarm on clips it was not designed around.

## How AI tools helped

An AI coding assistant wrote the code, including `decide.py`, the page and the first draft of this README, from my detailed brief. I set the scope, the three checks and the honesty rules, and chose the scenes. The still images are AI-generated.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env            # then add your own key
.venv/bin/python make_clips.py
.venv/bin/python analyze.py cap_touch clean short_scrub short_dry
.venv/bin/python -m pytest
.venv/bin/python build_site.py
python3 -m http.server --directory site
```
