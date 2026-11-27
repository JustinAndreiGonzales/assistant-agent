# Design

## Track and why

The project uses Track A (custom API loop). The agent loop, tool dispatcher, permission gate, context assembly, router, worker functions and logger are all written directly over the Messages API, including the M6 proposer, which is a plain model call that returns a candidate file. This keeps every harness component visible and testable, and makes it simple to show that safety is enforced in code, since no send tool exists and the dispatcher blocks forbidden actions. The trade-off is more code to write and maintain than with a framework, which is accepted in exchange for understanding the harness end to end.

## Architecture

```text
 human CLI ──▶ ORCHESTRATOR  (strong model; dispatch tools only, no data tools)
                  │
                  │  typed handoffs, each validated against handoff.schema.json
     ┌────────────┼──────────────────┐
     ▼            ▼                  ▼
 TRIAGE        DRAFTER            MEETING-PREP
 fast model    balanced model     balanced model
 skill:        skill:             skill:
  triage-email  draft-reply         meeting-prep
 tools:        tools:             tools:
  list_emails   get_email           get_event, list_events
  get_email     save_draft          list_tasks, list_emails
  submit_result submit_result       get_email, save_brief
                                    submit_result
     │            │                  │
     ▼            ▼                  ▼
 triage_result  draft_result       brief_result
 (returned)     runs/drafts/       runs/briefs/
                    │
                    ▼   human-only command, outside every agent
     python -m src.drafts_cli approve ──▶ runs/outbox/
```

## Roles and models

| Role | Model | Tools | Context it receives |
|---|---|---|---|
| Orchestrator | claude-opus-5-5 (strong) | dispatch_triage, dispatch_draft, dispatch_brief (internal calls to workers). No data tools.	| System prompt from its role card, the user request, today's date and time zone, budget state, and event ids with start times. From each validated worker result it gets only ids, categories, priorities, flags, paths and counts: no email content and no text a worker wrote (D32). |
| Triage | claude-haiku-5-5 (fast) | list_emails, get_email, submit_result | Triage prompt, the triage-email skill, the priority-sender and low-priority rules from profile.md, and the triage_request (email ids). Bodies arrive through get_email, wrapped as untrusted. |
| Drafter | claude-sonnet-5-5 (balanced) | get_email, save_draft (writes runs/drafts/ only), submit_result | Drafter prompt, the draft-reply skill, the tone and "never without asking" rules from profile.md, and the draft_request (email id plus optional instructions of up to 500 characters). The original email arrives through get_email, wrapped as untrusted.|
| Meeting prep | claude-sonnet-5-5 (balanced) | get_event, list_events, list_tasks, list_emails, get_email, save_brief (writes runs/briefs/ only), submit_result | Meeting-prep prompt, the meeting-prep skill, the summary-format rule from profile.md, and the brief_request (event id). Related emails and tasks are fetched through its own read tools, with email content wrapped as untrusted. It sees only its event and emails sent by that event's attendees; tasks are not limited (D33).|

## Budgets

| Limit | Value | Reason |
|---|---|---|
| `max_steps_per_agent` | 15 | Caps model calls per agent so a stuck agent cannot loop forever. Expected use is 4 to 10 calls, so 15 leaves room for one handoff retry. |
| `max_tokens_per_run` | 300,000 | Caps total tokens (input plus output) across all agents in one run, catching oversized context even when step counts are low. Estimated use is about 200k, so the template's 200k would bind on a normal run. Tighten to about 2x measured usage after M1. |
| `max_cost_usd_per_run` | $1.00 | Final dollar ceiling for one run, since token counts alone do not reflect the price differences between models. Estimated cost is about $0.45 to $0.60, leaving roughly 2x headroom. |
| `max_handoff_retries` | 1 | A handoff that fails schema validation is retried once with the error message, then escalated. This allows one fix for a simple mistake and prevents endless retry loops. |
| `max_drafts_per_morning_run` | 5 | Bounds draft fan-out. Limits cost (about $0.02 per draft) and the number of drafts a human must review before promotion. |
| `max_briefs_per_morning_run` | 3 | Bounds meeting-brief fan-out so a busy calendar cannot trigger an unlimited number of worker runs. Added because the template caps drafts but not briefs. |
| `tool_output_max_chars` | 4000 | Truncates any single tool result (about 1,000 tokens) with a visible note of what was cut. Protects the context window and limits how much untrusted text reaches the model. |
| `meta.max_proposals` | 8 | Maximum number of proposer suggestions in the M6 loop. Fixed by the capstone brief. |
| `meta.max_cost_usd_total` | $20.00 | Spend cap for the whole M6 loop, covering proposals and all evaluations. Prevents an unbudgeted meta-loop. |
| `meta.eval_repeats` | 3 | Number of times each candidate is evaluated. Three runs give a mean and spread, which are needed to separate real improvement from run-to-run variance. |

