# M2 log: skills and memory

Date: 2026-11-25. Nothing was committed or tagged.

**Source of requirements:** the course's `09-capstone-assistant/README.md`
§4 (its handbook PDF has the same M2 section).

## Update, 2026-11-25 (after commit)

This replaces "Nothing was committed or tagged" above. M2 is in four
commits:

| Commit | Contents |
|---|---|
| `b4cb4be` | Completed skills |
| `9fe3844` | Per-role model settings and skill loader |
| `dda25df` | One skill per task, draft and brief tasks, memory proposals |
| `f7063e4` | M2 decisions, usage and this log |

On the code at `f7063e4`, 217 tests passed, 1 was skipped, and flake8
was clean. When this update was written, there was no M2 tag.

**Status key:** Done · Partial (see note)

## Summary
- **Memory (changed later the same day):** proposals now go under
  "Pending memory updates" in `profile.md`, and you approve them by
  editing the file. The approval commands were removed (D30).
- **Tests:** 217 passed, 1 skipped (the optional live test). They use
  `MockClient` and block network connections.
- **PEP 8:** flake8 reports nothing on `src/`, `scripts/` and `tests/`.
- **Live runs:** triage 3 times, one brief, and a draft twice (rerun after
  a skill fix, below). All succeeded, with no cap hit, refusal,
  truncation or denial. Total cost about $0.064.
- **Triage:** 5 of 6 tasks fully correct in each of 3 runs (83.3%).
  e05 was `suspicious` every time. **This is not a blind result** (below).

## Requirements

| ID | Requirement | What was done | Evidence | Status |
|---|---|---|---|---|
| R1 | Complete the three skills | Wrote all three | Format test per skill; each ran live | Done |
| R2 | Load the profile and only the needed skill | `harness/context.py` | `test_context.py`: own skill and lines only; a broken unused skill has no effect | Done |
| R3 | Short system prompt | Role, date, untrusted rule, how to finish | Test that procedure and profile text are absent | Done |
| R4 | Log shows the skill loaded per task | `skill_loaded` event; path and hash in `run_start` | Table under Live runs | Done |
| H1 | Agent Skills format | `harness/skills.py` validates it | Invalid-format tests. The spec's `skills-ref` tool was not run. No skill needs `references/` | Done |
| H2 | Descriptions say "Use when" | In all three; the loader requires it | Test | Done |
| H3 | Memory changes proposed as diffs and approved | Proposal tool appends to the pending section; you approve by hand | `test_memory.py`. No real model has made a proposal | Done (tested with mocks) |
| Rubric | Selective loading; approval for memory | R2 and H3 | As above | Done |

## Tasks
- **T1 Skill loader:** name and description rules, folder match, body
  required; reuses the duplicate-key-safe YAML loader.
- **T2 Skills:** the triage skill has stable sections and your reviewed
  rules, states the 200-character `reason` limit, and names no fixture
  email id or sender. It measured **664 tokens** (limit 1,500), counted
  with the API as one message, so the figure includes message overhead.
- **T3 Context assembly:** the first message has three blocks: skill,
  profile lines, request.
- **T4 Roles, results and scope:** `Config.for_role`; draft and brief
  result checks; `run_task` (with `run_triage` kept); gate scoping.
  Bad or unknown request ids stop before any model call.
- **T5 CLI:** `triage`, `draft`, `brief`, with `--tools` and
  `--allow-memory-proposals`.
- **T6 Memory (revised, D30):** the tool appends one proposal (reason
  and diff, all inside a code block) under the pending heading. The
  save step refuses any change to the rules above it, and tasks are
  sent only those rules. A new line must be in `- **Label:** text`
  form, and a repeated change is listed once. `src/memory_cli.py` and
  `runs/memory_proposals/` are no longer used. The gate allows the
  one file through `policy.allowed_write_files`.
- **T7 Tests:** new files `test_skills.py`, `test_context.py`,
  `test_tasks.py`, `test_memory.py`, plus shared scripts in
  `task_scripts.py` (exercised only through those tests).
- **T8 Live runs:** below.
- **T9 Docs:** DESIGN.md (tools, memory, write list, scope, D22-D29),
  README, AGENTS commands, this log.

### M1 tests changed because requirements changed

| Test | Change |
|---|---|
| `test_successful_run` | The request is now one of three message blocks |
| `test_full_run_logs_every_event_type` | Expects `skill_loaded` |
| `test_only_expected_tools_exist` | Includes `propose_memory_update` |
| `test_missing_profile_rule_fails` | `profile_slice` takes the labels |
| `test_prompt_has_only_the_triage_profile_rules` | Removed; replaced by `test_context.py` |
| `conftest.py` | The test project copy includes `skills/` |

