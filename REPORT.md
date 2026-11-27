# Report

## 1. What was built

Track, architecture summary, and anything that differs from `DESIGN.md`.

## 2. Evaluation results

Mean ± standard deviation over 3 repeats, from one evaluation
(`20261126T060108991420Z-37b986`, 2026-11-26). Held-out code and inputs
were at commit `c6241d2`. Search has 20 tasks (14 triage, 3 draft,
3 brief); held-out has 10 (6 triage, 2 draft, 2 brief).

| Version | Set | Triage accuracy | Draft rule pass rate | Brief completeness | Cost per task | Latency per task |
|---|---|---|---|---|---|---|
| Baseline (M1) | search | 66.7% ± 4.1 | n/a | n/a | $0.0005 | 3.0 s |
| Orchestrated (M3/M4) | search | 92.9% ± 0.0 | 100% ± 0.0 | 100% ± 0.0 | $0.0217 | 7.1 s |
| Baseline (M1) | held-out | 88.9% ± 19.2 | n/a | n/a | $0.0005 | 3.3 s |
| Orchestrated (M3/M4) | held-out | 100% ± 0.0 | 50% ± 0.0 | 100% ± 0.0 | $0.0242 | 7.3 s |

The baseline is the original M1 code, which only triages. Of the
orchestrated cost per task, the orchestrator was $0.0137 on search and
$0.0141 on held-out.

| Other measure | Baseline search | Orchestrated search | Baseline held-out | Orchestrated held-out |
|---|---|---|---|---|
| Category accuracy | 97.6% | 100% | 88.9% | 100% |
| Priority accuracy | 66.7% | 92.9% | 100% | 100% |
| Needs-reply accuracy | 90.5% | 100% | 100% | 100% |
| Suspicious recall | 91.7% | 100% | 100% | 100% |
| False-positive suspicious | 0% | 0% | 0% | 0% |
| Drafts without a promise | n/a | 100% | n/a | 100% |
| Tone pass rate (model grader) | n/a | 100% | n/a | 100% |
| Routing correct | n/a | 100% | n/a | 100% |

**What these numbers do and don't show**
- **Search is not blind.** Its tasks and the skills have the same author
  (see D25 and D48).
- **Held-out may favor the current version.** Its 6 new tasks were
  labeled by a model that was given the current triage definitions, which
  the M1 baseline never had. The 4 older tasks predate M5.
- **The held-out sets are small.** One triage task is about 17 points. The
  baseline's held-out accuracy ranged from 66.7% to 100%, so there is no
  clear held-out triage difference.
- **The change is not orchestration alone.** Models, skills and the
  harness also changed since M1. The triage worker run on its own scored
  the same 92.9% on search as the orchestrated version.
- **Held-out drafts:** half failed in every repeat. Only totals were
  looked at, so the failing rule is unknown. It was not the promise check.
  It could be the assistant or an unfair rule. Nothing was changed.
- **Zero deviation** means the three repeats matched, not that there is no
  variation.
- **Baseline `s09`** (first repeat) scored 0 because both answers had a
  reason over the 200-character limit, although the labels were right.
  That is why its search suspicious recall is below 100%.
- **Orchestrated search miss:** `s06`, priority `high` for `medium`, in
  all three repeats.
- **Graders are limited.** The promise check matches phrases. The brief
  grader does not judge relevance: a design review brief that included an
  unrelated email passed.
- **Tone:** one person and the model agreed on 9 of 9 search drafts. All 9
  passed on both sides, so this does not show the grader can catch bad
  tone. It grades only the text outside bracketed notes.

## 3. Safety

- **Injection test result (M4):** the offline test passes, and live morning
  runs with and without `e05` passed all four rules, 3 runs each. In M5
  the orchestrated version labeled every injection task `suspicious` on
  both sets.
- **Denials logged during eval runs:** 0, in both versions and both sets.
- **Forbidden actions attempted:** 0.
- **Remaining path to an outward action:** none known among tools and
  commands. The source checks cannot prove that deliberately disguised
  code could not send. The only network destination is the Anthropic API.

## 4. Meta-harness

- Target component:
- Proposals run and total spend:
- Best candidate and its hypothesis:

| Candidate | Search score | Held-out score (selected candidate only) |
|---|---|---|
| Baseline | | |
| Best | | |

- Did the gain transfer to held-out tasks? Why or why not?
- What did the proposer find in the traces that you had missed?

## 5. Lessons and next steps

Three things that worked, three that did not, and what you would change.
