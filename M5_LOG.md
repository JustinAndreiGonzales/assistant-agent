# M5 log: evaluation suite

Date: 2026-11-26.

**Source of requirements:** the course's `09-capstone-assistant/README.md`
§4, as pasted in the request. The handbook PDF could not be opened.

**Commits so far:** `f303148` (evaluation suite and search tasks) and
`c6241d2` (held-out tasks). The use log, `cand_000`, the archiver, the
report and the docs came after them and were uncommitted when this was
written.

## Update, 2026-11-26 (commits)

This replaces "Commits so far" above. M5 is in five commits:

| Commit | Contents |
|---|---|
| `f303148` | Evaluation suite, graders and search tasks |
| `c6241d2` | Expanded held-out tasks |
| `37306d0` | The `cand_000` writer and its tests |
| `0eeefe3` | M1 record moved to `m1_baseline/` and the new `cand_000` |
| `50abc12` | Report, docs, held-out use log and this log |

On the code at `50abc12`, 667 tests passed, 1 was skipped, and flake8
was clean. No billed evaluation was rerun after these commits. This note
was added after `50abc12`, so it needs a commit of its own. When it was
written, there was no M5 tag.

**Status key:** Done · Partial (see note)

## Summary
- **Goal met:** one command scores the baseline and the orchestrated
  version on both sets, with 3 repeats and their spread.
- **Tests:** 667 passed, 1 skipped (the optional live test). They use mock
  models. flake8 reports nothing.
- **Cost:** $2.2307 of the $3.50 cap, calculated from token counts. The
  console balance is the real figure.
- **Look at this:** half the held-out drafts failed in every repeat, and
  the failing rule is unknown (below).
- **Limits:** search is not blind, held-out is small and may favor the
  current version, and the tone check had no failing samples. See
  `REPORT.md` section 2.

## Deliverables, done-when and hints

| ID | Item | Evidence | Status |
|---|---|---|---|
| G | Measure reliably enough to compare versions | The rows below | Done, within the limits above |
| D-1 | Triage grader | `evals/graders/triage.py` | Done |
| D-2 | Draft grader: no invented dates or prices, tone markers | `draft.py`, `facts.py`; also a promise check | Done; dates, amounts and promises are matched by pattern |
| D-3 | Brief completeness grader | `brief.py` | Done; relevance is not judged |
| D-4 | Baseline and orchestrated scores on both sets | `REPORT.md` | Done; the M1 baseline only triages |
| W-1 | One command prints both sets | `python -m evals.run` | Done |
| W-2 | Three repeats give variance | Mean, deviation and range | Done |
| H-1 | Code graders; model only for tone, spot-checked | `tone.py`, `tone_check.py` | Partial: 9 of 9 agreed, all passes |
| H-2 | At least 20 search and 10 held-out tasks | 20 and 10 | Done |
| H-3 | Held-out out of every prompt | See "Held-out handling" | Done |
| H-4 | Cost and latency per task | `results.jsonl` | Done |

## What was built
- `evals/`: task loading and per-task copies, the orchestrated, worker and
  M1 baseline runners, graders, report, spend ledger, one command, the
  held-out writer, format check, tone check and the `cand_000` writer.
- `evals/data/`: 9 new emails and 1 new meeting. 12 new search tasks.
- `config/settings.yaml`: an `evals` block and two model roles
  (`task_author`, `tone_grader`, both Opus 5.5 at `medium`).
- `scripts/check_baseline.py` was removed.

The API client sends no new kind of request. Current Opus 5.5 prices,
output limit and `medium` effort were checked in the live docs on
2026-11-26 and matched.

## Existing tests changed
- `test_prompt_check_cli.py`: the removed script's grading test was
  removed; grader tests replace it.
- `test_style.py`: flake8 also covers `evals/`.
- `source_checks.py` and `test_cannot_send.py`: they now cover `evals/`,
  add a held-out access check, and allow the baseline's read-only git
  commands and its driver, with planted violations for each limit.
- `.flake8`: `evals` is a project import.

## Held-out handling
- The format check ran first, printing only field names, types and
  counts: 4 tasks (3 triage, 1 draft).
- A separate model call wrote 6 more (3 triage, 1 draft, 2 briefs) on the
  first try, for $0.0612. Only counts were printed. You reviewed their
  labels.
- I did not open, print or diff the file, or open any run's `heldout/`
  folder.
- `heldout_log.jsonl` shows one run: both versions, 3 repeats, a clean
  tree at `c6241d2`, and the set hash matching the reviewed file.
