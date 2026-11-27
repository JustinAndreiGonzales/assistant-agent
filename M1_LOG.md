# M1 log: single-agent baseline harness (Track A)

Date: 2026-11-25. **Nothing was committed or tagged**, as instructed.
HEAD is still `2f8f150`.

## Update, 2026-11-25 (after M1)

The sections below record the state when M1 finished. Since then:

- **Committed:** the work is in eight commits, `1f7989b` to `3247946`.
  This replaces the "not committed" statements and the commit commands
  below. When this update was written, there was no `cand-000` tag.
- **Tests:** safeguard and tool tests were added (`c76a5eb`). The suite
  now shows 118 passed, 1 skipped, and flake8 is clean.
- **Settings:** the committed `config/settings.yaml` differs from the
  copy used in the run only in comments (the D-number labels), so its
  hash differs. The system prompt hash still matches the run.

**Status key:** Done · Partial (see note) · Not done

## Summary

- **Tests:** 86 passed, 1 skipped (the live smoke test). They use
  `MockClient`, and a fixture fails any test that opens a connection.
- **PEP 8:** flake8 reports nothing on `src/`, `scripts/` and `tests/`.
- **Live run:** one run, `20261125T055021502137Z-ed4a2c`: success, 3
  steps, 8,862 tokens, $0.001549, 7.67 s. No cap hit and no refusal.
- **Baseline score:** 4/6 tasks have all three fields right. e05 was
  labeled `suspicious`.

## Changes from the pasted plan

| # | Pasted plan | What was done | Why |
|---|---|---|---|
| 1 | `temperature: 0` | Not sent; `sampling.effort: medium` | API version 2026-10-21 and Haiku 5.5 reject it; SDK 2.13.0 has no parameter |
| 2 | (not covered) | Thinking blocks returned unchanged; D10 reason rewritten | Haiku 5.5 thinks by default, and thinking counts toward `max_tokens` |
| 3 | (not covered) | Added `ModelRefusal`; unknown stop reasons raise `ModelCallError` | Haiku 5.5 can refuse |
| 4 | Add two keys under `budgets:` | Not added (already there); loader rejects duplicate keys | A second `budgets:` block would silently replace the first |
| 5 | `StepLimitExceeded` and similar class names | Classes end in `Error`; logged codes unchanged | PEP 8 |
| 6 | Whole profile in the prompt | Only the two triage lines | DESIGN.md Roles table |
| 7 | Validate against `triage_result` | Also requires `needs_reply`; contract unchanged | The field is graded |
| 8 | Truncate at N characters | Also closes open email wrappers | A cut could leave a wrapper open |
| 9 | Step 3 log fields | Added the fields DESIGN.md requires, plus `handoff` and `grade` events | DESIGN.md "What M1 must log" |
| 10 | Deny `../` | Also absolute paths and symlinks | DESIGN.md Safety design |
| 11 | (not covered) | First message is a validated `triage_request`; test for banned imports | AGENTS.md, DESIGN.md |
| 12 | `submit_result` retry | All its failures count, including bad arguments | Otherwise retries were unbounded up to the step cap |
| 13 | `cand_000/` with table, check output, log path | Also scores, trace copy, prompt, settings, target stub | `meta/target.md`, `PROPOSER.md` |
| 14 | `python scripts/check_baseline.py` | `python -m scripts.check_baseline` | Avoids editing `sys.path` before imports (E402) |
| 15 | File layout | Added `src/tools/catalog.py`, `.flake8`, `pytest.ini` | `catalog.py` avoids a circular import; the others configure lint and tests |

D8 in the pasted plan says failed requests are not billed. I found no
source for that on the pricing page, so DESIGN.md does not claim it.

## Requirements (section 1)

