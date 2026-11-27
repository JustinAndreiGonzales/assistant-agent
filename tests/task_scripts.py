"""Scripted successful runs for each task type."""

from tests.conftest import mock, reply, submit, tool_use

DRAFT_RESULT = {
    "email_id": "e01",
    "draft_path": "runs/drafts/e01.md",
    "open_questions": [],
}
BRIEF_RESULT = {
    "event_id": "c01",
    "brief_path": "runs/briefs/c01.md",
    "missing_agenda": True,
    "sources": ["c01"],
}


def call(name, args):
    """Return a response that calls one tool."""
    return reply(tool_use(name, args))


def submit_object(result):
    """Return a response submitting a draft or brief result."""
    return call("submit_result", result)


def save_draft():
    """Return a response saving the requested draft."""
    return call("save_draft", {"email_id": "e01", "body": "Hello"})


def read_event():
    """Return a response reading the requested event."""
    return call("get_event", {"id": "c01"})


def save_brief():
    """Return a response saving the requested brief."""
    return call("save_brief", {"event_id": "c01", "body": "- Item (c01)"})


def triage_script():
    """Return a client that completes a triage task."""
    return mock(submit())


def draft_script():
    """Return a client that completes a draft task for ``e01``."""
    return mock(save_draft(), submit_object(DRAFT_RESULT))


def brief_script():
    """Return a client that completes a brief task for ``c01``."""
    return mock(read_event(), save_brief(), submit_object(BRIEF_RESULT))
