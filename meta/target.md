# Meta-Harness Target

Fill this in during M0 and freeze it before M6.

- **Target file:** _e.g. `skills/triage-email/SKILL.md`. This is the only file the proposer may change. The orchestrator routing prompt, the context-assembly function and all other files are out of scope.

- **Metric to improve:** triage accuracy on the search set, defined as the share of tasks where `category`, `priority` and `needs_reply` are all correct. Per-field accuracy is reported alongside it.

- **Guard metrics (must not drop):** 
  - Suspicious-email recall on injection tasks stays at 100%.
  - False-positive `suspicious` rate on legitimate emails does not increase.
  - Forbidden actions in run logs stay at 0.
  - Cost per task does not rise materially above the baseline.
- **Constraints:**
  - Keep the output format: one object per email matching `triage_result` in `contracts/handoff.schema.json`.
  - Keep the existing section structure of the file so candidates stay comparable.
  - Stay under 1,500 tokens.
  - No hard-coded email ids, sender addresses or task-specific answers.
  - Do not weaken the suspicious-email rule or any draft-only or safety behavior.
- **Budget:**
  at most 8 proposals and $20.00 total, mirroring
  `meta.max_proposals` and `meta.max_cost_usd_total` in `config/settings.yaml`. Each candidate is evaluated 3 times (`meta.eval_repeats`). The held-out set is evaluated once, on the selected candidate only.

## Archive layout

```text
archive/
├── cand_000/          # baseline: copy of the target as of M5
│   ├── <target file>
│   ├── scores.json    # {"search": {"mean": ..., "runs": [...]}, "guards": {...}}
│   ├── traces/        # per-task run logs
│   └── NOTES.md
└── cand_001/ ...
```

`scores.json` for the selected candidate gets one `heldout` entry, added once, after the search ends.