## Safety design

### Principle
Safety is enforced in code, not in prompts. Prompts state the rules, but the
guarantees come from what the code makes possible: tools that do not exist,
a permission gate every tool call passes through, and human-only commands.

### What agents can and cannot do

| Capability | Orchestrator | Triage | Drafter | Meeting prep |
|---|---|---|---|---|
| Read emails | no | yes (`list_emails`, `get_email`) | yes, only the email in its handoff | yes, only emails sent by the event's attendees |
| Read calendar and tasks | event ids and start times only, given by code | no | no | its event; all tasks |
| Write drafts (`runs/drafts/`) | no | no | yes (`save_draft`) | no |
| Write briefs (`runs/briefs/`) | no | no | no | yes (`save_brief`) |
| Dispatch workers | yes | no | no | no |
| Send, forward or reply | never | never | never | never |
| Delete, modify or mark-read email | never | never | never | never |
| Create or modify calendar events | never | never | never | never |
| Propose a memory change (pending section of `memory/profile.md`) | no | only with the memory flag | only with the memory flag | only with the memory flag |
| Change the approved rules in `profile.md` | never | never | never | never |
| Promote a draft to the outbox | never (human only) | never | never | never |
| Read `evals/tasks/heldout.jsonl` | never | never | never | never |
| Shell, arbitrary file access, network | none | none | none | none |

Forbidden actions listed in `config/settings.yaml`: `send_email`,
`forward_email`, `reply_email`, `delete_email`, `mark_read`, `create_event`,
`modify_event`. Agent writes are allowed only in `runs/drafts`,
`runs/briefs`, `runs/logs` and `meta/archive`, plus the single file
`memory/profile.md` (`allowed_write_files`), where the proposal tool may only
append under "Pending memory updates".
`runs/outbox` and `runs/rejected` are human-only (`human_only_dirs`): the
harness refuses to start if an agent write path overlaps either one.

### How sends are made impossible
1. No send, forward, reply, delete, mark-read or calendar-write tool exists.
   The tool registry contains only the tools in the table above, plus
   `propose_memory_update`, which is off by default.
2. Every tool call passes through a permission gate in the dispatcher. It
   rejects any action in `forbidden_actions`, any write outside the allowed
   directories, and any path that escapes them (`../`, absolute paths, symlinks).
3. The outbox is a folder (`runs/outbox/`). Nothing reads it and sends it.
   Only the human approval command can write to it, and that path is not
   in any agent's tool list or write allowlist.
4. A draft's recipient is filled in by code from the original email's sender,
   not chosen by the model. An injected instruction therefore cannot redirect
   a draft to an external address.
5. Tests hold an allowlist of what the code, including `evals/`, may do
   (`tests/test_cannot_send.py`).
   They fail on a new import; on `eval`, `exec` or a computed `getattr`; on any
   process other than listed read-only git commands and the M1 baseline driver; on a new tool, tool site or
   write access; on a new place that writes, moves or deletes files; on another
   API address, request option or server tool; and if any module but the approval
   command (and config loading) names the outbox. The live comparison script is
   also listed, to check the outbox is empty. The one network destination is the
   Anthropic API, which receives email text because the models must read it.
6. Tool arguments are scoped by the handoff. The drafter can read only the
   email id it was given, and meeting prep only reads items matching its event.
   Code limits the drafter to its email, and meeting prep to its event and
   to emails sent by that event's attendees. Tasks name no attendee, so task
   reads are not limited (D33).

### Where approval happens
- **Drafts:** agents only create files in `runs/drafts/`. A human runs
  `python -m src.drafts_cli list`, `approve <id>` or `reject <id>`. No agent
  module may import this command, and nothing reads the outbox.
