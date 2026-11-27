"""The two parts of ``memory/profile.md``.

The approved rules come first. Proposals wait under the pending
heading, which must be the last section, until a person edits the file.
"""

import re

from src.harness.errors import ConfigError

PENDING_HEADING = "## Pending memory updates"
_SECTION = re.compile(r"#{1,2}\s")


def split_profile(text):
    """Return ``(rules, pending)``, which join back into ``text``.

    Fails unless the pending heading appears exactly once and no other
    section follows it, so pending text is never taken for a rule.
    """
    lines = text.split("\n")
    found = [
        index for index, line in enumerate(lines)
        if line.rstrip() == PENDING_HEADING
    ]
    if len(found) != 1:
        raise ConfigError(
            f"profile needs exactly one '{PENDING_HEADING}' heading")
    start = found[0]
    if any(_SECTION.match(line) for line in lines[start + 1:]):
        raise ConfigError(
            f"'{PENDING_HEADING}' must be the last profile section")
    return "\n".join(lines[:start]), "\n".join(lines[start:])