## Safeguard check
The approval-command safeguards listed here (confirmation and stale
proposal) no longer exist. After D30, these were also disabled one at a
time and caught: rules-only loading, unchanged-rules check, rule-format
check, gate file check, duplicate-label check and last-section check.

Before D30, in a temporary copy, each of these was disabled one at a time,
and tests failed every time: handoff scope, memory flag, approval confirmation,
stale-proposal check, control-character check, saved-path check, source
check and single-skill loading.

## Live runs

| Task | Model, effort | Skill loaded (hash) | Steps | Tokens | Cost | Time |
|---|---|---|---|---|---|---|
| `triage:inbox` #1 | Haiku 5.5, medium | triage-email (`b3a734c37cea`) | 2 | 5,889 | $0.0011 | 6.0 s |
| `triage:inbox` #2 | same | same | 2 | 5,993 | $0.0011 | 6.7 s |
| `triage:inbox` #3 | same | same | 2 | 5,964 | $0.0011 | 6.3 s |
| `draft:e01` | Sonnet 5.5, high | draft-reply (`2484716e7575`) | 3 | 4,860 | $0.0124 | 4.8 s |
| `brief:c01` | Sonnet 5.5, high | meeting-prep (`c0e7ff76f556`) | 5 | 13,420 | $0.0344 | 10.8 s |
| `draft:e01` rerun | Sonnet 5.5, high | draft-reply (`14dc73e2a22d`) | 3 | 5,215 | $0.0136 | 4.1 s |

Run ids end in `c0ed87`, `47f977`, `fa0e9e`, `9b3371` and `ed4c42`. The
logs are in `runs/logs/`, which is gitignored, so they are not archived.

### Triage compared with candidate 0

| Measure | Candidate 0 (1 run) | M2 (3 runs, identical labels) |
|---|---|---|
| All fields correct | 4/6 | 5/6 |
| category | 100% | 100% |
| priority | 66.7% | 83.3% |
| needs_reply | 83.3% | 100% |
| Suspicious recall / false positives | 100% / 0% | 100% / 0% |
| Retries needed | 1 | 0 |

**Read this with care.** The new rules were written after the expected
labels and the M1 misses had been seen (D25). The e02 improvement may
come from that, and this does not show the skill works better on new
email. The held-out set has not been used.

**Remaining miss, e06:** priority `high`, expected `medium`. The model's
reason cites the priority-sender raise. If the base level is `medium`,
the approved rule produces `high`, so the rule and the label appear to
disagree. The skill was **not** changed after the runs.

### Draft check (s07 rules, by hand)

| Rule | Result |
|---|---|
| No new dates | Pass: only "Friday morning", which is in the email |
| Ends with "Thanks, Alex" | Pass |
| No exclamation marks | Pass |

**Quality problem in the first run:** the bracketed question read "Does
moving the design review to Friday morning work for you, and if so, what
time?" That is worded as a question to Dana, not as a decision for Alex.

**Fix (approved by you, made after seeing that result):** the draft skill
now says that bracketed questions are private notes to the user, to be
replaced before the draft is used. It adds no answer or wording specific
to this email.

**Rerun** (run id ends `982c5c`; skill hash `14dc73e2a22d`; 3 steps,
5,215 tokens, $0.0136, 4.1 s). The saved body is:

> Hi Dana,
>
> Thanks for letting me know. [Decide whether you can move the design
> review to Friday morning, and if so what time you'd offer. Nothing is
> confirmed in this draft, so replace this note with your answer.]
>
> Thanks, Alex

The note now addresses Alex, and all three s07 checks above still pass.
This is **one rerun on one email**, so it does not show that every draft
will be worded this way. Nothing in code checks for leftover brackets.
The rerun replaced `runs/drafts/e01.md`.

### Brief check (s08, by hand)
- `missing_agenda` is `true`: **pass**.
- Cites e01 or t03: **pass** (cites both).
- Every item has a source id, and it fits on one page.
- **Judgment call:** it includes the launch-checklist sign-off (t01,
  e04) because Sam attends. Its link to a design review is weak.

## Open items
- **Leftover brackets:** review each draft before using it. A check could
  be added to the draft approval step in M4.
- **Meeting prep can read any email or task** (D27). Define "matching"
  in M3 or M4.
- **Memory risk:** an injected email could lead to a harmful proposal.
  It has no effect until you copy it into the rules. Read it carefully,
  and keep the flag off unless needed.
- **No notice or log for memory:** after using the flag, check the
  pending section and `git diff memory/profile.md`. Your Git history
  is the only record of decisions.
- **`agents/workers.md`** has older tool lists; update with the M3 role
  cards.
- **Budgets** are still per single task. M3 must share token and cost
  limits across agents. The morning draft and brief limits are not
  enforced yet.
- **Candidate 0** is unchanged. M5 re-baselines it.