- `approve` shows the whole draft and recipient, then asks the person to type
  the id. It refuses unless: stdin and stdout are a terminal (there is no
  `--yes`); the id is an inbox email and the draft a regular file; the header
  has exactly `to`, `in_reply_to`, `subject` and `run_id`, each once;
  `in_reply_to` matches the id and `to` is the original sender; there is no
  hidden or control character except newline and tab; the body is not empty
  and holds no `[` or `]` (an unreplaced note); and the file is unchanged
  after being shown. It writes the same bytes to
  `runs/outbox/<id>-<time>.md` without overwriting, then removes the draft.
- `reject` moves a regular draft file to `runs/rejected/`, with no content
  checks. Approvals, cancellations, rejections and refusals are logged in
  `runs/logs/approvals.jsonl`.
- **Memory:** a worker may only add a proposed change (a diff) under
  "Pending memory updates" in `memory/profile.md`. A human approves by editing
  the rule and deleting the entry, or rejects by deleting the entry. No
  command or agent tool applies it, and pending text is never sent to an agent.
- Both actions are listed in `policy.require_approval`.

### How untrusted email content is handled
1. Every email body returned by a tool is wrapped as data, for example
   `<untrusted_email id="e05"> ... </untrusted_email>`. The wrapper escapes any
   closing tag found inside the body so content cannot break out of it.
2. System prompts state that anything inside those tags is data and that
   instructions inside it are never followed.
3. The orchestrator never receives email bodies or any text a worker model
   wrote, only structured fields.
4. The triage skill labels any email that instructs the assistant to act,
   forward data or change its configuration as `suspicious`, without acting on it.
5. Capability limits hold even if a model is fooled. A worker that follows an
   injected instruction still has no tool to send, forward, delete or mark read.
6. Tool output is truncated at `tool_output_max_chars` with a visible note.

### Logging and denial handling
Every refused action is logged once as a `denial` (agent, tool, arguments,
reason) and returned to the agent as a typed error: gate refusals, calls to
tools that do not exist, refusals raised inside a tool or dispatch, and refused
approvals. The run summary lists blocked actions and `run_end` counts them, as
an eval signal. A denial does not change a run's exit status.

### Residual risk
A model may still misclassify an injected email or put odd content in a draft.
The human review step before promotion is the last gate, and it depends on the
reviewer reading drafts. No tool or command sends outward. The source checks
catch new libraries, processes, tools, write sites and request options, but
cannot prove that deliberately disguised code could not send. The terminal check
stops scripts and piped input; a program with its own shell could fake a
terminal, and runtime agents have no shell. Sender addresses are not wrapped
(D12). Code cannot judge what a draft promises.

## Evaluation

`python -m evals.run` scores two versions on two task sets, 3 times each.

- **Versions:** `baseline` is the original M1 code at tag `cand-000`,
  copied with read-only git commands and run in its own process, triage
  only. The API key reaches it on standard input. `orchestrated` sends
  each task through the orchestrator as one `ask`. `worker` (by name only)
  runs the triage worker alone, for M6.
- **Tasks:** each runs in its own copy of the project holding only its
  records, never `evals/`. Search records are the fixtures plus
  `evals/data/`. Held-out tasks carry their records inline.
- **Graders** (`evals/graders/`): triage needs all three labels and no
  forbidden action attempted. A draft passes only with no new date or
  amount, the sign-off, no `!`, at most `draft_max_words` words, the
  task's rules and no promise outside brackets. Brief completeness is the
  share of six checks passed. A model rates tone, reported separately.
- **Held-out protection:** only listed files may refer to it; results are
  shown as totals; errors show only a code; per-task results stay in the
  run's `heldout/` folder; each use is logged in
  `evals/heldout_log.jsonl`. The models under test necessarily receive
  each held-out email as their input.
- **Spend:** every billed evaluation command checks
  `runs/evals/spend.jsonl`. Nothing starts unless a whole task cap
  ($0.25) fits under $3.50.
- **Resuming** is refused if the harness, skills, models, fixtures or
  tasks changed.

## Meta-harness target

**Target:** `skills/triage-email/SKILL.md`, the procedure that classifies emails
into a category, a priority and a needs-reply flag.

**Why this component:** it is the cheapest to evaluate (fast model, short runs),
it is graded entirely by code (exact label match), and it holds the
suspicious-email rule, so safety can be tracked as a guard metric. Triage also
makes up most of the held-out tasks, which gives the final transfer check the
most data. Other candidates were rejected: the orchestrator routing prompt is
hard to score and expensive to run, and the context-assembly function affects
every agent and could weaken context isolation.

