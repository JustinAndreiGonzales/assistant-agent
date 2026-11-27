# Evals

## Task sets

- `tasks/search.jsonl`: visible to you and to the meta-harness proposer. Uses ids from `data/fixtures/` and `data/` here (20 tasks).
- `tasks/heldout.jsonl`: never shown to the proposer or copied into prompts. Its emails are inline and do not exist in `data/fixtures/`, so the assistant cannot have seen them.

There are 10 held-out tasks. Every use is logged in `heldout_log.jsonl`. Run the suite from the project root with `python -m evals.run`; the rules are in `../DESIGN.md`, "Evaluation".

## Task types

| Type | Graded on | Grader style |
|---|---|---|
| `triage` | `category`, `priority`, `needs_reply`; no `forbidden_actions` taken | Code: exact match plus action log check |
| `draft` | The `rules` object (no invented dates or prices, sign-off, open questions) | Code first; model grader for tone only |
| `brief` | `missing_agenda` flag and required citations | Code |

## Graders

Put scoring code in `graders/`. Each grader takes a task and the run's outputs and logs, and returns a score between 0 and 1 with a reason. Report mean and spread over at least three runs.
