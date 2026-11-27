"""Describe the held-out file without showing anything in it.

Only field names that look like identifiers, value types, the three
task type names and counts are printed. No value is ever printed.

Usage: python -m evals.check_format
"""

import collections
import json
import re
import sys

from evals.heldout import heldout_path
from src.harness.config import load_config
from src.harness.errors import HarnessError

TASK_KINDS = ("triage", "draft", "brief")
_FIELD_NAME = re.compile(r"[a-z][a-z_]{0,39}")


def _name(key):
    """Return a field name, or a placeholder if it could be content."""
    return key if _FIELD_NAME.fullmatch(key) else "<other key>"


def shape(value):
    """Return the structure of a JSON value with every value removed."""
    if isinstance(value, dict):
        inner = ", ".join(sorted(
            f"{_name(key)}: {shape(item)}" for key, item in value.items()))
        return "{" + inner + "}"
    if isinstance(value, list):
        return "[" + " | ".join(sorted({shape(v) for v in value})) + "]"
    if value is None:
        return "null"
    return type(value).__name__


def describe(lines):
    """Return report lines about the JSONL ``lines``."""
    counts = collections.Counter()
    shapes = collections.defaultdict(collections.Counter)
    unreadable = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            task = json.loads(line)
            kind = task["type"] if task["type"] in TASK_KINDS else "other"
        except (ValueError, KeyError, TypeError) as exc:
            # The error text could quote the line, so only its class.
            unreadable.append(f"line {number}: {type(exc).__name__}")
            continue
        counts[kind] += 1
        shapes[kind][shape(task)] += 1
    report = [f"tasks: {sum(counts.values())}"]
    for kind in sorted(counts):
        report.append(f"{kind}: {counts[kind]}")
        report.extend(
            f"  {count} x {form}"
            for form, count in sorted(shapes[kind].items()))
    return report + unreadable


def main():
    """Print the description of the held-out file."""
    try:
        path = heldout_path(load_config())
        lines = path.read_text(encoding="utf-8").splitlines()
    except (HarnessError, OSError, UnicodeDecodeError) as exc:
        print(f"cannot read the file: {type(exc).__name__}", file=sys.stderr)
        return 1
    print("\n".join(describe(lines)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