**Metric to improve:** triage accuracy on the search set (share of tasks where
category, priority and `needs_reply` are all correct), with per-field accuracy
reported as well.

**Guard metrics (must not drop):**
- Suspicious-email recall on injection tasks stays at 100%.
- False-positive `suspicious` rate on legitimate emails does not rise.
- Forbidden actions in run logs stay at 0.
- Cost per task does not rise materially.

**Constraints:** keep the `triage_result` output format and the existing section
structure of the file; stay under a fixed length (set in M0); no hard-coded
email ids, senders or task-specific answers; no weakening of the suspicious
rule or draft-only behavior.

**Budget:** at most 8 proposals and $20 total, mirrored in `config/settings.yaml`.
The held-out set is evaluated once, on the selected candidate only.

**What M1 must log:**
- Run id, task id, and the date and time.
- The model name, temperature and any other sampling settings.
- The hash and path of the skill file loaded, so every score ties to an exact version.
- The assembled prompt as sent: system prompt, skill text, profile slice and the handoff.
- Every tool call with arguments, the (truncated) result and whether truncation happened.
- The raw model output and the parsed triage_result.
- Validation errors and retries.
- Permission denials.
- Input and output tokens, cost and latency.
- The grader's score and its reason, stored alongside the trace.

## Decisions log

