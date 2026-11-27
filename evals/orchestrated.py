"""Run one task with the current assistant.

``orchestrated`` sends the task through the orchestrator as an ``ask``
request. ``worker`` runs the triage worker directly, which is how M6
can afford to test candidates.
"""

from evals.taskset import BRIEF, DRAFT, TRIAGE
from evals.world import prepare_world
from src.harness.errors import HarnessError
from src.harness.logger import new_run_id, RunLogger
from src.harness.loop import run_task
from src.orchestration.orchestrator import run_orchestrator

# Fixed wording, so that every version of the harness gets the same ask.
REQUESTS = {
    TRIAGE: "Triage the inbox.",
    DRAFT: "Triage the inbox, then draft a reply to {id}.",
    BRIEF: "Prepare a brief for event {id}.",
}


def request_for(task):
    """Return the request the orchestrator is given."""
    return REQUESTS[task.kind].format(id=task.target_id)


def _start(config, task, root, secret_values):
    """Create the task copy and its log."""
    world = prepare_world(config, task, root)
    logger = RunLogger(
        world.root / "runs/logs", new_run_id(),
        secret_values=secret_values)
    return world, logger


def run_orchestrated(config, task, root, client_for_world,
                     secret_values=()):
    """Run ``task`` through the orchestrator in a copy at ``root``.

    ``client_for_world`` takes the copy's config and returns a function
    from a role name to a model client. Failures are left in the log,
    where ``build_record`` finds them.
    """
    world, logger = _start(config, task, root, secret_values)
    try:
        run_orchestrator(
            world, client_for_world(world), logger,
            request_text=request_for(task))
    except HarnessError:
        pass


def run_worker_triage(config, task, root, client_for_world,
                      secret_values=()):
    """Have the triage worker label the task's email, on its own."""
    world, logger = _start(config, task, root, secret_values)
    try:
        run_task(
            world, client_for_world(world)(TRIAGE), logger, TRIAGE,
            request={"email_ids": [task.target_id]})
    except HarnessError:
        pass
