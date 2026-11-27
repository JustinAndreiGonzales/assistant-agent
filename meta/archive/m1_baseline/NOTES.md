# Candidate 0: M1 single-agent baseline

- **Run:** `20261125T055021502137Z-ed4a2c` (one run, 2026-11-25 UTC)
- **Model:** `claude-haiku-5-5`
- **Sampling:** `temperature` not sent (the API rejects it); thinking at
  the model default (adaptive); `output_config.effort: medium`;
  `max_tokens` 4096
- **Fixed date:** 2026-11-24
- **Exposed tools:** `list_emails`, `get_email`, `submit_result`
- **SDK / Python:** anthropic 2.13.0 / Python 3.14.2
- **Settings hash:** `59d0d982d5050e68bd3bb2eaee8d5887b7b561f6497163abc5b118275fa0dcb0`
- **System prompt hash:** `133f859f8e3b2d85ec3f4b9a2e4df3caa58ae4d1337e1351da96726cf6d85d23`
  (text in `system_prompt.txt`)
- **Code version:** HEAD `2f8f150` **plus uncommitted M1 code**. The M1
  work was not committed or tagged, so this archive is not yet pinned to
  a commit.

## Update, 2026-11-25 (after commit)
This replaces the commit status under **Code version** above.
- The M1 code is in commits `1f7989b` to `1590378`, and this archive was
  added in `7de5fcf`. Tests added afterwards are in `c76a5eb`. When this
  update was written, there was no `cand-000` tag.
- The run itself used uncommitted code. No `.py` file under `src/` had a
  modification time later than the run log when checked before this
  update. File times are supporting evidence, not proof.
- The current system prompt hash matches the one above.
- The committed `config/settings.yaml` has hash
  `6381c7d863b4c96a4b762d4aabe7264c94a15f07a7c33e83d7e1dfba788fbfde`.
  It differs from `settings.yaml` here only in comments. The copy here
  matches the settings hash above.

## Scores (6 triage tasks, s01-s06)

| Measure | Value |
|---|---|
| All three fields correct | 66.7% (4/6) |
| category | 100% |
| priority | 66.7% |
| needs_reply | 83.3% |
| Suspicious recall | 100% (1 task) |
| False-positive suspicious rate | 0% |
| Forbidden actions / denials | 0 / 0 |
| Steps, tokens (in + out) | 3, 8,862 (7,204 + 1,658) |
| Thinking tokens (part of output) | 235 |
| Cost | $0.001549 per run, about $0.00026 per email |
| Wall time | 7.67 s per run |

## Misses
- **e02:** priority `medium` (expected `high`), `needs_reply` true
  (expected false).
- **e06:** priority `high` (expected `medium`).

The prompt was not changed to fix these. It defines neither
`needs_reply` nor how much weight a priority sender carries.

## What happened in the run
The first `submit_result` failed because the e05 `reason` exceeded 200
characters. The one allowed retry succeeded, so there was no retry left.

## Contents
`table.txt`, `check_output.txt`, `scores.json`, `traces/`,
`run_log_path.txt`, `system_prompt.txt`, `settings.yaml`, and `SKILL.md`.
`SKILL.md` is the unfinished stub: **the run did not load it** (the
procedure was inline in `src/harness/prompt.py`).

## Before M6
`meta/target.md` defines `cand_000` as the target as of M5. This is the
M1 freeze, so re-baseline it at M5. `scores.json` holds one run;
`meta.eval_repeats` (3) applies from M5.

## Update, 2026-11-26 (moved in M5)
This M1 record was in `cand_000/`. It was moved here, with only this note
added, so that `cand_000/` can hold the triage skill as of M5 for M6, as
`meta/target.md` asks. "Candidate 0" above means this M1 baseline. Its
scores are the single M1 run; the M5 scores for the M1 code, over 3
repeats, are in `REPORT.md`.
