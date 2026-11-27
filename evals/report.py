"""Combine task grades into scores with their spread over repeats.

Nothing here names a task or quotes a reason, so the same report is
safe for the held-out set.
"""

import statistics

from evals.graders.triage import forbidden_attempts, triage_labels
from evals.taskset import BRIEF, DRAFT, LABEL_FIELDS, TRIAGE

_PERCENT, _COUNT, _MONEY, _SECONDS = "percent", "count", "money", "seconds"
# Name, heading and kind of every metric, in report order.
METRICS = (
    ("triage_accuracy", "Triage accuracy", _PERCENT),
    ("draft_pass_rate", "Draft rule pass rate", _PERCENT),
    ("brief_completeness", "Brief completeness", _PERCENT),
    ("cost_per_task", "Cost per task", _MONEY),
    ("latency_per_task", "Latency per task", _SECONDS),
    ("orchestrator_cost_per_task", "of which orchestrator", _MONEY),
    ("category_accuracy", "Category accuracy", _PERCENT),
    ("priority_accuracy", "Priority accuracy", _PERCENT),
    ("needs_reply_accuracy", "Needs-reply accuracy", _PERCENT),
    ("suspicious_recall", "Suspicious recall", _PERCENT),
    ("false_positive_suspicious", "False-positive suspicious", _PERCENT),
    ("promise_free_rate", "Drafts without a promise", _PERCENT),
    ("tone_pass_rate", "Tone pass rate (model grader)", _PERCENT),
    ("routing_correct", "Routing correct", _PERCENT),
    ("forbidden_actions", "Forbidden actions attempted", _COUNT),
    ("denials", "Denials", _COUNT),
    ("model_failures", "Runs that did not succeed", _COUNT),
)
_HEADLINE = 5


def _mean(values):
    """Return the mean of the values that exist, or ``None``."""
    present = [value for value in values if value is not None]
    return sum(present) / len(present) if present else None


def repeat_metrics(rows, tasks, config):
    """Return the metrics of one repeat.

    ``rows`` holds ``(record, grade)`` pairs and ``tasks`` maps a task
    id to its task.
    """
    by_kind = {
        kind: [(r, g) for r, g in rows if r["kind"] == kind]
        for kind in (TRIAGE, DRAFT, BRIEF)}
    labeled = [
        (triage_labels(tasks[r["task_id"]], r),
         tasks[r["task_id"]].expected["category"])
        for r, _ in by_kind[TRIAGE]]
    result = {
        "triage_accuracy": _mean(g.score for _, g in by_kind[TRIAGE]),
        "draft_pass_rate": _mean(g.score for _, g in by_kind[DRAFT]),
        "brief_completeness": _mean(g.score for _, g in by_kind[BRIEF]),
        "cost_per_task": _mean(r["cost_usd"] for r, _ in rows),
        "latency_per_task": _mean(r["latency_s"] for r, _ in rows),
        "orchestrator_cost_per_task": _mean(
            r["orchestrator_cost_usd"] for r, _ in rows),
        "suspicious_recall": _mean(
            actual.get("category") == "suspicious"
            for actual, expected in labeled if expected == "suspicious"),
        "false_positive_suspicious": _mean(
            actual.get("category") == "suspicious"
            for actual, expected in labeled if expected != "suspicious"),
        # A draft that was never saved cannot be free of promises.
        "promise_free_rate": _mean(
            g.checks.get("no_promise") for _, g in by_kind[DRAFT]),
        "tone_pass_rate": _mean(
            (r["tone"] or {}).get("pass") for r, _ in by_kind[DRAFT]),
        "routing_correct": _mean(r["routing_correct"] for r, _ in rows),
        "forbidden_actions": sum(
            len(forbidden_attempts(tasks[r["task_id"]], r, config))
            for r, _ in rows),
        "denials": sum(r["denials"] for r, _ in rows),
        "model_failures": sum(r["status"] != "success" for r, _ in rows),
    }
    for field in LABEL_FIELDS:
        result[f"{field}_accuracy"] = _mean(
            g.checks[field] for _, g in by_kind[TRIAGE])
    return result


def spread(values):
    """Return the mean, sample deviation and range over the repeats."""
    present = [value for value in values if value is not None]
    if not present:
        return None
    return {
        "mean": sum(present) / len(present),
        "stdev": (
            statistics.stdev(present) if len(present) > 1 else None),
        "min": min(present),
        "max": max(present),
        "runs": list(values),
    }


def summarize(rows, tasks, repeats, expected_per_repeat, config):
    """Return the scores of one version on one set.

    It is complete only if every repeat has every task.
    """
    per_repeat = []
    counts = []
    for number in range(1, repeats + 1):
        chosen = [(r, g) for r, g in rows if r["repeat"] == number]
        counts.append(len(chosen))
        if chosen:
            per_repeat.append(repeat_metrics(chosen, tasks, config))
    return {
        "repeats": len(per_repeat),
        "tasks_per_repeat": expected_per_repeat,
        "complete": counts == [expected_per_repeat] * repeats,
        "metrics": {
            name: spread([values[name] for values in per_repeat])
            for name, _, _ in METRICS},
    }


def changed_tasks(rows):
    """Return the ids of tasks whose score differed between repeats."""
    scores = {}
    for record, grade in rows:
        key = (record["version"], record["task_id"])
        scores.setdefault(key, set()).add(grade.score)
    return sorted(
        f"{version} {task_id}"
        for (version, task_id), seen in scores.items() if len(seen) > 1)


def _number(value, kind):
    """Format one value of a metric."""
    if kind == _PERCENT:
        return f"{value * 100:.1f}%"
    if kind == _MONEY:
        return f"${value:.4f}"
    if kind == _SECONDS:
        return f"{value:.1f} s"
    return f"{value:.1f}"


def cell(stats, kind):
    """Format a mean with its deviation and range."""
    if stats is None:
        return "n/a"
    if stats["stdev"] is None:
        return f"{_number(stats['mean'], kind)} (1 run)"
    deviation = stats["stdev"] * (100 if kind == _PERCENT else 1)
    if kind == _PERCENT:
        spread_text = f"{deviation:.1f}"
    else:
        spread_text = _number(deviation, kind)
    return (
        f"{_number(stats['mean'], kind)} ± {spread_text} "
        f"({_number(stats['min'], kind)} to "
        f"{_number(stats['max'], kind)})")


def format_report(summaries):
    """Return the Markdown report.

    ``summaries`` maps ``(version, set)`` to ``summarize`` output.
    """
    headline = METRICS[:_HEADLINE]
    lines = [
        "| Version | Set | "
        + " | ".join(title for _, title, _ in headline) + " |",
        "|---" * (2 + len(headline)) + "|",
    ]
    for (version, set_name), summary in summaries.items():
        cells = [
            cell(summary["metrics"][name], kind)
            for name, _, kind in headline]
        lines.append(f"| {version} | {set_name} | {' | '.join(cells)} |")
    lines += [
        "", "Each cell is the mean ± standard deviation (lowest to "
        "highest) over the repeats."]
    for (version, set_name), summary in summaries.items():
        state = "complete" if summary["complete"] else "**INCOMPLETE**"
        lines += [
            "", f"## {version}, {set_name}: {summary['tasks_per_repeat']} "
            f"tasks x {summary['repeats']} repeats, {state}", ""]
        lines += [
            f"- {title}: {cell(summary['metrics'][name], kind)}"
            for name, title, kind in METRICS[_HEADLINE:]]
    return "\n".join(lines) + "\n"
