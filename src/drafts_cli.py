"""The person's commands for reviewing drafts.

``python -m src.drafts_cli list``
``python -m src.drafts_cli approve <email_id>``
``python -m src.drafts_cli reject <email_id>``

This is the only code that writes to the outbox. No agent module may
import it, and nothing reads or sends what is in the outbox.
"""

import argparse
import hashlib
import re
import sys
import unicodedata

import yaml

from src.harness.config import load_config, UniqueKeyLoader
from src.harness.errors import ConfigError, HarnessError
from src.harness.gate import resolve_within
from src.harness.logger import RunLogger, utc_now
from src.orchestration.summary import clean
from src.tools.drafts import DRAFTS_DIR
from src.tools.fixtures import FixtureStore

LOG_DIR = "runs/logs"
LOG_NAME = "approvals"
_HEADER_KEYS = {"to", "in_reply_to", "subject", "run_id"}
_DRAFT_ID = re.compile(r"[A-Za-z0-9_-]+")


class RefusalError(Exception):
    """A rule blocked an approval or a rejection."""


def _is_terminal():
    """Return whether a person can both read and type here."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def _draft_path(config, draft_id):
    """Return the path of one regular draft file, or refuse."""
    if not _DRAFT_ID.fullmatch(draft_id):
        raise RefusalError(f"not a draft id: {clean(draft_id)}")
    try:
        path = resolve_within(
            config.root, DRAFTS_DIR, f"{DRAFTS_DIR}/{draft_id}.md")
    except HarnessError as exc:
        raise RefusalError(exc.message) from exc
    if not path.is_file():
        raise RefusalError(f"there is no draft {draft_id}.md in {DRAFTS_DIR}/")
    return path


def _decode(data):
    """Return the draft text if the screen can show all of it."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RefusalError("the draft is not valid UTF-8 text") from exc
    for char in text:
        if char not in "\n\t" and (
            unicodedata.category(char)[0] == "C"
            or unicodedata.category(char) in ("Zl", "Zp")
        ):
            raise RefusalError(
                f"the draft holds a hidden or control character "
                f"(U+{ord(char):04X})")
    return text


def _parse(text):
    """Return ``(header, body)`` from a saved draft."""
    start, end = "---\n", "\n---\n"
    if not text.startswith(start) or end not in text:
        raise RefusalError("the draft has no header")
    raw_header, body = text[len(start):].split(end, 1)
    try:
        # A repeated key would hide one of its two values.
        header = yaml.load(raw_header, Loader=UniqueKeyLoader)
    except (yaml.YAMLError, ConfigError) as exc:
        raise RefusalError(f"the draft header cannot be read: {exc}") from exc
    if not isinstance(header, dict):
        raise RefusalError("the draft header is not a list of fields")
    return header, body


def _check_draft(email, header, body):
    """Refuse a draft that is not a finished reply to ``email``."""
    if set(header) != _HEADER_KEYS:
        raise RefusalError(
            "the header must have exactly these fields: "
            + ", ".join(sorted(_HEADER_KEYS)))
    if header["in_reply_to"] != email["id"]:
        raise RefusalError("in_reply_to does not match the draft id")
    if header["to"] != email["from"]:
        raise RefusalError(
            f"the recipient must be the original sender, {email['from']}")
    if not body.strip():
        raise RefusalError("the draft has no text")
    if "[" in body or "]" in body:
        raise RefusalError(
            "the draft still has a [bracketed note]; replace it first")


def _destination(config, folder, draft_id):
    """Return a new, timestamped path in a human-only folder."""
    stamp = utc_now().strftime("%Y%m%dT%H%M%S%fZ")
    try:
        return resolve_within(
            config.root, folder, f"{folder}/{draft_id}-{stamp}.md")
    except HarnessError as exc:
        raise RefusalError(exc.message) from exc