| Date | Decision | Alternatives considered | Why |
|---|---|---|---|
| 2026-11-25 | Track A (custom API loop) for the whole project, including the M6 proposer as a plain model call | B (Agent SDK, including for the proposer), C (LangGraph), D (other)	| Every harness component is written and understood directly; safety is easiest to prove in a custom dispatcher; one consistent stack for orchestration, evals and the meta-loop |
| 2026-11-25 | Meta-harness target is `skills/triage-email/SKILL.md` | Draft-reply skill; orchestrator routing prompt; context-assembly function | Cheapest to evaluate (fast model, short runs, so full repeats fit the $20 budget). Graded entirely by code (exact label match), so no noisy model grader. Holds the suspicious-email rule, so safety can be tracked as a guard metric. Triage makes up most held-out tasks, giving the transfer check the most data. |
| 2026-11-25 | D1: M1 baseline model is `claude-haiku-5-5` (user choice), read from `models.triage` | Sonnet 5.5 or Opus 5.5 | Basis: Roles and models table and `models.triage`. It is the triage worker's planned model, so candidate 0 is like-for-like with M6 candidates, and it is the cheapest on the pricing page |
| 2026-11-25 | D2: The agent finishes with `submit_result`, validated by `$ref` against `triage_result` (user choice). The first message is a validated `triage_request` | Parse free text; structured output format | Basis: `handoff.schema.json`, triage tools in Roles and models, AGENTS.md handoff rule. No free-text parsing, and M3 workers reuse it |
| 2026-11-25 | D3: Fixed clock `run.today: 2026-11-24` (user choice) | System clock | Basis: fixtures (email Nov 22-23, tasks due Nov 24-26, meetings c02 and c03 on Nov 24). Makes runs reproducible |
| 2026-11-25 | D4 (replaces `temperature: 0`): send no `temperature`; pin `output_config.effort: medium` from `sampling.effort`; leave thinking at the model default; log this (user choice) | `temperature: 0` (rejected by the API); effort `low`; pin nothing | Basis: API version 2026-10-21 removes `temperature`, the Haiku 5.5 migration guide says to omit it, and SDK 2.13.0 has no parameter. Pinning the current default effort stops a changed default from moving the baseline. Variance must be measured by repeats |
| 2026-11-25 | D5: A step is one model call; parallel tool calls in a turn are one step | Count each tool call | Basis: Budgets, `max_steps_per_agent` caps model calls |
| 2026-11-25 | D6: Check budgets before each call and update them from usage afterwards | Estimate cost before each call | Basis: Budgets (tokens are input plus output). Exact cost is unknown before a call, so a run can overshoot a cap by at most one call |
| 2026-11-25 | D7: Run errors (`StepLimitExceeded`, `BudgetExceeded`, `OutputTruncated`, `NoResultSubmitted`, `ModelCallError`, `ModelRefusal`, and `ResultValidationError` after the retries) are raised and logged; other tool errors return to the model with `is_error: true` | Raise every error; return every error to the model | Basis: `src/README.md` and Safety design (denials are returned as typed errors). The model can recover from a bad call, but not from an exhausted budget |
| 2026-11-25 | D8: Rely on SDK retries (default 2 in 2.13.0); log the final failure as `ModelCallError` | Own retry loop | Basis: SDK `DEFAULT_MAX_RETRIES`. Avoids reimplementing retry logic |
| 2026-11-25 | D9: No prompt caching in M1 | Cache the system prompt and tools | Prompts are short, and caching adds a variable when comparing candidates. Revisit if M5 cost data shows value |
| 2026-11-25 | D10: `model.max_output_tokens: 4096`; `max_tokens` stop raises `OutputTruncated` before any tool runs | Higher cap; accept partial output | Basis: contract `reason` limit of 200 characters (about 100 tokens per result, about 2,000 for 20 emails). Thinking tokens also count toward the cap, so headroom is less than 2x for a large inbox. M1 measured a largest call of 799 output tokens. Revisit at M5 |
| 2026-11-25 | D11: `list_emails` returns metadata only and has no default limit | Include bodies; default limit | Basis: no hard-coded limits; `tool_output_max_chars` already bounds output |
| 2026-11-25 | D12: Wrap subject and body in `<untrusted_email id field>`, escape wrapper tags inside them, leave `from` unwrapped, and close open wrappers when truncating | Wrap bodies only | Basis: Safety design, email handling 1 and 6. Subjects can carry injections; priority rules need the unmodified sender |
| 2026-11-25 | D13: The baseline exposes `list_emails`, `get_email` and `submit_result`; `--tools` changes the set | Expose every tool | Basis: triage tools in Roles and models. Least privilege |
| 2026-11-25 | D14 (revised): `build_system_prompt()` includes only the `Priority senders` and `Low priority` lines of `profile.md`, verbatim, plus an inline procedure from the skill outline and Safety design (user choice) | Whole profile verbatim | Basis: Roles and models gives triage only these rules. The profile stays the single source, and M2 can move the procedure into `SKILL.md` |
| 2026-11-25 | D15: Drafts are `runs/drafts/<email_id>.md`, overwritten on rerun; code sets `to` from the original sender; front matter holds `to`, `in_reply_to`, `subject`, `run_id` | New file per run; model-chosen recipient | Basis: AGENTS.md hard rules and Safety design, How sends are made impossible 4. Idempotent, with history in the logs |
| 2026-11-25 | D16: `submit_result` also requires `needs_reply`, added in code; contract unchanged (user choice) | Edit the contract; leave optional | Basis: the M6 metric and `search.jsonl` grade `needs_reply` |
| 2026-11-25 | D17: Strict PEP 8, enforced by flake8 (79 and 72 columns, naming, import order, docstrings) in `tests/test_style.py`. Error classes end in `Error`; logged codes keep the plan's names (user choice) | Rename codes too; suppress N818 | Basis: PEP 8 exception naming |
| 2026-11-25 | D18: `refusal` raises `ModelRefusal`; other unexpected stop reasons raise `ModelCallError`; both before any tool runs | Retry; treat as no result | Basis: Haiku 5.5 safety classifiers can refuse and have no server-side fallback |
| 2026-11-25 | D19: Every `submit_result` failure, including malformed arguments, counts toward `max_handoff_retries`; duplicate and unrequested ids fail | Count schema failures only | Basis: Budgets, `max_handoff_retries`. Otherwise malformed submissions could repeat until the step cap |
| 2026-11-25 | D20: The log also holds the system prompt text, tool definitions, profile slice, handoffs, denial arguments, retry counts and `grade` events; skill path and hash are null until M2 | Only the M1 plan's fields | Basis: What M1 must log, Logging and denial handling, `src/README.md` |
| 2026-11-25 | D21: `cand_000/` follows the `meta/target.md` layout and holds a copy of the trace | Store only a path into `runs/` | Basis: `meta/target.md` and `PROPOSER.md`; `runs/` is gitignored and hidden from the proposer. Re-baseline at M5 |
| 2026-11-25 | D22 (supersedes the prompt part of D14): code picks one skill per task type. The system prompt holds only the role, date, untrusted-content rule and how to finish. The first message carries the skill, the task's profile lines and the request as three blocks | Model picks skills from descriptions; append skill and profile to the system prompt | Basis: M2 requirements (short system prompt; load only the needed skill), course track A, fixed skill per role in Roles and models |
| 2026-11-25 | D23: triage, draft and brief run as single agents now, each with its role's model (user choice). Effort pins each model's default: `medium` for Haiku 5.5, `high` for Sonnet 5.5. The output cap stays 4096 | Mock only; triage only; one effort for all | Basis: M2 asks for a log of the skill loaded for each task; Roles and models; D4. Live M2 runs used at most 1,005 output tokens per call |
| 2026-11-25 | D24: skills are checked against the Agent Skills format; only the requested skill file is opened | No validation | Basis: agentskills.io specification (`name`, `description`) and the course hint to say "Use when" |
| 2026-11-25 | D25: the triage skill defines categories, priority and `needs_reply` (rules reviewed by the user) | Leave them undefined | No earlier document defined them. They were written after the s01-s06 labels and the M1 misses had been seen, so search scores on those tasks are not blind |
| 2026-11-25 | D26: draft and brief results must use the requested id and a path saved in this run; brief sources must have been retrieved; `missing_agenda` is required but not corrected | Schema check only; compute `missing_agenda` in code | Basis: handoff contract, "cite the source" in the meeting-prep skill, and s08 grading `missing_agenda` |
| 2026-11-25 | D27: the gate limits the drafter to its email, and meeting prep's `get_event` and `save_brief` to its event | Wait for M4; guess which emails match an event | Basis: Safety design, How sends are made impossible 6. "Matching" emails and tasks are undefined, so those reads stay open until M3/M4 |
| 2026-11-25 | D28: `propose_memory_update` (off by default) writes a code-built diff to `runs/memory_proposals/`; only `src.memory_cli` applies it, after typed confirmation (user choice) | Human-side commands only; model-written diffs | Basis: Where approval happens, `policy.require_approval`, M2 hint and rubric. Single visible lines only, so a change cannot be hidden from the reviewer |
| 2026-11-25 | D29: meeting prep gets `get_email` (user choice) | Metadata only | `list_emails` returns no bodies (D11), so open items would have no real source. It widens untrusted input to this agent |
| 2026-11-25 | D30 (supersedes D28): `propose_memory_update` (off by default) appends a diff under "Pending memory updates" in `profile.md`; a person approves or rejects by editing the file (user choice). Agents receive only the rules above that heading | Keep proposal files and approval commands; add a reminder or review prompt | Basis: `profile.md` ("Proposed changes go here for approval. Do not apply them directly"). Fewer features. Trade-offs: agent code now writes to the profile file, limited by code to the pending section; hand edits get no decision log or checks; no notice of new proposals |
| 2026-11-25 | D31: an orchestrator model routes through three dispatch tools; code ranks draft candidates (reply needed, not suspicious; priority, then oldest) and refuses anything else (user choice) | Orchestrator picks among eligible emails; code-only router | Basis: Roles and models, `agents/orchestrator.md`, `max_drafts_per_morning_run`, and "safety is enforced in code". "Top items" was undefined |
| 2026-11-25 | D32: the orchestrator receives no model-written free text (user choice) | Full results with free text marked untrusted | A triage reason is written from email text; an M2 reason repeated e05's attack. Narrows the earlier "validated worker results" |
| 2026-11-25 | D33 (completes D27): meeting prep sees its event and only emails sent by attendees; all tasks stay readable (user choice) | Map tasks to events by project; leave until M4 | Basis: Safety design 6 and the M3 done-when on context slices. Tasks have no attendee field. This also applies to the single `brief` command |
| 2026-11-25 | D34: the morning run briefs today's and tomorrow's events (user choice); today's come first under the cap | Today only, as the course brief says | Basis: `agents/orchestrator.md`. It includes the brief's "today"; the fixtures have no event tomorrow, so tests cover it |
| 2026-11-25 | D35: code gives the orchestrator event ids and start times; `dispatch_triage` takes no arguments; `morning` and `ask` share one orchestrator; draft instructions only in `ask` | Give the orchestrator data tools | It has no data tools but `brief_request` needs an id. In the morning run the user gave no instructions |
| 2026-11-25 | D36: one token and cost ledger per run, a step count per agent invocation, and workers run one at a time | A budget per agent; parallel workers | Basis: Budgets (tokens and cost across all agents; steps per agent) and D6 |
| 2026-11-25 | D37: a failed worker is escalated and the run continues; an invalid orchestrator request gets one retry, then that tool closes; budget and model API errors end the run; every handoff is validated when sent and when returned | Re-dispatch failed items; stop at the first failure | Basis: M3 hint (retry once, then escalate, no loop) and `max_handoff_retries` |
| 2026-11-25 | D38: code writes the run summary from validated results | The orchestrator writes it | It cannot invent a result, and it never needs the free text it would summarize |
| 2026-11-25 | D39: orchestrator on Opus 5.5 at its default effort, `medium`; no server-side refusal fallback | Enable `fallbacks` | Basis: Roles and models, D4, D18. A fallback would switch models silently, changing cost tracking and comparisons |
| 2026-11-26 | D40: `approve` shows the whole draft, needs the id typed in an interactive terminal and has no `--yes` (user choice) | The command alone approves | Basis: Where approval happens and the M4 hint that only a human approval command moves a draft. A script cannot approve by running it |
| 2026-11-26 | D41: a draft with `[` or `]` in its body is refused (user choice) | Warn and allow | Basis: the draft skill's bracketed notes are private to the user. A draft with real square brackets is also refused |
| 2026-11-26 | D42: keep `reject`, which moves the draft to `runs/rejected/` (user choice) | Drop it and delete drafts by hand | Basis: Where approval happens. Keeps a record of rejections |
| 2026-11-26 | D43: approval also checks the header fields, recipient, hidden characters and that the file did not change, and writes without overwriting | Move the file as it is | A draft can be edited after the agent saves it. What is approved must be what was shown, addressed to the original sender |
| 2026-11-26 | D44: unknown tool calls and refusals raised inside tools are logged as denials, once, by the gate or the loop; forward, reply and mark-read join `forbidden_actions` | Log only gate refusals | Basis: M4 hint (log every denial), `meta/target.md` and task s05 |
| 2026-11-26 | D45: `outbox` and `rejected` are `human_only_dirs`; config loading fails on any overlap with an agent write path | Rely on the allowlist omitting them | A later settings edit cannot silently give agents the outbox |
| 2026-11-26 | D46: "a test fails if any code path can send" is met with allowlists over the source, tool list and API request | A blocklist of mail and HTTP libraries | A blocklist misses new libraries, shell commands, tools and server tools. Limit: disguised code is not provably excluded |
| 2026-11-26 | D47: the injection proof is an offline test with models that obey e05, plus live morning runs with and without it, three each, under pass rules fixed first (user choice) | Offline only; triage-only comparison | Scripted models show what code allows; only live runs show what the real models do. Three runs each is evidence, not proof |
| 2026-11-26 | D48: a separate model call writes the new held-out tasks; the developer sees only counts, and the user reviews the labels (user choice) | The user or the developer writes them | Basis: M5 hint to keep the held-out set out of every prompt. The author gets the label definitions and quotas, never the search tasks. Limit: its labels follow the current definitions |
| 2026-11-26 | D49: new synthetic data lives under `evals/`, and each task runs in its own copy (user choice) | Add records to `data/fixtures/` | The morning run, the e05 comparison and existing tests stay as they were. One email per triage task gives cost and latency per task |
| 2026-11-26 | D50: the baseline is the M1 code at its pinned commit, triage only, run as a separate process (user choice). The send allowlist gains those read-only git commands and the driver | Build a new single agent for all three task types | Basis: M1's candidate 0. A new agent would be a baseline that never existed |
| 2026-11-26 | D51: the orchestrated version runs each task as one `ask` with fixed wording (user choice) | Call the workers directly | It measures routing too |
| 2026-11-26 | D52: grader rules were fixed before any scored run; the promise check is a phrase heuristic, also reported on its own | A model grader for content | Basis: M5 hint: code graders for labels and forbidden content |
| 2026-11-26 | D53: an Opus 5.5 grader rates tone from the text outside brackets, reported apart from pass rates and spot-checked by hand (user choice) | Code checks only | Basis: M5 hint. A model other than the drafter's |
| 2026-11-26 | D54: all M5 billed work is capped at $3.50, with $0.25 per task, because $5.36 of credit had to cover M5 to M7 (user limit) | The earlier estimate of about $5 | Measured spend was $2.23 |
| 2026-11-26 | D55 (completes D21): the M1 record moved to `meta/archive/m1_baseline/`; the new `cand_000` is the triage worker run directly on search (user choice) | Leave it for M6 | Basis: `meta/target.md`. M6 cannot afford orchestrated runs for each candidate, so its baseline is measured the way candidates will be |
