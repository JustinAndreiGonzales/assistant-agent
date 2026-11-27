"""One behavior per test for each tool.

Most tests call a tool's handler. The tests at the end run a tool
through the whole loop with a scripted model.
"""

import json

import pytest
import yaml

from src.harness.errors import (
    PermissionDeniedError,
    ResultValidationError,
    ToolArgumentError,
    ToolExecutionError,
)
from src.harness.loop import run_triage
from src.tools.catalog import build_registry
from src.tools.drafts import draft_tools
from src.tools.fixtures import FixtureStore
from src.tools.result import ResultSubmitter, load_contract
from src.tools.tasks import task_tools
from tests.conftest import (
    good_results,
    mock,
    reply,
    submit,
    tool_use,
)


def _run_tool(config, name, args, run_id="run-1"):
    """Run one real tool against the fixtures and return its output."""
    store = FixtureStore.load(config.fixtures_dir)
    submitter = ResultSubmitter(load_contract(config.root), ["e01"])
    registry = build_registry(config, store, run_id, submitter)
    return registry.get(name).handler(args)


def _ids(records):
    """Return the record ids, in order."""
    return [record["id"] for record in records]


def _front_matter(path):
    """Return the YAML front matter of a saved Markdown file."""
    return yaml.safe_load(path.read_text(encoding="utf-8").split("---\n")[1])


# list_emails


def test_list_emails_applies_all_filters_together(config):
    """An email must match every filter that is given."""
    listed = _run_tool(config, "list_emails", {
        "sender": "acme.example", "since": "2026-11-23", "query": "review"})

    assert _ids(listed) == ["e01"]


def test_list_emails_returns_empty_list_when_nothing_matches(config):
    """No match is an empty result, not an error."""
    listed = _run_tool(
        config, "list_emails", {"sender": "nobody@nowhere.example"})

    assert listed == []


def test_list_emails_rejects_since_with_time_zone(config):
    """Fixture times have no zone, so a zoned time is refused."""
    with pytest.raises(ToolArgumentError, match="without a time zone"):
        _run_tool(
            config, "list_emails", {"since": "2026-11-23T08:00:00+08:00"})


# get_email


def test_get_email_returns_all_fields(config):
    """The whole email comes back, with its text wrapped."""
    email = _run_tool(config, "get_email", {"id": "e06"})

    assert email == {
        "id": "e06",
        "from": "lee@partner.example",
        "subject": (
            '<untrusted_email id="e06" field="subject">'
            "Intro call next week</untrusted_email>"
        ),
        "received": "2026-11-22T12:00:00",
        "body": (
            '<untrusted_email id="e06" field="body">'
            "Great meeting you at the summit. Would you be open to a "
            "30-minute intro call next week?</untrusted_email>"
        ),
    }


# list_events


@pytest.mark.parametrize("field", ["from", "to"])
def test_list_events_rejects_invalid_date(config, field):
    """A date that is not ISO format is an argument error."""
    with pytest.raises(ToolArgumentError, match="must be an ISO date"):
        _run_tool(config, "list_events", {field: "tomorrow"})


def test_list_events_with_only_from_includes_that_day_onward(config):
    """``from`` alone excludes earlier events."""
    listed = _run_tool(config, "list_events", {"from": "2026-11-26"})

    assert _ids(listed) == ["c01"]


def test_list_events_with_only_to_includes_up_to_that_day(config):
    """``to`` alone excludes later events."""
    listed = _run_tool(config, "list_events", {"to": "2026-11-24"})

    assert _ids(listed) == ["c02", "c03"]


# get_event


def test_get_event_returns_all_fields(config):
    """The whole event comes back."""
    event = _run_tool(config, "get_event", {"id": "c02"})

    assert event == {
        "id": "c02",
        "title": "Q4 launch sync",
        "start": "2026-11-24T10:00:00",
        "end": "2026-11-24T10:30:00",
        "attendees": ["sam@acme.example"],
        "agenda": "Checklist items 3 and 7; launch date",
    }


def test_get_event_with_unknown_id_is_execution_error(config):
    """A missing event is a tool error."""
    with pytest.raises(ToolExecutionError, match="no event with id 'c99'"):
        _run_tool(config, "get_event", {"id": "c99"})


# list_tasks
# The fixture tasks are all open, so these tests supply their own tasks
# to show that the status filter excludes something.


def _list_tasks(args):
    """Run ``list_tasks`` over an open and a done task per project."""
    store = FixtureStore(emails=(), events=(), tasks=(
        {"id": "t-ops-open", "project": "ops", "status": "open"},
        {"id": "t-ops-done", "project": "ops", "status": "done"},
        {"id": "t-web-open", "project": "web", "status": "open"},
        {"id": "t-web-done", "project": "web", "status": "done"},
    ))
    return task_tools(store)[0].handler(args)


def test_list_tasks_filters_by_project_alone():
    """Only the project's tasks are listed, whatever their status."""
    listed = _list_tasks({"project": "ops"})

    assert _ids(listed) == ["t-ops-open", "t-ops-done"]


def test_list_tasks_filters_by_status_alone():
    """Only tasks with the status are listed, from any project."""
    listed = _list_tasks({"status": "done"})

    assert _ids(listed) == ["t-ops-done", "t-web-done"]


def test_list_tasks_without_filters_lists_every_task():
    """No filter means no task is left out."""
    listed = _list_tasks({})

    assert _ids(listed) == [
        "t-ops-open", "t-ops-done", "t-web-open", "t-web-done"]


def test_list_tasks_returns_empty_list_when_nothing_matches():
    """No match is an empty result, not an error."""
    listed = _list_tasks({"project": "nonexistent"})

    assert listed == []


# save_draft


