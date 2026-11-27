"""Check an orchestrated run log against the M3 "done when" items.

It revalidates every handoff, compares totals with the budget caps and
checks what each agent was sent. It makes no model calls.

Usage: python -m scripts.check_run <run log>
"""

import argparse
import json
import sys
from pathlib import Path

from src.harness.config import load_config
from src.harness.context import TASK_TYPES
from src.tools.fixtures import FixtureStore, read_jsonl
from src.tools.result import load_contract, validate_handoff

ORCHESTRATOR = "orchestrator"
# Bodies are compared by their opening, which survives truncation.
_SAMPLE_CHARS = 40


def check_handoffs(events, contract):
    """Return ``(count, problems)`` for the delivered handoffs.

    Requests rejected before dispatch were never delivered, so they are
    not counted.
    """
    problems = []
    delivered = [
        event for event in events
        if event["event"] == "handoff"
        and not event["handoff_id"].startswith("rejected:")
    ]
    for event in delivered:
        errors = validate_handoff(
            contract, event["schema"], event["payload"])
        if errors or not event["valid"]:
            problems.append(f"{event['handoff_id']} {event['schema']} "
                            f"is invalid: {errors}")
    requested = {
        e["handoff_id"] for e in delivered if e["direction"] == "request"}
    returned = {
        e["handoff_id"] for e in delivered if e["direction"] == "result"}
    escalated = {
        e["task_id"] for e in events if e["event"] == "escalation"}
    for handoff_id in sorted(requested - returned - escalated):
        problems.append(f"{handoff_id} has no result and no escalation")
    return len(delivered), problems


def check_budget(events, config):
    """Return ``(run_end, problems)`` comparing totals with the caps."""
    end = next(e for e in reversed(events) if e["event"] == "run_end")
    problems = []
    if end["status"] != "success":
        problems.append(f"run status is {end['status']}")
    if end["total_tokens"] > config.max_tokens_per_run:
        problems.append("token cap exceeded")
    if end["cost_usd"] > config.max_cost_usd_per_run:
        problems.append("cost cap exceeded")
    for agent in end["agents"]:
        if agent["steps"] > config.max_steps_per_agent:
            problems.append(f"{agent['task_id']} exceeded the step cap")
    return end, problems


def _worker_openings(events):
    """Yield each worker's start event and its first model call."""
    start = None
    for event in events:
        if event["event"] == "worker_start":
            start = event
        elif start is not None and event["event"] == "model_call":
            yield start, event
            start = None


def check_context(events, config):
    """Return problems with what any agent was sent."""
    problems = []
    store = FixtureStore.load(config.fixtures_dir)
    private = [email["body"][:_SAMPLE_CHARS] for email in store.emails]
    for event in events:
        if event["event"] != "handoff" or not event.get("from_agent"):
            continue
        if event["schema"] == "triage_result":
            private.extend(item["reason"] for item in event["payload"])
        if event["schema"] == "draft_result":
            private.extend(event["payload"]["open_questions"])
    for event in events:
        if (event["event"] == "model_call"
                and event["agent"] == ORCHESTRATOR):
            sent = json.dumps(event["request_messages"], ensure_ascii=False)
            leaked = [
                text for text in private
                if text and json.dumps(text, ensure_ascii=False)[1:-1] in sent
            ]
            if leaked or "<untrusted_email" in sent:
                problems.append(
                    f"orchestrator step {event['step']} was sent email "
                    f"or worker text: {leaked[:1]}")
    for start, call in _worker_openings(events):
        task = TASK_TYPES[start["task_type"]]
        messages = call["request_messages"]
        texts = [block["text"] for block in messages[0]["content"]]
        tools = set(start["exposed_tools"])
        if not (
            len(messages) == 1
            and len(texts) == 3
            and texts[0].startswith(f'<skill name="{task.skill}">')
            and texts[1] == f"<memory>\n{start['profile_slice']}\n</memory>"
            and texts[2].startswith("<request>")
            and tools == set(task.tools)
        ):
            problems.append(
                f"{start['task_id']} was given more than its own slice")
    return problems


def main(argv=None):
    """Check one run log; exit 1 on any problem."""
    parser = argparse.ArgumentParser()
    parser.add_argument("run_log", type=Path)
    args = parser.parse_args(argv)
    config = load_config()
    events = read_jsonl(args.run_log)
    count, handoff_problems = check_handoffs(
        events, load_contract(config.root))
    end, budget_problems = check_budget(events, config)
    context_problems = check_context(events, config)
    workers = sum(e["event"] == "worker_start" for e in events)
    print(f"handoffs delivered and revalidated: {count}")
    print(f"workers run: {workers}")
    print(f"status: {end['status']}")
    print(f"denials: {sum(e['event'] == 'denial' for e in events)}")
    print(f"tokens: {end['total_tokens']:,} of "
          f"{config.max_tokens_per_run:,}")
    print(f"cost: ${end['cost_usd']:.4f} of "
          f"${config.max_cost_usd_per_run:.2f}")
    for agent in end["agents"]:
        print(f"  {agent['task_id']:<14} {agent['role']:<13} "
              f"steps={agent['steps']:<3} tokens={agent['total_tokens']:<7} "
              f"cost=${agent['cost_usd']:.4f}")
    for label, problems in (
            ("handoffs", handoff_problems), ("budget", budget_problems),
            ("context", context_problems)):
        print(f"{label}: {'PASS' if not problems else 'FAIL'}")
        for problem in problems:
            print(f"  - {problem}")
    failed = handoff_problems or budget_problems or context_problems
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
