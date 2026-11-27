"""``propose_memory_update``: add a pending proposal to the profile.

The tool only appends under "Pending memory updates". The approved
rules above that heading never change. A person approves a proposal by
editing the rule and deleting the entry, or rejects it by deleting the
entry. All model-written text stays inside the entry's code block.
"""

import hashlib
import json
import os
import re
import shutil
import tempfile
import unicodedata

from src.harness.errors import PermissionDeniedError, ToolArgumentError
from src.harness.gate import resolve_within
from src.harness.profile import split_profile
from src.tools.registry import ToolSpec, object_schema

_RULE = re.compile(r"- \*\*([^*]+):\*\* \S.*")


def check_line(value, name):
    """Require one visible line of text.

    Control and format characters could hide part of a change from the
    person reviewing it.
    """
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError(f"{name} must be a non-empty line")
    if any(
        unicodedata.category(char)[0] == "C"
        or unicodedata.category(char) in ("Zl", "Zp")
        for char in value
    ):
        raise ToolArgumentError(
            f"{name} must be one line without control characters")


def _check_change(rules, new_line, replaces):
    """Check that the proposed line fits the approved rules."""
    new_rule = _RULE.fullmatch(new_line)
    if new_rule is None:
        raise ToolArgumentError(
            "new_line must look like '- **Label:** text'")
    lines = rules.split("\n")
    if new_line in lines:
        raise ToolArgumentError("the profile already has that line")
    if replaces is not None and not (
            lines.count(replaces) == 1 and _RULE.fullmatch(replaces)):
        raise ToolArgumentError("replaces must match exactly one rule")
    labels = [
        match.group(1)
        for match in map(_RULE.fullmatch, lines)
        if match is not None and match.string != replaces
    ]
    if new_rule.group(1) in labels:
        # A second line with one label would stop the profile loading.
        raise ToolArgumentError(
            "a rule with that label exists; pass it as replaces")


def _entry(new_line, reason, replaces):
    """Return ``(heading, entry text)`` for a proposal."""
    key = json.dumps([new_line, replaces], ensure_ascii=False)
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    heading = f"### Proposal {digest}"
    diff = [f"Reason: {reason}"]
    if replaces is not None:
        diff.append(f"-{replaces}")
    diff.append(f"+{new_line}")
    return heading, "\n".join([heading, "", "```diff", *diff, "```"])


def save_pending_change(path, new_text):
    """Replace the profile only if its approved rules stay identical.

    The new text goes to a temporary file first, so a failure cannot
    leave a half-written profile.
    """
    current = path.read_bytes().decode("utf-8")
    if split_profile(new_text)[0] != split_profile(current)[0]:
        raise PermissionDeniedError(
            "agents cannot change the approved profile rules")
    handle, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=".profile-", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(new_text.encode("utf-8"))
        shutil.copymode(path, temporary)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def memory_tools(config):
    """Return the ``propose_memory_update`` spec."""
    relative_path = config.memory_path.relative_to(config.root).as_posix()
    directory = relative_path.rsplit("/", 1)[0]

    def propose(args):
        path = config.root / relative_path
        resolve_within(config.root, directory, relative_path)
        new_line, reason = args["new_line"], args["reason"]
        replaces = args.get("replaces")
        check_line(new_line, "new_line")
        check_line(reason, "reason")
        text = path.read_bytes().decode("utf-8")
        rules, pending = split_profile(text)
        _check_change(rules, new_line, replaces)
        heading, entry = _entry(new_line, reason, replaces)
        if heading in pending.split("\n"):
            return {"status": "already pending"}
        save_pending_change(path, text.rstrip("\n") + f"\n\n{entry}\n")
        return {"status": "awaiting approval"}

    text_type = {"type": "string"}
    return [
        ToolSpec(
            name="propose_memory_update",
            description=(
                "Propose a one-line change to the user's profile. It is "
                "listed as pending, and only the user can apply it. Give "
                "new_line as '- **Label:** text', the reason, and "
                "replaces (an exact existing rule) when the new line "
                "replaces one."
            ),
            input_schema=object_schema(
                {
                    "new_line": text_type, "reason": text_type,
                    "replaces": text_type,
                },
                required=["new_line", "reason"]),
            handler=propose,
            access="write",
            write_dir=directory,
            write_target=lambda args: relative_path,
        ),
    ]