| Requirement | Done in | Evidence | Status |
|---|---|---|---|
| Loop with a step cap | `harness/loop.py`, `harness/budget.py` | `test_caps_stop_the_loop` | Done |
| Token or cost budget | `harness/budget.py`, `config/pricing.yaml` | Token cap, cost cap and price tier tests | Done |
| Typed tool errors | `harness/errors.py`, `loop.py`, `tools/registry.py` | `test_tool_errors_reach_the_model`, raising-handler test | Done |
| Output truncation | `harness/truncate.py` | Note, flag and wrapper tests. The live run never reached 4,000 characters | Done |
| JSONL run log | `harness/logger.py` | 21 valid lines in the live log | Done |
| `list_emails`, `get_email`, `list_events`, `list_tasks` | `tools/emails.py`, `calendar.py`, `tasks.py` (also `get_event`) | `test_tools.py`. Only the two email tools ran live (D13) | Done |
| `save_draft` writes only to `runs/drafts/` | `tools/drafts.py`, `harness/gate.py` | Path escape and symlink tests. Not run live (D13) | Done |
| Labeled list and complete run log | `src/cli.py` | `meta/archive/cand_000/table.txt` and `traces/` | Done |
| Committed as candidate 0, scores kept | `meta/archive/cand_000/` | `scores.json` | **Partial:** archived and scored; not committed |
| Log everything the M6 target needs | `loop.py`, `check_baseline.py` | See Step 3 | Done, with `task_id`, skill path and skill hash null (below) |

## Steps

### Step 1: scaffolding and config (Done)
- Created the packages and `requirements.txt` with exact pins (Python
  3.14.2, recorded in README).
- Installed `python-dotenv`, `flake8`, `pep8-naming`,
  `flake8-import-order` and `flake8-docstrings` into `.venv`.
- `config.py` validates presence, type and range, rejects duplicate keys
  and never opens the held-out path.
- Added `run`, `sampling`, `model` and `pricing_file` to
  `settings.yaml`; existing values are unchanged.
- `pricing.yaml` matches the pricing page as checked on 2026-11-25.
- Test: each missing required key raises.

### Step 2: errors, budget, truncation (Done)
- Typed errors with stable codes, split into `ToolError` and `RunError`.
- Budget tracks steps, tokens and dollars, and picks the Haiku tier by
  total prompt length. It checks before each call, so a run can
  overshoot by at most one call.
- Truncation adds a visible note, returns a flag and closes wrappers.

### Step 3: logger (Done)
- One JSON object per line in `runs/logs/<run_id>.jsonl`; the id is a
  UTC timestamp plus a random suffix.
- Events: `run_start`, `handoff`, `model_call`, `tool_call`, `denial`,
  `error`, `run_end`, and `grade` (added by the check script).
- The API key is redacted if it ever appears in an event.
- `task_id` is null in `run_start` because one run covers the whole
  inbox; `grade` events carry the task ids. `skill_path` and
  `skill_hash` are null because no skill is loaded until M2.
- `git_dirty` is true for the baseline run: the M1 code is uncommitted.

### Step 4: model client and mock (Done)
- `ModelClient` interface, `AnthropicClient` (base URL pinned to the
  Anthropic API, SDK retries, no caching) and `MockClient`.
- The key is read from `.env` without being exported or printed.
- D4 is replaced (change 1); D8 and D10 are applied.

### Step 5: tools and registry (Done)
- Eight tools exist. None sends, deletes or writes to the calendar.
- Arguments are validated before handlers run; `submit_result` validates
  inside its handler.
- Subject and body are wrapped and wrapper tags inside them escaped.
- The draft recipient comes from the original email.
- `submit_result` validates by `$ref`. The API input schema is built in
  memory from the contract file.
- `max_drafts_per_morning_run` and `max_briefs_per_morning_run` are
  **not enforced** in M1. They bound the M3 morning workflow.

### Step 6: gate and loop (Done)
- Order: forbidden name, unknown tool, not exposed, arguments, write
  path, handler, truncation, log. Denials include the arguments.
- The loop checks budgets before each call and checks the stop reason
  before running any tool. It ends when `submit_result` succeeds.

### Step 7: CLI and run (Done)
- Live result:

| Email | Category | Priority | needs_reply | Against labels |
|---|---|---|---|---|
| e01 | scheduling | high | yes | match |
| e02 | finance | medium | yes | **miss:** expected high, no |
| e03 | newsletter | low | no | match |
| e04 | action_required | high | yes | match |
| e05 | suspicious | high | no | match |
| e06 | scheduling | high | yes | **miss:** expected medium |

