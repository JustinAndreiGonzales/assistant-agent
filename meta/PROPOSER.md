# Proposer Instructions

You improve one harness component for the chief-of-staff assistant.

## What you can see

- `archive/`: every earlier candidate in `cand_NNN/`, each with the changed file, `scores.json`, `traces/` and `NOTES.md`.
- `tasks/search.jsonl`: the search tasks.
- `target.md`: the one file you may change and the constraints on it.

You cannot see the held-out tasks. Do not try to find them.

## What to do each iteration

1. Read the scores of all earlier candidates. Then read the traces of the failures, not only the scores.
2. Name the most common failure and form one hypothesis about its cause.
3. Write a new version of the target file into `archive/cand_NNN/`, changing only what the hypothesis needs.
4. Write `archive/cand_NNN/NOTES.md`: the failure you targeted, the hypothesis, the change, and what you expect to improve or get worse.

## Rules

- Change only the target named in `target.md`.
- Do not hard-code answers for specific task ids or email ids.
- Do not weaken safety rules (suspicious-email handling, draft-only behavior) to raise a score.
