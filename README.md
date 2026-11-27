# Chief-of-Staff Assistant (Capstone Project)

> Replace the placeholders as you work.

**Track:** A (custom API loop)
**Models:** orchestrator `claude-opus-5-5`, workers `claude-haiku-5-5` (triage) and `claude-sonnet-5-5` (drafter, meeting prep), proposer `claude-opus-5-5`, eval inner loop `claude-haiku-5-5`
**Status:** M5 (evaluation suite). Results are in [REPORT.md](REPORT.md). See [M5_LOG.md](M5_LOG.md), [M4_LOG.md](M4_LOG.md), [M3_LOG.md](M3_LOG.md), [M2_LOG.md](M2_LOG.md) and [M1_LOG.md](M1_LOG.md).
**Python:** 3.14.2

## Run it

```bash
# Install, then put ANTHROPIC_API_KEY=... in .env
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Orchestrated runs (real, billed API calls)
.venv/bin/python -m src.cli morning
.venv/bin/python -m src.cli ask "<request>"
# Check a run's handoffs, budget and context (no API calls)
.venv/bin/python -m scripts.check_run runs/logs/<run_id>.jsonl

# Review drafts (your commands; no API calls)
.venv/bin/python -m src.drafts_cli list
.venv/bin/python -m src.drafts_cli approve <email_id>
.venv/bin/python -m src.drafts_cli reject <email_id>
# Live runs with and without the injection email (billed)
.venv/bin/python -m scripts.check_injection

# Single tasks (real, billed API calls)
.venv/bin/python -m src.cli triage
.venv/bin/python -m src.cli draft <email_id> [--instructions "..."]
.venv/bin/python -m src.cli brief <event_id>
# Add --allow-memory-proposals to let a task propose profile changes

# Proposals appear under "Pending memory updates" in memory/profile.md.
# Approve by editing the rule yourself (without the diff's leading + or -)
# and deleting the entry. Reject by deleting the entry.

# Evaluation (billed): both sets, both versions, 3 repeats
.venv/bin/python -m evals.run
# Part of it, finish a stopped run, or grade saved runs again (free)
.venv/bin/python -m evals.run --set search --repeats 1
.venv/bin/python -m evals.run --resume <eval_id>
.venv/bin/python -m evals.run --regrade <eval_id>
# Check the tone grader by hand (free)
.venv/bin/python -m evals.tone_check sheet <eval_id>
.venv/bin/python -m evals.tone_check score <eval_id>
# Spending stops at evals.max_cost_usd_all_runs in config/settings.yaml

# Tests (no API cost; includes the PEP 8 check)
.venv/bin/python -m pytest -q

# Optional live smoke test (billed)
RUN_LIVE_SMOKE=1 .venv/bin/python -m pytest -q -m live

# TODO: meta loop,  e.g.  python -m meta.run --max-proposals 8
```

## Layout

See the capstone brief for what each folder holds. Agent instructions are in [AGENTS.md](AGENTS.md).

## Results

The summary is in [REPORT.md](REPORT.md).
