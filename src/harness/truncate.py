"""Truncate tool output with a visible note."""

import re

_OPEN_TAG = re.compile(r"<untrusted_email [^<>]*>")
_CLOSE_TAG = "</untrusted_email>"
_PARTIAL_TAG = re.compile(r"</?untrusted_email[^<>]*$|<[/a-z_]*$")


def truncate(text, max_chars):
    """Return ``(text, was_truncated)`` limited to ``max_chars``.

    If the cut falls inside an untrusted-email wrapper, the wrapper is
    closed before the note, so the note and later text are never read
    as part of the email.
    """
    if len(text) <= max_chars:
        return text, False
    kept = text[:max_chars]
    visible = _PARTIAL_TAG.sub("", kept)
    unclosed = len(_OPEN_TAG.findall(visible)) - visible.count(_CLOSE_TAG)
    note = (
        f"[truncated: showed {len(visible)} of {len(text)} chars; "
        "narrow the query or fetch one item by id]"
    )
    return visible + _CLOSE_TAG * max(unclosed, 0) + note, True
