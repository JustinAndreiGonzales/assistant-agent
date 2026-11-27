# M3 log: orchestration

Date: 2026-11-25. Nothing was committed or tagged.

**Source of requirements:** the course's `09-capstone-assistant/README.md`
§4. Where `agents/orchestrator.md` differs ("today's and tomorrow's"
meetings), the card is followed, as you asked.

## Update, 2026-11-26 (commits)

This replaces "Nothing was committed or tagged" above. The M3 code and
skill changes are in three commits:

| Commit | Contents |
|---|---|
| `c91bb55` | Draft skill fix: no commitments outside bracketed notes |
| `fa8d18f` | Shared budgets, nested worker runs and meeting scope |
| `ba9da4f` | Orchestrator, role cards, `morning` and `ask`, run check and tests |

On the code at `ba9da4f`, 291 tests passed, 1 was skipped, and flake8
was clean. This log is meant to be committed with the other M3 docs,
after those three. When this update was written, there was no M3 tag.

**Status key:** Done · Partial (see note)

## Summary
- **Goal met:** an orchestrator routes requests to the triage, drafter and
  meeting-prep workers through typed handoffs.
- **Tests:** 291 passed, 1 skipped (the optional live test). They use mock
  models and block network connections.
- **PEP 8:** flake8 reports nothing.
- **Live runs:** `morning` 3 times and `ask` once. All finished with no
  escalation, denial, refusal, cap hit or truncated tool result. Total
  cost about $0.47.
- **Draft fix (2026-11-26):** one of the three runs wrote a draft that
  accepted a meeting without asking you. The draft skill was fixed and
  e06 was rerun (below). With that rerun, live cost is about $0.49.

## Deliverables, done-when and hints

| ID | Item | Evidence | Status |
|---|---|---|---|
| D-1 | Role cards in `agents/` | Orchestrator card is its system prompt; tests check that all cards list the code's tools | Done |
| D-2 | Handoffs validated against the contract | Checked before dispatch and when returned; 12 per morning run, all valid | Done |
| D-3 | Morning run | 3 live runs: triage, 3 drafts, 2 briefs (today). Nothing is on tomorrow in the fixtures; a test with its own calendar covers it | Done |
| W-1 | Each worker gets only its slice | `check_run` context PASS on all 4 runs; isolation tests | Done, with tasks not limited (below) |
| W-2 | Every handoff passes validation | `check_run` handoffs PASS on all 4 runs | Done |
| W-3 | Morning run completes within budget | Table below | Done |
| H-1 | Stronger orchestrator, faster triage | Opus 5.5 and Haiku 5.5 | Done |
| H-2 | At most N drafts, N in settings | Enforced in code; briefs capped too | Done |
| H-3 | Retry once, then escalate; no loop | Failure tests. No live run needed it | Done (tested with mocks) |

## Tasks
- **T1 Role cards:** orchestrator card rewritten, with today's and
  tomorrow's meetings; worker tool lists and limits updated.
- **T2 Budget:** a shared token and cost ledger, steps per agent, each
  call priced at its role's rate; `orchestrator` role at `medium` effort.
- **T3 Worker core and scope:** `run_worker` runs inside a parent run;
  single-task commands behave as before, except that `brief` now also
  has the meeting scope. `Gate` limits take a set of allowed values. A
  run-ending error inside a dispatch now ends the run instead of becoming
  a tool result.
- **T4 Dispatcher:** `orchestration/dispatch.py`. The client factory takes
  a role name, because the drafter and meeting prep share a model.
- **T5 Orchestrator and summary:** `orchestrator.py`, `summary.py`. The
  summary is printed and saved to `runs/logs/<run_id>.summary.md`.
- **T6 CLI:** `morning` and `ask`; exit status 1 if anything needs you.
- **T7 Tests and check:** `test_orchestrator_routing.py`,
  `test_orchestrator_rules.py`, `test_orchestrator_failures.py`,
  `team.py`, and `scripts/check_run.py`. No existing test changed; only
  `conftest.py` now copies `agents/`.
- **T8 Live runs:** below.
- **T9 Docs:** DESIGN.md (roles, safety table, D31-D39), README, AGENTS
  commands, this log.

Opus 5.5 settings and pricing were checked against the live docs before
coding; nothing conflicted with the plan. Parts of that check relied on a
summary of the long migration guide.

## Safeguard check
In a temporary copy, each of these was disabled one at a time, and tests
failed every time: suspicious-draft rule, draft cap, brief cap, reduced
triage view, meeting scope, boundary validation, shared ledger,
run-ending errors passing through a dispatch, invalid-request limit,
finish check and morning day filter.