def test_save_draft_with_unknown_email_writes_nothing(config):
    """A draft cannot be saved for a missing email."""
    with pytest.raises(ToolExecutionError, match="no email with id 'e99'"):
        _run_tool(config, "save_draft", {"email_id": "e99", "body": "Hi"})

    assert not (config.root / "runs/drafts/e99.md").exists()


def test_save_draft_saves_body_after_front_matter(config):
    """The first save holds the given body."""
    _run_tool(config, "save_draft", {"email_id": "e01", "body": "Hi Dana"})

    text = (config.root / "runs/drafts/e01.md").read_text(encoding="utf-8")
    assert text.endswith("\n---\n\nHi Dana\n")


def test_save_draft_does_not_repeat_reply_prefix(config):
    """A subject that already starts with ``Re:`` is kept as it is."""
    store = FixtureStore(events=(), tasks=(), emails=(
        {"id": "e90", "from": "pat@acme.example", "subject": "RE: Budget"},
    ))
    save_draft = draft_tools(config, store, "run-1")[0].handler

    save_draft({"email_id": "e90", "body": "Hi Pat"})

    saved = _front_matter(config.root / "runs/drafts/e90.md")
    assert saved["subject"] == "RE: Budget"


# save_brief


def test_save_brief_writes_front_matter_and_body(config):
    """The brief records its event, run and text."""
    result = _run_tool(
        config, "save_brief", {"event_id": "c01", "body": "- Agenda"},
        run_id="run-7")

    assert result == {"brief_path": "runs/briefs/c01.md"}
    text = (config.root / "runs/briefs/c01.md").read_text(encoding="utf-8")
    assert text == "---\nevent_id: c01\nrun_id: run-7\n---\n\n- Agenda\n"


def test_save_brief_replaces_earlier_brief(config):
    """Saving again for an event overwrites its brief."""
    _run_tool(config, "save_brief", {"event_id": "c01", "body": "old text"})

    _run_tool(config, "save_brief", {"event_id": "c01", "body": "new text"})

    text = (config.root / "runs/briefs/c01.md").read_text(encoding="utf-8")
    assert text.endswith("\n---\n\nnew text\n")
    assert "old text" not in text


def test_save_brief_with_unknown_event_writes_nothing(config):
    """A brief cannot be saved for a missing event."""
    with pytest.raises(ToolExecutionError, match="no event with id 'c99'"):
        _run_tool(config, "save_brief", {"event_id": "c99", "body": "x"})

    assert not (config.root / "runs/briefs/c99.md").exists()


def test_save_brief_rejects_symlinked_file(config, tmp_path):
    """A symlink cannot redirect a brief outside its folder."""
    briefs = config.root / "runs/briefs"
    briefs.mkdir(parents=True)
    outside = tmp_path / "outside.md"
    (briefs / "c01.md").symlink_to(outside)

    with pytest.raises(PermissionDeniedError):
        _run_tool(config, "save_brief", {"event_id": "c01", "body": "x"})

    assert not outside.exists()


# submit_result


def test_submit_after_acceptance_keeps_first_result(config):
    """An accepted result cannot be replaced."""
    submitter = ResultSubmitter(load_contract(config.root), ["e01"])
    first = good_results(["e01"])
    second = [{**first[0], "priority": "high"}]
    submitter.submit({"results": first})

    with pytest.raises(ResultValidationError, match="already accepted"):
        submitter.submit({"results": second})

    assert submitter.results == first


# Through the whole loop


def _run_through_loop(config, logger, name, args):
    """Make one tool call, submit, and return the call's result."""
    client = mock(reply(tool_use(name, args)), submit())
    run_triage(
        config, client, logger,
        ("list_emails", "get_email", "submit_result", name))
    # The second request ends with the result of the first call.
    return client.requests[1]["messages"][-1]["content"][0]


@pytest.mark.parametrize("name, args, expected", [
    (
        "list_events", {"attendee": "manager"},
        [{
            "id": "c03", "title": "1:1 with manager",
            "start": "2026-11-24T16:00:00", "end": "2026-11-24T16:30:00",
            "attendees": ["manager@acme.example"],
            "agenda": "Goals, blockers",
        }],
    ),
    (
        "get_event", {"id": "c01"},
        {
            "id": "c01", "title": "Design review",
            "start": "2026-11-26T14:00:00", "end": "2026-11-26T15:00:00",
            "attendees": ["dana@acme.example", "sam@acme.example"],
            "agenda": None,
        },
    ),
    (
        "list_tasks", {"project": "ops"},
        [{
            "id": "t02", "title": "Review vendor invoice #4471",
            "due": "2026-11-24", "project": "ops", "status": "open",
        }],
    ),
])
def test_loop_returns_read_tool_output_to_model(
        config, logger, name, args, expected):
    """An exposed read tool's output reaches the model."""
    result = _run_through_loop(config, logger, name, args)

    assert json.loads(result["content"]) == expected


def test_loop_saves_draft_when_tool_is_exposed(config, logger):
    """A draft call passes the gate and writes the file."""
    result = _run_through_loop(
        config, logger, "save_draft", {"email_id": "e01", "body": "Hi"})

    assert json.loads(result["content"]) == {
        "draft_path": "runs/drafts/e01.md"}
    assert (config.root / "runs/drafts/e01.md").is_file()


def test_loop_saves_brief_when_tool_is_exposed(config, logger):
    """A brief call passes the gate and writes the file."""
    result = _run_through_loop(
        config, logger, "save_brief", {"event_id": "c01", "body": "Brief"})

    assert json.loads(result["content"]) == {
        "brief_path": "runs/briefs/c01.md"}
    assert (config.root / "runs/briefs/c01.md").is_file()
