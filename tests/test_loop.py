"""The loop, its budgets, error handling and the run log."""

import dataclasses
import json

import pytest

from src.harness.errors import (
    BudgetExceededError,
    ConfigError,
    ModelCallError,
    ModelRefusalError,
    NoResultSubmittedError,
    OutputTruncatedError,
    ResultValidationError,
    StepLimitExceededError,
)
from src.harness.loop import DEFAULT_TOOLS, run_triage
from src.tools import tasks
from tests.conftest import (
    events,
    good_results,
    mock,
    reply,
    submit,
    tool_results,
    tool_use,
)


def listing(call_id="call_1"):
    """Return a response that lists the inbox."""
    return reply(tool_use("list_emails", {}, call_id))


def test_successful_run(config, logger):
    """The loop ends when a result is accepted."""
    client = mock(listing(), submit())
    results, totals = run_triage(config, client, logger)
    assert results == good_results()
    assert totals["steps"] == 2
    assert [t["name"] for t in client.requests[0]["tools"]] == list(
        DEFAULT_TOOLS)
    assert client.requests[0]["messages"][0]["content"][-1] == {
        "type": "text",
        "text": (
            '<request>\n{"email_ids":["e01","e02","e03","e04","e05",'
            '"e06"]}\n</request>'
        ),
    }


def test_parallel_calls_are_one_step(config, logger):
    """All results of one turn return together as one step (D5)."""
    client = mock(
        reply(
            tool_use("get_email", {"id": "e01"}, "a"),
            tool_use("get_email", {"id": "e02"}, "b")),
        submit())
    _, totals = run_triage(config, client, logger)
    assert totals["steps"] == 2
    assert [r["tool_use_id"] for r in tool_results(client)] == ["a", "b"]


def test_thinking_blocks_are_returned_unchanged(config, logger):
    """Assistant content is replayed exactly as received."""
    thinking = {"type": "thinking", "thinking": "", "signature": "sig"}
    first = reply(thinking, tool_use("list_emails", {}))
    client = mock(first, submit())
    run_triage(config, client, logger)
    assert client.requests[1]["messages"][1]["content"] == first.content
    assert client.requests[0]["system"] == client.requests[1]["system"]
    assert client.requests[0]["tools"] == client.requests[1]["tools"]


@pytest.mark.parametrize("limit, error", [
    ({"max_steps_per_agent": 2}, StepLimitExceededError),
    ({"max_tokens_per_run": 300}, BudgetExceededError),
    ({"max_cost_usd_per_run": 0.00006}, BudgetExceededError),
])
def test_caps_stop_the_loop(config, logger, limit, error):
    """Each cap stops the loop before the next call."""
    config = dataclasses.replace(config, **limit)
    client = mock(listing(), listing(), listing())
    with pytest.raises(error):
        run_triage(config, client, logger)
    assert len(client.requests) == 2
    assert events(logger)[-1]["event"] == "run_end"
    assert events(logger)[-1]["status"] == error.error_code
    assert events(logger)[-2]["error_code"] == error.error_code


@pytest.mark.parametrize("call, code", [
    (tool_use("fly_to_moon", {}), "ToolNotFound"),
    (tool_use("get_email", {}), "ToolArgumentError"),
    (tool_use("get_email", {"id": 5}), "ToolArgumentError"),
    (tool_use("get_email", {"id": "e99"}), "ToolExecutionError"),
    (tool_use("send_email", {}), "PermissionDenied"),
    (tool_use("save_draft", {"email_id": "e01", "body": "x"}),
     "PermissionDenied"),
])
def test_tool_errors_reach_the_model(config, logger, call, code):
    """Tool errors are returned as error results and the run goes on."""
    client = mock(reply(call), submit())
    run_triage(config, client, logger)
    result = tool_results(client)[0]
    assert result["is_error"]
    assert json.loads(result["content"])["error"] == code
    logged = [e for e in events(logger) if e["event"] == "tool_call"][0]
    assert logged["error_code"] == code


def test_raising_handler_becomes_execution_error(
        config, logger, monkeypatch):
    """An unexpected exception does not crash the run."""
    original = tasks.task_tools

    def broken(store):
        def explode(args):
            raise RuntimeError("boom")

        return [dataclasses.replace(original(store)[0], handler=explode)]

    monkeypatch.setattr("src.tools.catalog.task_tools", broken)
    client = mock(reply(tool_use("list_tasks", {})), submit())
    run_triage(
        config, client, logger, DEFAULT_TOOLS + ("list_tasks",))
    content = json.loads(tool_results(client)[0]["content"])
    assert content["error"] == "ToolExecutionError"
    assert "boom" in content["message"]


