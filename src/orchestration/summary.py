"""The run summary a person reads. Code writes all of it."""

import unicodedata

from src.orchestration.dispatch import MORNING


def clean(text):
    """Return model text as one line without control characters.

    Terminal escape sequences or hidden characters could otherwise
    change what the person sees.
    """
    spaced = " ".join(str(text).split())
    return "".join(
        char for char in spaced
        if unicodedata.category(char)[0] != "C")


def _section(title, lines):
    """Return one titled list, showing "none" when it is empty."""
    return [f"## {title}", "", *(lines or ["- none"]), ""]


def _draft_lines(dispatcher):
    """List drafts and their open questions."""
    lines = []
    for email_id, result in dispatcher.drafts.items():
        lines.append(f"- {email_id}: {clean(result['draft_path'])}")
        lines.extend(
            f"  - open question: {clean(question)}"
            for question in result["open_questions"])
    return lines


def _brief_lines(dispatcher):
    """List the finished briefs."""
    return [
        f"- {event_id}: {clean(result['brief_path'])}"
        + (" (no agenda)" if result["missing_agenda"] else "")
        for event_id, result in dispatcher.briefs.items()
    ]


def _suspicious_lines(dispatcher):
    """List suspicious emails with the triage worker's reason."""
    if dispatcher.triage is None:
        return ["- not checked: triage did not complete in this run"]
    return [
        f"- {item['email_id']}: {clean(item['reason'])}"
        for item in dispatcher.triage
        if item["category"] == "suspicious"
    ]


def _blocked_lines(denials):
    """List each refused call; the tool name may be model text."""
    return [
        f"- {clean(item['agent'])}: {clean(item['tool'])}"
        for item in denials
    ]


def is_complete(dispatcher, error):
    """Return whether the run needs no follow-up from a person."""
    return not (error or dispatcher.escalations or dispatcher.outstanding())


def build_summary(dispatcher, run_id, error=None, denials=()):
    """Return the Markdown summary, also for a run that ended early."""
    name = "Morning run" if dispatcher.mode == MORNING else "Request"
    status = "complete" if is_complete(dispatcher, error) else (
        "needs your attention")
    lines = [f"# {name} summary", "", f"Run `{run_id}`: **{status}**", ""]
    if error is not None:
        lines += [
            f"**The run ended early:** {error.code}: "
            f"{clean(error.message)}", ""]
    lines += _section(
        "Drafts awaiting your review", _draft_lines(dispatcher))
    lines += _section("Briefs ready", _brief_lines(dispatcher))
    lines += _section(
        "Suspicious emails flagged", _suspicious_lines(dispatcher))
    lines += _section("Escalated to you", [
        f"- {clean(item['task_id'])}: {item['error_code']}"
        for item in dispatcher.escalations])
    lines += _section("Blocked actions", _blocked_lines(denials))
    lines += _section("Skipped by a limit", [
        f"- {item}" for item in dispatcher.skipped()])
    lines += _section("Not done", [
        f"- {item}" for item in dispatcher.outstanding()])
    config, ledger = dispatcher.config, dispatcher.ledger
    lines += _section("Budget", [
        f"- tokens: {ledger.total_tokens:,} of "
        f"{config.max_tokens_per_run:,}",
        f"- cost: ${ledger.cost_usd:.4f} of "
        f"${config.max_cost_usd_per_run:.2f}",
    ])
    lines.append("Nothing was sent. Review each draft before using it.")
    return "\n".join(lines) + "\n"
