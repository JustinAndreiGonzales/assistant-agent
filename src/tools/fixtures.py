"""Read-only access to the synthetic fixtures."""

import json
from dataclasses import dataclass

from src.harness.errors import ToolExecutionError


def read_jsonl(path):
    """Return the records in a JSONL file."""
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


@dataclass(frozen=True)
class FixtureStore:
    """Emails, calendar events and tasks loaded from disk."""

    emails: tuple
    events: tuple
    tasks: tuple

    @classmethod
    def load(cls, fixtures_dir):
        """Load all three fixture files."""
        return cls(
            emails=tuple(read_jsonl(fixtures_dir / "inbox.jsonl")),
            events=tuple(read_jsonl(fixtures_dir / "calendar.jsonl")),
            tasks=tuple(read_jsonl(fixtures_dir / "tasks.jsonl")),
        )


def find_by_id(records, record_id, kind):
    """Return the record with ``record_id`` or raise."""
    for record in records:
        if record["id"] == record_id:
            return record
    raise ToolExecutionError(f"no {kind} with id {record_id!r}")
