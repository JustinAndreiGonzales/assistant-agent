"""Draft and brief tasks: results, role models and handoff scope."""

import json

import pytest

from src.harness.errors import ConfigError
from src.harness.loop import run_task
from tests.conftest import events, mock
from tests.task_scripts import (
    BRIEF_RESULT,
    DRAFT_RESULT,
    brief_script,
    call,
    draft_script,
    read_event,
    save_brief,
    save_draft,
    submit_object,
    triage_script,
)

DRAFT = {"email_id": "e01"}
BRIEF = {"event_id": "c01"}


def _error_message(client, request_index):
    """Return the tool error the model saw in one request."""
    block = client.requests[request_index]["messages"][-1]["content"][0]
    return json.loads(block["content"])["message"]


def test_draft_task_returns_result_for_saved_draft(config, logger):
    """A saved draft and a matching result complete the task."""
    result, _ = run_task(
        config, draft_script(), logger, "draft", request=DRAFT)

    assert result == DRAFT_RESULT
    assert (config.root / "runs/drafts/e01.md").is_file()


def test_brief_task_returns_result_for_saved_brief(config, logger):
    """A saved brief and a matching result complete the task."""
    result, _ = run_task(
        config, brief_script(), logger, "brief", request=BRIEF)

    assert result == BRIEF_RESULT
    assert (config.root / "runs/briefs/c01.md").is_file()


def test_draft_result_before_saving_is_rejected(config, logger):
    """A result cannot point at a draft that was never saved."""
    client = mock(
        submit_object(DRAFT_RESULT), save_draft(),
        submit_object(DRAFT_RESULT))

    run_task(config, client, logger, "draft", request=DRAFT)

    assert "must be a path that save_draft returned" in _error_message(
        client, 1)


def test_draft_result_for_another_email_is_rejected(config, logger):
    """The result must be about the requested email."""
    client = mock(
        save_draft(),
        submit_object({**DRAFT_RESULT, "email_id": "e02"}),
        submit_object(DRAFT_RESULT))

    run_task(config, client, logger, "draft", request=DRAFT)

    assert "email_id must be e01" in _error_message(client, 2)


def test_brief_source_never_retrieved_is_rejected(config, logger):
    """A brief cannot cite a record the agent did not read."""
    client = mock(
        read_event(), save_brief(),
        submit_object({**BRIEF_RESULT, "sources": ["c01", "e04"]}),
        submit_object(BRIEF_RESULT))

    run_task(config, client, logger, "brief", request=BRIEF)

    assert "sources not retrieved in this run: e04" in _error_message(
        client, 3)


def test_brief_source_from_listing_is_accepted(config, logger):
    """A record seen in a list counts as retrieved."""
    result_with_task = {**BRIEF_RESULT, "sources": ["c01", "t03"]}
    client = mock(
        read_event(), call("list_tasks", {}), save_brief(),
        submit_object(result_with_task))

    result, _ = run_task(config, client, logger, "brief", request=BRIEF)

    assert result == result_with_task


def test_brief_result_without_missing_agenda_is_rejected(config, logger):
    """``missing_agenda`` is required because it is graded."""
    incomplete = {
        "event_id": "c01", "brief_path": "runs/briefs/c01.md",
        "sources": ["c01"],
    }
    client = mock(
        read_event(), save_brief(), submit_object(incomplete),
        submit_object(BRIEF_RESULT))

    run_task(config, client, logger, "brief", request=BRIEF)

    assert "missing_agenda" in _error_message(client, 3)


def test_brief_missing_agenda_value_is_not_corrected(config, logger):
    """A wrong answer is kept, so that the eval can catch it."""
    wrong = {**BRIEF_RESULT, "missing_agenda": False}
    client = mock(read_event(), save_brief(), submit_object(wrong))

    result, _ = run_task(config, client, logger, "brief", request=BRIEF)

    assert result == wrong


@pytest.mark.parametrize("task, request_data, problem", [
    ("draft", {"email_id": "e99"}, "no email with id 'e99'"),
    ("brief", {"event_id": "c99"}, "no event with id 'c99'"),
    ("draft", {"email_id": "e01", "instructions": "x" * 501},
     "invalid draft_request"),
    ("draft", None, "invalid draft_request"),
])
def test_bad_request_stops_before_any_model_call(
        config, logger, task, request_data, problem):
    """A bad handoff costs nothing."""
    client = mock()

    with pytest.raises(ConfigError, match=problem):
        run_task(config, client, logger, task, request=request_data)

    assert client.requests == []


@pytest.mark.parametrize("tool, args", [
    ("get_email", {"id": "e02"}),
    ("save_draft", {"email_id": "e02", "body": "x"}),
])
def test_drafter_is_denied_another_email(config, logger, tool, args):
    """The drafter is limited to the email in its handoff."""
    client = mock(
        call(tool, args), save_draft(), submit_object(DRAFT_RESULT))

    run_task(config, client, logger, "draft", request=DRAFT)

    assert "outside the handoff" in _error_message(client, 1)
    assert not (config.root / "runs/drafts/e02.md").exists()


@pytest.mark.parametrize("tool, args", [
    ("get_event", {"id": "c02"}),
    ("save_brief", {"event_id": "c02", "body": "x"}),
])
def test_meeting_prep_is_denied_another_event(config, logger, tool, args):
    """Meeting prep is limited to the event in its handoff."""
    client = mock(
        call(tool, args), read_event(), save_brief(),
        submit_object(BRIEF_RESULT))

    run_task(config, client, logger, "brief", request=BRIEF)

    assert "outside the handoff" in _error_message(client, 1)
    assert not (config.root / "runs/briefs/c02.md").exists()


@pytest.mark.parametrize("task, request_data, script, model, effort", [
    ("triage", None, triage_script, "claude-haiku-5-5", "medium"),
    ("draft", DRAFT, draft_script, "claude-sonnet-5-5", "high"),
    ("brief", BRIEF, brief_script, "claude-sonnet-5-5", "high"),
])
def test_task_uses_its_role_model_and_effort(
        config, logger, task, request_data, script, model, effort):
    """The run records the role's model settings."""
    run_task(config, script(), logger, task, request=request_data)

    start = events(logger)[0]
    assert (start["model"], start["sampling"]["effort"]) == (model, effort)


def test_draft_cost_uses_the_drafter_price(config, logger):
    """Cost follows the role's model, not the triage model."""
    _, totals = run_task(
        config, draft_script(), logger, "draft", request=DRAFT)

    # Two calls of 100 input and 50 output tokens at $2 and $10.
    assert totals["cost_usd"] == pytest.approx(0.0014)


def test_draft_task_sends_instructions_in_request(config, logger):
    """The drafter receives the optional instructions."""
    client = draft_script()

    run_task(
        config, client, logger, "draft",
        request={"email_id": "e01", "instructions": "Keep it short"})

    request_block = client.requests[0]["messages"][0]["content"][2]
    assert "Keep it short" in request_block["text"]