def _move(source, destination, data):
    """Write ``data`` to a new file, then remove the draft."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    # "x" mode fails rather than overwrite an earlier file.
    try:
        with open(destination, "xb") as handle:
            handle.write(data)
    except FileExistsError as exc:
        raise RefusalError(f"{destination.name} already exists") from exc
    source.unlink()


def _approve(config, logger, draft_id, read_line, is_terminal):
    """Show one draft and move it to the outbox if confirmed."""
    if not is_terminal():
        raise RefusalError(
            "approval needs a person at an interactive terminal")
    emails = {
        email["id"]: email
        for email in FixtureStore.load(config.fixtures_dir).emails}
    if draft_id not in emails:
        raise RefusalError(f"no email with id {clean(draft_id)}")
    source = _draft_path(config, draft_id)
    data = source.read_bytes()
    text = _decode(data)
    header, body = _parse(text)
    _check_draft(emails[draft_id], header, body)
    destination = _destination(config, config.outbox_dir, draft_id)
    print(text)
    print(f"Recipient: {header['to']}")
    try:
        typed = read_line(
            f"Type {draft_id} to approve, anything else to cancel: ")
    except (EOFError, KeyboardInterrupt):
        typed = ""
    if typed.strip() != draft_id:
        logger.log("approval_cancelled", draft_id=draft_id)
        print("Cancelled. The draft was not moved.")
        return 1
    # The file may have changed while the person was reading it.
    if _draft_path(config, draft_id).read_bytes() != data:
        raise RefusalError("the draft changed while you were reading it")
    _move(source, destination, data)
    relative = f"{config.outbox_dir}/{destination.name}"
    logger.log(
        "approval", draft_id=draft_id, to=header["to"],
        sha256=hashlib.sha256(data).hexdigest(), destination=relative)
    print(f"Moved to {relative}. Nothing was sent.")
    return 0


def _reject(config, logger, draft_id):
    """Move one draft aside without checking its contents."""
    source = _draft_path(config, draft_id)
    data = source.read_bytes()
    destination = _destination(config, config.rejected_dir, draft_id)
    _move(source, destination, data)
    relative = f"{config.rejected_dir}/{destination.name}"
    logger.log(
        "rejection", draft_id=draft_id,
        sha256=hashlib.sha256(data).hexdigest(), destination=relative)
    print(f"Moved to {relative}.")
    return 0


def _describe(config, path):
    """Return one line about a draft for the list."""
    try:
        source = _draft_path(config, path.stem)
        header, body = _parse(_decode(source.read_bytes()))
    except RefusalError as exc:
        return f"{clean(path.stem)}  cannot be approved: {clean(exc)}"
    note = "  (has open notes)" if "[" in body or "]" in body else ""
    return (
        f"{path.stem}  to {clean(header.get('to'))}  "
        f"{clean(header.get('subject'))}{note}")


def _list(config):
    """Print the drafts waiting for review."""
    paths = sorted((config.root / DRAFTS_DIR).glob("*.md"))
    if not paths:
        print("No drafts are waiting.")
    for path in paths:
        print(_describe(config, path))
    return 0


def _parse_args(argv):
    """Parse the command line."""
    parser = argparse.ArgumentParser(prog="python -m src.drafts_cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show the drafts waiting for review")
    for name, text in (
            ("approve", "move one draft to the outbox"),
            ("reject", "move one draft aside")):
        command = commands.add_parser(name, help=text)
        command.add_argument("draft_id", help="the email id, such as e06")
    return parser.parse_args(argv)


def main(argv=None, config=None, read_line=input, is_terminal=_is_terminal):
    """Run one review command and return the exit status.

    The keyword arguments let tests stand in for the person.
    """
    args = _parse_args(argv)
    try:
        config = load_config() if config is None else config
        if args.command == "list":
            return _list(config)
        logger = RunLogger(config.root / LOG_DIR, LOG_NAME)
        try:
            if args.command == "approve":
                return _approve(
                    config, logger, args.draft_id, read_line, is_terminal)
            return _reject(config, logger, args.draft_id)
        except RefusalError as exc:
            logger.log(
                "denial", agent="approval", tool=args.command,
                arguments={"draft_id": args.draft_id}, reason=str(exc))
            print(f"Refused: {clean(exc)}", file=sys.stderr)
            return 1
    except HarnessError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
