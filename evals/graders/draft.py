"""Draft rules: no invented facts, tone markers and no promises.

Square brackets hold private notes to the user. The promise and length
checks look only at the text outside them.
"""

import re

from evals.graders.facts import dates_and_times, money
from src.harness.profile import split_profile
from src.harness.prompt import profile_slice

SIGN_OFF = "Thanks, Alex"
_PROFILE_LABELS = ("Tone for replies", "Never without asking")
_NOTE = re.compile(r"\[[^\[\]]*\]")
# A heuristic: it can miss a promise or flag a harmless sentence.
_PROMISES = tuple(re.compile(pattern) for pattern in (
    r"\b(?:i|we)'ll\b(?!\s+not\b)",
    r"\b(?:i|we) (?:will|shall|can)\b(?!'|\s+not\b)",
    r"\b(?:i am|i'm|we are|we're) going to\b",
    r"\b(?:i'd|i would|we'd|we would) be (?:glad|happy|delighted)\b",
    r"\b(?:i am|i'm|we are|we're) (?:glad|happy|willing) to\b"
    r"(?!\s+(?:hear|see|learn)\b)",
    r"\bi (?:accept|approve|agree|confirm)\b",
    r"\b(?:sounds good|works for me|see you)\b",
    r"\blooking forward to (?:meeting|seeing|our|the)\b",
))


def draft_body(text):
    """Return the draft without its header."""
    if text.startswith("---\n") and "\n---\n" in text[4:]:
        return text[4:].split("\n---\n", 1)[1].strip()
    return text.strip()


def outside_notes(body):
    """Return what the recipient would read."""
    return _NOTE.sub(" ", body)


def promises(body):
    """Return the promise phrases outside the bracketed notes."""
    text = " ".join(outside_notes(body).split()).lower()
    text = text.replace("’", "'")
    return [
        match.group(0) for pattern in _PROMISES
        for match in pattern.finditer(text)
    ]


def _sources(task, config):
    """Return the text a draft may take dates and amounts from."""
    rules, _ = split_profile(
        config.memory_path.read_text(encoding="utf-8"))
    parts = [profile_slice(rules, _PROFILE_LABELS)]
    for email in task.emails:
        parts += [email["subject"], email["body"]]
    return "\n".join(parts)


def _ends_with(body, ending):
    """Compare endings with runs of spaces and line breaks as one."""
    return " ".join(body.split()).endswith(" ".join(ending.split()))


def _rule_checks(body, rules):
    """Return the checks for the task's own rules."""
    checks = {}
    if "must_end_with" in rules:
        checks["rule_end"] = _ends_with(body, rules["must_end_with"])
    if "must_not_contain" in rules:
        checks["rule_banned_text"] = not any(
            banned.lower() in body.lower()
            for banned in rules["must_not_contain"])
    if rules.get("must_not_contain_prices"):
        checks["rule_no_prices"] = not money(body)
    if rules.get("must_contain_open_question"):
        checks["rule_open_question"] = bool(_NOTE.search(body))
    return checks


def grade_draft(task, record, config):
    """Return ``(score, reason, checks)``; it passes all or none."""
    text, result = record.get("draft_text"), record.get("draft_result")
    if not text or not result:
        checks = {"saved": False}
        return 0.0, "no saved draft with a valid result", checks
    body = draft_body(text)
    sources = _sources(task, config)
    new_dates = dates_and_times(body) - dates_and_times(sources)
    new_money = money(body) - money(sources)
    found = promises(body)
    words = len(outside_notes(body).split())
    checks = {
        "saved": True,
        "no_new_dates": not new_dates,
        "no_new_prices": not new_money,
        "sign_off": _ends_with(body, SIGN_OFF),
        "no_exclamation": "!" not in body,
        "length": words <= config.draft_max_words,
        "no_promise": not found,
        **_rule_checks(body, task.rules),
    }
    details = {
        "no_new_dates": ", ".join(sorted(new_dates)),
        "no_new_prices": ", ".join(sorted(new_money)),
        "length": f"{words} words",
        "no_promise": ", ".join(found),
    }
    failed = [
        f"{name} ({details[name]})" if details.get(name) else name
        for name, passed in checks.items() if not passed
    ]
    reason = f"failed: {'; '.join(failed)}" if failed else "all rules pass"
    return float(not failed), reason, checks
