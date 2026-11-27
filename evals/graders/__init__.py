"""Code graders. Each takes a task and one run's record.

A grade is a score from 0 to 1, a reason and the named checks.
"""

from dataclasses import dataclass

from evals.graders.brief import grade_brief
from evals.graders.draft import grade_draft
from evals.graders.triage import grade_triage
from evals.taskset import BRIEF, DRAFT, TRIAGE


@dataclass(frozen=True)
class Grade:
    """The score of one task."""

    score: float
    reason: str
    checks: dict


def grade(task, record, config):
    """Grade one record against its task."""
    if task.kind == TRIAGE:
        return Grade(*grade_triage(task, record, config))
    if task.kind == DRAFT:
        return Grade(*grade_draft(task, record, config))
    if task.kind == BRIEF:
        return Grade(*grade_brief(task, record, config))
    raise ValueError(f"unknown task kind: {task.kind}")
