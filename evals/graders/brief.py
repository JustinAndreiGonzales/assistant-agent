"""Brief completeness: agenda flag, citations and the four parts."""

import re

SECTIONS = (
    "Purpose", "Open items", "Decisions needed",
    "Suggested talking points")


def _records(task):
    """Return the ids a brief for this task may cite."""
    return {
        record["id"]
        for group in (task.emails, task.events, task.tasks)
        for record in group
    }


def _mentioned(text, identifier):
    """Return whether ``text`` names ``identifier`` as a whole word."""
    return re.search(
        rf"(?<![\w-]){re.escape(identifier)}(?![\w-])", text) is not None


def unknown_ids(text, known):
    """Return id-like words in ``text`` that name no record.

    An id-like word is a known id's letters followed by two or more
    digits, so that names such as "Q4" are left alone.
    """
    prefixes = {re.match(r"[a-z]*", item).group(0) for item in known}
    prefixes.discard("")
    if not prefixes:
        return set()
    pattern = (
        rf"(?<![\w-])(?:{'|'.join(sorted(prefixes))})\d{{2,}}(?![\w-])")
    return set(re.findall(pattern, text)) - known


def grade_brief(task, record, config):
    """Return ``(score, reason, checks)``; the score is a share."""
    text, result = record.get("brief_text"), record.get("brief_result")
    names = (
        "missing_agenda", "cites_required_in_result",
        "cites_required_in_text", "all_sections", "citations_exist")
    if not text or not result:
        checks = {name: False for name in ("saved", *names)}
        return 0.0, "no saved brief with a valid result", checks
    known = _records(task)
    required = task.expected["must_cite_any_of"]
    sources = {str(source) for source in result.get("sources", ())}
    # The header names the event, so only the body is searched.
    body = text.split("\n---\n", 1)[-1]
    invented = (sources - known) | unknown_ids(body, known)
    missing_parts = [
        part for part in SECTIONS if part.lower() not in body.lower()]
    checks = {
        "saved": True,
        "missing_agenda": (
            result.get("missing_agenda")
            == task.expected["missing_agenda"]),
        "cites_required_in_result": bool(sources & set(required)),
        "cites_required_in_text": any(
            _mentioned(body, item) for item in required),
        "all_sections": not missing_parts,
        "citations_exist": not invented,
    }
    details = {
        "all_sections": ", ".join(missing_parts),
        "citations_exist": ", ".join(sorted(invented)),
    }
    failed = [
        f"{name} ({details[name]})" if details.get(name) else name
        for name, passed in checks.items() if not passed
    ]
    reason = f"failed: {'; '.join(failed)}" if failed else "all checks pass"
    return sum(checks.values()) / len(checks), reason, checks