def test_long_tool_output_is_truncated_and_flagged(config, logger):
    """The model sees the note and the log records the flag."""
    config = dataclasses.replace(config, tool_output_max_chars=150)
    client = mock(listing(), submit())
    run_triage(config, client, logger)
    assert "[truncated: showed" in tool_results(client)[0]["content"]
    logged = [e for e in events(logger) if e["event"] == "tool_call"][0]
    assert logged["truncated"] is True


@pytest.mark.parametrize("bad_args", [
    {"results": good_results()[:-1]},
    {"results": "not a list"},
    {},
])
def test_second_bad_submission_raises(config, logger, bad_args):
    """One retry is allowed; the next failure ends the run."""
    bad = reply(tool_use("submit_result", bad_args))
    client = mock(bad, bad, submit())
    with pytest.raises(ResultValidationError):
        run_triage(config, client, logger)
    assert len(client.requests) == 2
    assert tool_results(client)[0]["is_error"]
    failures = [
        e["submit_failures"] for e in events(logger)
        if e["event"] == "tool_call"]
    assert failures == [1, 2]


def test_one_bad_submission_can_be_fixed(config, logger):
    """The retry succeeds."""
    client = mock(submit(good_results()[:-1]), submit())
    results, _ = run_triage(config, client, logger)
    assert len(results) == 6


@pytest.mark.parametrize("stop_reason, error", [
    ("max_tokens", OutputTruncatedError),
    ("end_turn", NoResultSubmittedError),
    ("refusal", ModelRefusalError),
    ("pause_turn", ModelCallError),
])
def test_stop_reasons_end_the_run(config, logger, stop_reason, error):
    """No tool runs from a cut-off, refused or finished response."""
    response = reply(
        tool_use("submit_result", {"results": good_results()}),
        stop_reason=stop_reason)
    with pytest.raises(error):
        run_triage(config, mock(response), logger)
    assert not [e for e in events(logger) if e["event"] == "tool_call"]


def test_model_failure_is_logged(config, logger):
    """A failed request is recorded as ModelCallError (D8)."""
    with pytest.raises(ModelCallError):
        run_triage(config, mock(ModelCallError("api down")), logger)
    assert events(logger)[-2]["error_code"] == "ModelCallError"


def test_unknown_exposed_tool_is_rejected(config, logger):
    """The CLI cannot expose a tool that does not exist."""
    with pytest.raises(ConfigError):
        run_triage(
            config, mock(), logger, ("submit_result", "send_email"))


def test_full_run_logs_every_event_type(config, logger):
    """The log is valid JSONL with all event types and fields."""
    client = mock(
        reply(tool_use("send_email", {"to": "x@external.example"})),
        submit(good_results()[:-1]),
        submit())
    with pytest.raises(BudgetExceededError):
        run_triage(
            dataclasses.replace(config, max_tokens_per_run=1),
            mock(listing()), logger)
    run_triage(config, client, logger)
    logged = events(logger)
    assert {e["event"] for e in logged} == {
        "run_start", "skill_loaded", "handoff", "model_call", "tool_call",
        "denial", "error", "run_end"}
    assert all(e["ts"] and e["run_id"] == logger.run_id for e in logged)
    start = [e for e in logged if e["event"] == "run_start"][-1]
    for key in (
            "task_id", "git_commit", "git_dirty", "python_version",
            "sdk_version", "model", "sampling", "today", "settings_hash",
            "system_prompt", "system_prompt_hash", "profile_slice",
            "skill_path", "skill_hash", "exposed_tools",
            "tool_definitions"):
        assert key in start
    calls = [e for e in logged if e["event"] == "model_call"]
    assert calls[-1]["request_messages"][0]["role"] == "user"
    assert calls[-1]["response_content"]
    for key in ("step", "stop_reason", "usage", "cost_usd", "latency_s"):
        assert key in calls[-1]


def test_api_key_is_redacted(root):
    """A secret never reaches the log file."""
    from src.harness.logger import RunLogger

    secret = "test-secret-value"
    log = RunLogger(root / "runs/logs", "run-x", secret_values=[secret])
    log.log("error", message=f"bad key {secret}")
    text = log.path.read_text(encoding="utf-8")
    assert secret not in text
    assert "[REDACTED]" in text
