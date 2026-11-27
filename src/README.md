# Source Layout

Code is left for you to write, so any track fits. Keep these boundaries whichever track you choose.

## `harness/` (M1, M4)

- The agent loop with step, token and cost budgets from `config/settings.yaml`.
- A permission gate that every tool call passes through. It rejects anything in `policy.forbidden_actions` and writes outside `policy.allowed_write_dirs`.
- Tool-output truncation at `budgets.tool_output_max_chars`, with a visible note of what was cut.
- A JSONL logger for every model call, tool call, denial and handoff.

## `tools/` (M1)

| Tool | Access | Notes |
|---|---|---|
| `list_emails`, `get_email` | Read | Wrap bodies as untrusted data |
| `list_events`, `list_tasks` | Read | |
| `save_draft` | Write `runs/drafts/` only | No send tool exists |
| `save_brief` | Write `runs/briefs/` only | |
| `promote_draft` | Human-only command | Not exposed to any agent |

## `orchestration/` (M3)

- **Track A:** a router function and one function per worker, each calling the model with its own prompt and tool subset.
- **Track B:** a lead agent with subagents, each with its own tool restrictions. Use `disallowed_tools` for hard blocks.
- **Track C:** a state graph with a router node, worker nodes and conditional edges. Use a checkpointer and an interrupt for approval.
- **Track D:** document the mapping to these three roles in `DESIGN.md`.

Validate every handoff against `contracts/handoff.schema.json` at the boundary.

## Meta-harness runner (M6)

Put the outer loop wherever suits your track (for example `meta/run.py`). Before each proposal, it builds a workspace containing only `meta/archive/`, `meta/PROPOSER.md`, `meta/target.md` and a copy of `evals/tasks/search.jsonl`. It must assert that `heldout.jsonl` is not present.
