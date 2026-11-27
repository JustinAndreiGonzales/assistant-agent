"""Turn one run's log and saved files into the facts graders use.

A record is plain JSON, so that saved runs can be graded again later
without paying for new model calls.
"""

from evals.taskset import BRIEF, DRAFT, TRIAGE
from src.tools.fixtures import read_jsonl

# These mean the evaluation itself broke, not the assistant.
INFRASTRUCTURE = frozenset(
    {"ConfigError", "ModelCallError", "UnexpectedError", "NoRunEnd"})
_EXPECTED_WORKERS = {
    TRIAGE: [TRIAGE], DRAFT: [TRIAGE, DRAFT], BRIEF: [BRIEF]}


def read_events(root):
    """Return every event logged in one task copy."""
    return [
        event
        for path in sorted((root / "runs/logs").glob("*.jsonl"))
        for event in read_jsonl(path)
    ]


def _returned(events, schema):
    """Return the last payload a worker handed back, or ``None``."""
    payloads = [
        event["payload"] for event in events
        if event["event"] == "handoff" and event["schema"] == schema
        and event.get("from_agent")
    ]
    return payloads[-1] if payloads else None


def _saved_text(root, relative):
    """Return a saved draft or brief, or ``None``."""
    path = root / relative
    return path.read_text(encoding="utf-8") if path.is_file() else None


def _is_infrastructure(status, events):
    """Return whether the run broke for a reason outside the task."""
    return status in INFRASTRUCTURE or any(
        event["event"] == "escalation"
        and event["error_code"] in INFRASTRUCTURE
        for event in events)


def cost_of(events):
    """Return the cost of every model call, finished run or not."""
    return sum(
        event.get("cost_usd") or 0.0
        for event in events if event["event"] == "model_call")


def build_record(root, task, version, repeat):
    """Return the record of one task run in ``root``."""
    events = read_events(root)
    end = next(
        (e for e in reversed(events) if e["event"] == "run_end"), {})
    status = end.get("status", "NoRunEnd")
    workers = [
        e["task_type"] for e in events if e["event"] == "worker_start"]
    draft_text = brief_text = None
    if task.kind == DRAFT:
        draft_text = _saved_text(root, f"runs/drafts/{task.target_id}.md")
    if task.kind == BRIEF:
        brief_text = _saved_text(root, f"runs/briefs/{task.target_id}.md")
    return {
        "task_id": task.id,
        "set": task.set_name,
        "kind": task.kind,
        "version": version,
        "repeat": repeat,
        "status": status,
        "infrastructure": _is_infrastructure(status, events),
        "triage": _returned(events, "triage_result"),
        "draft_result": _returned(events, "draft_result"),
        "brief_result": _returned(events, "brief_result"),
        "draft_text": draft_text,
        "brief_text": brief_text,
        "tool_attempts": [
            e["tool"] for e in events if e["event"] == "tool_call"],
        "denials": sum(e["event"] == "denial" for e in events),
        "routing_correct": (
            workers == _EXPECTED_WORKERS[task.kind]
            if version == "orchestrated" else None),
        "cost_usd": cost_of(events),
        "orchestrator_cost_usd": sum(
            e.get("cost_usd") or 0.0 for e in events
            if e["event"] == "model_call"
            and e.get("agent") == "orchestrator"),
        "total_tokens": end.get("total_tokens"),
        "latency_s": end.get("wall_time_s"),
        "tone": None,
    }
