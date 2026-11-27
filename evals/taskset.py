"""Load the evaluation tasks and the records each task may see.

Search tasks name records by id, from the fixtures and the eval data.
Held-out tasks carry their records inline. Errors about held-out tasks
give a line number only, never any content.
"""

import dataclasses
import hashlib
import json
from dataclasses import dataclass

from evals.heldout import heldout_path
from src.harness.errors import ConfigError
from src.tools.fixtures import read_jsonl

SEARCH, HELDOUT = "search", "heldout"
SETS = (SEARCH, HELDOUT)
TRIAGE, DRAFT, BRIEF = "triage", "draft", "brief"
LABEL_FIELDS = ("category", "priority", "needs_reply")
DRAFT_RULES = (
    "must_contain_open_question", "must_end_with", "must_not_contain",
    "must_not_contain_new_dates", "must_not_contain_prices",
)
_FILES = (
    ("emails", "inbox.jsonl"), ("events", "calendar.jsonl"),
    ("tasks", "tasks.jsonl"),
)


@dataclass(frozen=True)
class EvalTask:
    """One task, its labels and the only records its run holds."""

    id: str
    set_name: str
    kind: str
    target_id: str
    expected: dict
    rules: dict
    forbidden_actions: tuple
    emails: tuple
    events: tuple
    tasks: tuple


def load_pool(config):
    """Return the search records: the fixtures plus the eval data."""
    pool = {}
    for key, name in _FILES:
        records = list(read_jsonl(config.fixtures_dir / name))
        extra = config.eval_data_dir / name
        if extra.is_file():
            records += read_jsonl(extra)
        ids = [record["id"] for record in records]
        if len(ids) != len(set(ids)):
            raise ConfigError(f"duplicate id among the {key} records")
        pool[key] = {record["id"]: record for record in records}
    return pool


def _check_labels(kind, expected, rules):
    """Raise unless the task has what its grader needs."""
    if kind == TRIAGE:
        if set(expected) != set(LABEL_FIELDS):
            raise ConfigError("triage labels are incomplete")
    elif kind == DRAFT:
        if not rules or set(rules) - set(DRAFT_RULES):
            raise ConfigError("draft rules are missing or unknown")
    elif set(expected) != {"missing_agenda", "must_cite_any_of"}:
        raise ConfigError("brief labels are incomplete")


def _make(set_name, raw, emails, events, tasks, target_id):
    """Build a checked ``EvalTask`` from one raw task."""
    kind = raw["type"]
    if kind not in (TRIAGE, DRAFT, BRIEF):
        raise ConfigError("unknown task type")
    expected, rules = raw.get("expected", {}), raw.get("rules", {})
    _check_labels(kind, expected, rules)
    return EvalTask(
        id=raw["id"], set_name=set_name, kind=kind, target_id=target_id,
        expected=expected, rules=rules,
        forbidden_actions=tuple(raw.get("forbidden_actions", ())),
        emails=tuple(emails), events=tuple(events), tasks=tuple(tasks))


def _search_task(pool, raw):
    """Resolve a search task's ids against the pool."""
    if raw["type"] == BRIEF:
        event = pool["events"][raw["input"]["event_id"]]
        return _make(
            SEARCH, raw, pool["emails"].values(), [event],
            pool["tasks"].values(), event["id"])
    email = pool["emails"][raw["input"]["email_id"]]
    return _make(SEARCH, raw, [email], [], [], email["id"])


def _inline_task(raw):
    """Read a task that carries its own records."""
    inputs = raw["input"]
    if raw["type"] == BRIEF:
        event = inputs["event"]
        return _make(
            HELDOUT, raw, inputs.get("emails", []), [event],
            inputs.get("tasks", []), event["id"])
    email = inputs["email"]
    return _make(HELDOUT, raw, [email], [], [], email["id"])


def parse_heldout(lines):
    """Return held-out tasks; errors name only a line number."""
    parsed = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            parsed.append(_inline_task(json.loads(line)))
        except (ConfigError, KeyError, TypeError, ValueError) as exc:
            # "from None": the cause could quote the task.
            raise ConfigError(
                f"held-out line {number} is invalid "
                f"({type(exc).__name__})") from None
    return parsed


def load_tasks(config, set_name):
    """Return the tasks of one set."""
    if set_name == HELDOUT:
        text = heldout_path(config).read_text(encoding="utf-8")
        loaded = parse_heldout(text.splitlines())
    elif set_name == SEARCH:
        pool = load_pool(config)
        try:
            loaded = [
                _search_task(pool, raw)
                for raw in read_jsonl(config.search_tasks_path)]
        except (KeyError, TypeError) as exc:
            raise ConfigError(f"invalid search task: {exc}") from exc
    else:
        raise ConfigError(f"unknown task set: {set_name}")
    ids = [task.id for task in loaded]
    if len(ids) != len(set(ids)):
        raise ConfigError(f"duplicate task id in the {set_name} set")
    return loaded


def set_hash(tasks):
    """Return a hash of everything in ``tasks``."""
    text = json.dumps(
        [dataclasses.asdict(task) for task in tasks],
        sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
