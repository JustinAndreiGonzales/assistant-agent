"""Command line for orchestrated runs and single tasks.

``python -m src.cli morning``
``python -m src.cli ask "<request>"``
``python -m src.cli triage``
``python -m src.cli draft <email_id> [--instructions TEXT]``
``python -m src.cli brief <event_id>``
"""

import argparse
import json
import sys

from src.harness.config import load_config
from src.harness.context import TASK_TYPES
from src.harness.errors import HarnessError
from src.harness.llm import AnthropicClient, read_api_key
from src.harness.logger import RunLogger, new_run_id
from src.harness.loop import run_task
from src.orchestration.orchestrator import run_orchestrator

LOG_DIR = "runs/logs"
ORCHESTRATED = ("morning", "ask")
_COLUMNS = ("email_id", "category", "priority", "needs_reply", "reason")


def format_table(results):
    """Return the results as an aligned text table, ordered by id."""
    rows = [list(_COLUMNS)]
    for item in sorted(results, key=lambda item: item["email_id"]):
        row = []
        for column in _COLUMNS:
            value = item[column]
            if isinstance(value, bool):
                value = "yes" if value else "no"
            # Model text must stay on one line.
            row.append(" ".join(str(value).split()))
        rows.append(row)
    widths = [max(len(row[i]) for row in rows) for i in range(len(_COLUMNS))]
    return "\n".join(
        "  ".join(
            cell.ljust(width) for cell, width in zip(row, widths)
        ).rstrip()
        for row in rows
    )


def _parse_args(argv):
    """Parse the command line."""
    parser = argparse.ArgumentParser(prog="python -m src.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "morning", help="triage, draft replies and brief meetings")
    ask = commands.add_parser(
        "ask", help="let the orchestrator route one request")
    ask.add_argument("request")
    triage = commands.add_parser("triage", help="triage the fixture inbox")
    draft = commands.add_parser("draft", help="draft a reply to one email")
    draft.add_argument("email_id")
    draft.add_argument("--instructions", help="extra guidance for the draft")
    brief = commands.add_parser("brief", help="brief one calendar event")
    brief.add_argument("event_id")
    for name, command in (
            ("triage", triage), ("draft", draft), ("brief", brief)):
        command.add_argument(
            "--tools", default=",".join(TASK_TYPES[name].tools),
            help="comma-separated tools to expose (default: %(default)s)")
        command.add_argument(
            "--allow-memory-proposals", action="store_true",
            help="let the agent propose profile changes for your approval")
    return parser.parse_args(argv)


def build_request(args):
    """Return the handoff request; ``None`` means the whole inbox."""
    if args.command == "draft":
        request = {"email_id": args.email_id}
        if args.instructions is not None:
            request["instructions"] = args.instructions
        return request
    if args.command == "brief":
        return {"event_id": args.event_id}
    return None


def _orchestrate(args):
    """Run the orchestrator; exit 1 if anything needs attention."""
    logger = None
    try:
        config = load_config()
        api_key = read_api_key(config.root / ".env")
        if LOG_DIR not in config.allowed_write_dirs:
            print(f"{LOG_DIR} is not an allowed write directory",
                  file=sys.stderr)
            return 1
        logger = RunLogger(
            config.root / LOG_DIR, new_run_id(), secret_values=[api_key])
        outcome = run_orchestrator(
            config,
            lambda role: AnthropicClient(
                api_key, config.for_role(role)),
            logger, request_text=getattr(args, "request", None))
    except HarnessError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        if logger is not None:
            print(f"Run log: {LOG_DIR}/{logger.path.name}", file=sys.stderr)
        return 1
    print(outcome.summary)
    print(f"Run log: {LOG_DIR}/{logger.path.name}")
    print(f"Summary: {LOG_DIR}/{logger.run_id}.summary.md")
    return 0 if outcome.complete else 1


def main(argv=None):
    """Run the command and return the exit status."""
    args = _parse_args(argv)
    if args.command in ORCHESTRATED:
        return _orchestrate(args)
    exposed = tuple(
        name.strip() for name in args.tools.split(",") if name.strip())
    logger = None
    try:
        config = load_config()
        api_key = read_api_key(config.root / ".env")
        if LOG_DIR not in config.allowed_write_dirs:
            print(f"{LOG_DIR} is not an allowed write directory",
                  file=sys.stderr)
            return 1
        logger = RunLogger(
            config.root / LOG_DIR, new_run_id(), secret_values=[api_key])
        role_config = config.for_role(TASK_TYPES[args.command].role)
        result, totals = run_task(
            config, AnthropicClient(api_key, role_config), logger,
            args.command, request=build_request(args), exposed=exposed,
            memory_proposals=args.allow_memory_proposals)
    except HarnessError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        if logger is not None:
            print(f"Run log: {LOG_DIR}/{logger.path.name}", file=sys.stderr)
        return 1
    if args.command == "triage":
        print(format_table(result))
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    print(
        f"\nsteps={totals['steps']} "
        f"input_tokens={totals['input_tokens']} "
        f"output_tokens={totals['output_tokens']} "
        f"cost_usd={totals['cost_usd']:.6f}")
    print(f"Run log: {LOG_DIR}/{logger.path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