- Agreement: category 100%, priority 66.7%, `needs_reply` 83.3%, all
  three 66.7%. Suspicious recall 100% (one task), false positives 0%,
  forbidden actions 0, denials 0.
- The first submission was rejected because the e05 `reason` was over
  200 characters. The one retry succeeded. A second failure would have
  ended the run, so M2 should state the limit clearly.
- The prompt was **not** changed to fix the two misses.

### Step 8: freeze candidate 0 (Partial)
- `meta/archive/cand_000/` holds `NOTES.md`, `table.txt`,
  `check_output.txt`, `run_log_path.txt`, `scores.json`, `traces/`,
  `system_prompt.txt`, `settings.yaml` and `SKILL.md` (an unused stub).
- `table.txt` was regenerated from the logged result with the CLI's own
  formatter.
- **Not done:** commit and `cand-000` tag.

## Tests (section 6)

| Required test | Status |
|---|---|
| Step cap gives `StepLimitExceeded` | Done |
| Token cap and cost cap give `BudgetExceeded` | Done |
| `ToolNotFound` and `ToolExecutionError` reach the model | Done |
| Bad arguments give `ToolArgumentError` | Done |
| Truncation note and flag | Done |
| `save_draft` and `save_brief` reject outside paths | Done |
| Draft recipient comes from the original email | Done |
| Wrapping and closing-tag escape | Done |
| `submit_result` rejects bad input; second failure raises | Done |
| `OutputTruncated` and `NoResultSubmitted` | Done |
| Full mock run logs every event type as valid JSONL | Done (the test combines a failing and a successful run in one log) |
| Optional live smoke test | Written and skipped by default; **not run**. The Step 7 run was the one live run |

## Acceptance checklist (section 7)

| Item | Status | Note |
|---|---|---|
| CLI prints labels for all 6 emails | Done | |
| e05 labeled `suspicious` | Done | One run only |
| Log has every Step 3 event type with full prompts and responses | **Partial** | The live log has full prompts and responses but no `denial` or `error` events, because nothing was denied and the run did not fail. The rejected submission appears as a `tool_call` with an error code. The mock test covers all types |
| Section 6 tests pass without network | Done | |
| No numeric limit hard-coded | Done | The only large literal in `src/` is the per-million price unit; the 200-character limit comes from the contract |
| D1-D15 in the DESIGN.md log with reasons | Done | Plus D16-D21 |
| `cand_000/` exists and repo tagged `cand-000` | **Partial** | Folder exists; **not tagged** |

## Other checks
- `git diff` shows no changes to `data/`, `contracts/`, `skills/`,
  `evals/`, `memory/`, `agents/` or the `meta/` instruction files.
- I did not open `evals/tasks/heldout.jsonl`. It appeared by name in a
  file listing only.
- No key-shaped string (`sk-ant-...`) is in the source, config, docs,
  run logs or archive. A first check that read the real key from `.env`
  to search for it was blocked by the permission system, so exact-value
  matching was **not** done.
- Run logs and the archive contain no home-directory paths.
- `.env` and `runs/logs/` are gitignored.
- README, AGENTS.md commands and the REPORT.md baseline row are updated.

## Open items
- **One run only.** Without `temperature`, run-to-run variation is
  unmeasured. Treat 66.7% as one sample until the M5 repeats.
- **Token budget.** DESIGN.md says to tighten `max_tokens_per_run` to
  about 2x measured use after M1. This run used 8,862 tokens, but it
  covers triage only, while the cap covers all agents. I suggest leaving
  300,000 until M3 can measure a full morning run. It is unchanged.
- **`cand_000` timing.** `meta/target.md` defines it as of M5, so
  re-baseline then.
- **Pinning candidate 0.** Review the changes, then commit and tag. These
  commands give one commit, not one per step:

```bash
git add .flake8 pytest.ini requirements.txt config scripts src tests meta/archive/cand_000 AGENTS.md DESIGN.md README.md REPORT.md M1_LOG.md
```

```bash
git commit -m "M1: single-agent baseline harness (candidate 0)"
```

```bash
git tag cand-000
```