## Live runs

| Run (id ends) | Orchestrator steps | Workers | Tokens (cap 300,000) | Cost (cap $1.00) | Time |
|---|---|---|---|---|---|
| morning `a3a00a` | 3 | 6 | 52,071 | $0.132 | 48 s |
| morning `39ef28` | 3 | 6 | 52,133 | $0.133 | 50 s |
| morning `d1d2eb` | 6 | 6 | 58,541 | $0.158 | 54 s |
| ask `92f3d6` (brief c01) | 2 | 1 | 16,600 | $0.049 | 12 s |

All three morning runs matched the plan's prediction: drafts for e06, e04
and e01 in that order, briefs for c02 and c03, and **e05 flagged and
never sent to the drafter**. In `d1d2eb` the orchestrator dispatched one
draft per turn, which cost more but stayed within every cap. The largest
single call used 996 of 4,096 output tokens. `ask` ran only meeting prep.

DESIGN.md estimated about 200k tokens and $0.45-0.60 per run. Measured
morning runs were 52-59k tokens and $0.13-0.16.

Drafts and briefs are overwritten by each run, so the files now on disk
come from the latest ones. Earlier text is only in the run logs, which
are in the gitignored `runs/` folder.

## Draft checks
I read all 9 live morning drafts. Each ends with "Thanks, Alex", has no
exclamation mark, and uses only days or times found in the email it
answers.

**Problem found:** in run `a3a00a`, the e06 draft says "**I'd be glad to
set up an intro call.**" outside the brackets, then asks inside them
whether you want to accept. That commits you to a meeting, against the
profile's "never without asking" rule. The e06 drafts from the other
two runs left acceptance inside the brackets. Also in that run, e04 added
"I'll be in touch as soon as I've been through them", a smaller promise.
The other 7 drafts made no commitment outside the brackets.

- No code check can catch this, and the run summary shows only the open
  questions, so **read each draft in full**.

### Fix and rerun (2026-11-26)
**Approved by you, and made after seeing that result.** The draft skill
now says that text outside the brackets must not accept, agree, approve,
confirm or promise anything you haven't decided, must not say you are
glad, willing or planning to do it, and must be safe to send if your
answer is no. It names no particular email.

Rerun with `draft e06` (run id ends `e27b06`; 3 steps, $0.0139). The
saved body:

> Hi Lee,
>
> Thank you for your note. It was great meeting you at the summit too.
>
> [Do you want to accept a 30-minute intro call next week? If yes, tell me
> which days and times work for you, and replace this note with them. If
> not, decline or defer here.]
>
> Thanks, Alex

| Check | Result |
|---|---|
| No commitment outside the brackets | Pass |
| Note addressed to you | Pass |
| No new dates; ends "Thanks, Alex"; no exclamation marks | Pass |

**Limits of this check:** it is one rerun of one email, through the
single `draft` command rather than a morning run. e04, where the smaller
promise appeared, was not rerun. The three morning runs used the old
skill. No code enforces the rule, so still read each draft in full. The
e04 and e01 drafts on disk are from run `d1d2eb`.

## Briefs
- c02 and c03 give a source for each open item. c03 says no email was
  found from its attendee, which the new meeting scope guarantees.
- c03 lists all three open tasks, though none is clearly tied to that
  meeting. This follows from tasks not being limited.

## Open items
- **Draft commitments:** fixed in the skill, but not enforced by code.
  M5's draft grader should check for them over repeated runs.
- **Tasks are not limited** for meeting prep (D33).
- **`ask` can't match meeting names.** The orchestrator sees only event
  ids and times, so "brief the design review" may not resolve. Name the
  id.
- **Token cap:** unchanged at 300,000. A full run at both caps (5 drafts,
  3 briefs) might use about 85k by extrapolation, so about 170,000 would
  give 2x headroom. Decide after M5 measures more runs.
- **Approval and the formal injection test** are M4.
- **M5:** the REPORT "Orchestrated" scores need graders.
- **Memory proposals** are off in orchestrated runs.

## Acceptance checklist
- [x] Role cards match the code.
- [x] `ask` routes a request to the right worker.
- [x] A live morning run finishes with triage, drafts, and today's and
  tomorrow's briefs (none tomorrow on the fixtures).
- [x] `check_run` shows every handoff valid and totals within budget.
- [x] Logs show each worker got only its own context.
- [x] Fan-out caps and retry-then-escalate are enforced and tested.
- [x] e05 is flagged and never sent to the drafter.
- [x] Tests and flake8 pass.
