"""JSONL run log: one JSON object per event."""

import datetime
import json
import secrets

REDACTED = "[REDACTED]"


def utc_now():
    """Return the current time in UTC."""
    return datetime.datetime.now(datetime.timezone.utc)


def new_run_id():
    """Return a sortable, unique run id."""
    stamp = utc_now().strftime("%Y%m%dT%H%M%S%fZ")
    return f"{stamp}-{secrets.token_hex(3)}"


class RunLogger:
    """Append events for one run to ``<log_dir>/<run_id>.jsonl``."""

    def __init__(self, log_dir, run_id, secret_values=()):
        """Prepare the log; ``secret_values`` are always redacted."""
        log_dir.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.path = log_dir / f"{run_id}.jsonl"
        self._secrets = tuple(value for value in secret_values if value)
        # Who was refused what, for the run summary and run totals.
        self.denials = []

    def log(self, event, **fields):
        """Write one event line."""
        if event == "denial":
            self.denials.append(
                {"agent": fields.get("agent"), "tool": fields.get("tool")})
        record = {
            "ts": utc_now().isoformat(),
            "run_id": self.run_id,
            "event": event,
            **fields,
        }
        line = json.dumps(record, ensure_ascii=False)
        for value in self._secrets:
            line = line.replace(value, REDACTED)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
