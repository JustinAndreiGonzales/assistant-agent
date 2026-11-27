"""Give each task its own project copy holding only its records."""

import dataclasses
import datetime
import json

from scripts.check_injection import prepare_copy
from src.harness.config import load_config

# Inline emails may leave out when they arrived.
_ARRIVAL_TIME = "T09:00:00"


def dated_emails(emails, today):
    """Date any email without an arrival time to the day before."""
    before = datetime.date.fromisoformat(today) - datetime.timedelta(days=1)
    fallback = f"{before.isoformat()}{_ARRIVAL_TIME}"
    return [{"received": fallback, **email} for email in emails]


def write_records(fixtures_dir, task, today):
    """Replace the fixtures with exactly the task's records."""
    files = (
        ("inbox.jsonl", dated_emails(task.emails, today)),
        ("calendar.jsonl", task.events),
        ("tasks.jsonl", task.tasks),
    )
    for name, records in files:
        text = "".join(
            f"{json.dumps(r, ensure_ascii=False)}\n" for r in records)
        (fixtures_dir / name).write_text(text, encoding="utf-8")


def task_config(config, root):
    """Return the config of one task copy, with the eval task cap."""
    return dataclasses.replace(
        load_config(root),
        max_cost_usd_per_run=config.eval_max_cost_usd_per_task)


def prepare_world(config, task, root):
    """Create the copy for one task and return its config."""
    prepare_copy(config.root, root, include_injection=True)
    world = task_config(config, root)
    write_records(world.fixtures_dir, task, world.today)
    return world