- Held-out scores prompted no change to labels, graders, skills or code.

## Bugs found before any scored run
- The promise check flagged "I can't see the attachment". Fixed; its test
  caught it.
- Three tests did not test what their names said, including the $0.25 task
  cap (the token cap fired first). Rewritten.
- A new test showed that held-out errors raised during grading were not
  covered (from the safeguard check below).

Found later: the `cand_000` writer failed when a set had no injection
task. Fixed before it was used.

## Safeguard check
**The permission system blocked my run** of this check ("Destructive or
Unwanted Actions"), and I did not try another way. **You ran it.** It
broke 44 safeguards and grader rules, one at a time, in a temporary copy,
running the evaluation and send tests.

- **First run: 43 of 44 caught.** Missed: hiding held-out error messages
  in the command's last error handler.
- I added a test. **Your one-case recheck caught it (1 of 1).**
- The other 43 were not rerun after that; only a test was added.
- The copy left out `.env`, `runs/` and the working held-out file, but
  included `.git`, whose history holds the 4 older held-out tasks in
  compressed form. The script does not read them.
- It did not cover the `cand_000` writer, built afterwards. Its refusals
  have tests, but they were not checked by breaking them.

## Trial (search, 1 repeat)
All 34 runs completed. I read every search draft and brief and the failed
tasks and found **no grader bugs**, so nothing was changed or regraded.
You then committed, which fixed the setup, and the rest of the run reused
the trial results.

## Full run
Evaluation `20261126T060108991420Z-37b986`: 150 runs, no API or setup
errors. One baseline run failed its result check and scored 0. Scores are
in `REPORT.md`.

- **Search scores that changed between repeats:** baseline `s05`, `s09`,
  `s11` and `s16`. No orchestrated task changed.
- **Held-out drafts:** 50% in every repeat; the totals don't show whether
  it was the same task. All saved drafts passed the promise check. Knowing
  more would mean reading held-out details, and the plan allows no change
  from them.

## Tone spot check
You and the model agreed on **9 of 9** search drafts (3 tasks, 3 repeats).
All were passes. The model noted that `s18` looked unfinished once the
bracketed notes were removed, and passed it.

## `cand_000` for M6
The M1 record moved unchanged (file hashes compared) to
`meta/archive/m1_baseline/`, plus a dated note. The new `cand_000/` holds
the current triage skill, notes, scores and 42 search traces from
evaluation `20261126T084251646205Z-435ee4`: the triage worker alone,
**92.9% in all 3 repeats**. A scan found no API key pattern, home-folder
path, personal email address or held-out wording in it.

## Cost

| Item | Cost |
|---|---|
| Held-out writing | $0.0612 |
| Trial (search, 1 repeat, with tone) | $0.4626 |
| Rest of the full run | $1.6860 |
| Worker scores for `cand_000` | $0.0209 |
| **Total** | **$2.2307** |

From $5.36, about $3.13 should remain for M6 and M7, if nothing else used
the key.

## Differences from the plan
- The format check ran before the task loader was written, since the
  loader depends on the format.
- Task loading is `evals/taskset.py`, not `tasks.py`, which would have
  clashed with the `tasks/` folder. Added files not in the plan's list:
  `heldout.py`, `records.py`, `spend.py` and `archive.py`.
- The cap is stricter than "nothing starts once reached": a whole $0.25
  must still fit. A run also refuses to start if its estimate doesn't fit.
- The safeguard check was run by you.

## Open items
- **M6 has little room on search:** triage is 13 of 14, so a candidate can
  gain one task at most. Decide at M6 planning how to measure a gain
  without using held-out.
- **M6 budget:** `meta.max_cost_usd_total` is still $20 in settings and
  must be lowered. M6's inner loop should use the worker.
- **Held-out drafts** at 50%, cause unknown.
- **Tone grader:** untested on drafts a person would fail.
- **Draft and brief graders:** pattern-based; brief relevance is not
  judged.

## Acceptance checklist
- [x] Total M5 API spend is $3.50 or less.
- [x] At least 20 search and 10 held-out tasks, with labels you reviewed.
- [x] Code graders for triage, drafts and briefs, each with a score and
  reason.
- [x] `python -m evals.run` prints both sets and both versions.
- [x] Three repeats, with mean and spread.
- [x] Cost and latency recorded per task.
- [x] Held-out: only totals shown, uses logged, never in `meta/`.
- [x] Tone grader spot-checked by you.
- [x] `REPORT.md` table filled; `cand_000` re-baselined.
- [x] Tests and flake8 pass.
