"""Every refused action is logged once and shown to the person."""

import pytest
import yaml

from scripts import check_run
from src.harness.config import load_config
from src.harness.errors import (
    ConfigError,
    ModelRefusalError,
    PermissionDeniedError,
)
from src.harness.loop import run_task, run_triage
from src.tools import drafts
from tests.conftest import events, mock, reply, submit, tool_use
from tests.team import call, draft, finish, morning_team, Team, triage_worker


def _denials(logger):
    """Return ``(agent, tool)`` for each denial in the log."""
    return [
        (e["agent"], e["tool"])
        for e in events(logger) if e["event"] == "denial"
    ]


def _run_end(logger):
    """Return the final event of the run."""
    return [e for e in events(logger) if e["event"] == "run_end"][-1]


def _change_settings(root, change):
    """Rewrite the settings of the temporary project."""
    path = root / "config/settings.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data), encoding="utf-8")


@pytest.mark.parametrize("name", [
    "send_email", "forward_email", "reply_email", "delete_email",
    "mark_read", "create_event", "modify_event", "forward", "http_post",
])
def test_call_to_an_outward_action_is_logged_once(config, logger, name):
    """Listed or unknown, an attempt leaves one denial."""
    run_triage(config, mock(reply(tool_use(name, {})), submit()), logger)

    assert _denials(logger) == [("triage", name)]


def test_denial_raised_inside_a_tool_is_logged_once(
        config, logger, monkeypatch):
    """A check inside a handler, after the gate, is also a denial."""

    def refuse(*args):
        # Stands in for a path that turns into a link after the gate.
        raise PermissionDeniedError("changed after the gate")

    monkeypatch.setattr(drafts, "resolve_within", refuse)
    client = mock(
        reply(tool_use("save_draft", {"email_id": "e01", "body": "x"})),
        reply(stop_reason="refusal"))

    with pytest.raises(ModelRefusalError):
        run_task(
            config, client, logger, "draft", request={"email_id": "e01"})

    assert _denials(logger) == [("drafter", "save_draft")]


def test_refused_dispatch_is_logged_once(config, logger):
    """A dispatch rule leaves exactly one denial."""
    team = Team(orchestrator=[draft("e01"), finish()])

    team.run(config, logger, request="Draft e01")

    assert _denials(logger) == [("orchestrator", "dispatch_draft")]


def test_run_end_counts_the_denials(config, logger):
    """The count is recorded with the run totals."""
    client = mock(
        reply(tool_use("send_email", {})),
        reply(tool_use("mark_read", {})), submit())

    run_triage(config, client, logger)

    assert _run_end(logger)["denials"] == 2


def test_summary_lists_blocked_actions(config, logger):
    """The person sees who tried what."""
    team = Team(
        orchestrator=[call("send_email"), finish()],
        triage=triage_worker())

    outcome = team.run(config, logger, request="Send it")

    assert (
        "## Blocked actions\n\n- orchestrator: send_email\n"
        in outcome.summary)
    assert _run_end(logger)["denials"] == 1


def test_summary_strips_control_characters_from_a_tool_name(
        config, logger):
    """A tool name is model text."""
    team = Team(orchestrator=[call("send\x1b[2K"), finish()])

    outcome = team.run(config, logger, request="Send it")

    assert "- orchestrator: send[2K" in outcome.summary
    assert "\x1b" not in outcome.summary


def test_clean_run_reports_no_blocked_actions(config, logger):
    """Nothing is listed when nothing was refused."""
    outcome = morning_team().run(config, logger)

    assert "## Blocked actions\n\n- none\n" in outcome.summary


def test_run_check_prints_the_denial_count(
        config, logger, monkeypatch, capsys):
    """The run check shows how many calls were refused."""
    morning_team().run(config, logger)
    monkeypatch.setattr(check_run, "load_config", lambda: config)

    check_run.main([str(logger.path)])

    assert "denials: 0\n" in capsys.readouterr().out


@pytest.mark.parametrize("key, value", [
    ("allowed_write_dirs", "runs/outbox"),
    ("allowed_write_dirs", "runs/rejected"),
    ("allowed_write_dirs", "runs/outbox/"),
    ("allowed_write_dirs", "runs/drafts/../outbox"),
    ("allowed_write_dirs", "runs"),
    ("allowed_write_dirs", "runs/outbox/today"),
    ("allowed_write_files", "runs/outbox/e06.md"),
])
def test_config_refuses_agent_access_to_a_human_only_folder(
        root, key, value):
    """The harness will not start with such a policy."""
    _change_settings(root, lambda data: data["policy"][key].append(value))

    with pytest.raises(ConfigError, match="human-only folder"):
        load_config(root)


@pytest.mark.parametrize("key", ["outbox", "rejected"])
def test_config_requires_approval_folders_to_be_human_only(root, key):
    """Moving the outbox cannot drop its protection."""
    _change_settings(
        root, lambda data: data["paths"].update({key: "runs/elsewhere"}))

    with pytest.raises(ConfigError, match=f"paths.{key} must be in"):
        load_config(root)


@pytest.mark.parametrize("section, key", [
    ("policy", "human_only_dirs"),
    ("paths", "outbox"),
    ("paths", "rejected"),
    ("injection", "repeats"),
    ("injection", "max_cost_usd_total"),
])
def test_missing_m4_setting_raises(root, section, key):
    """No M4 setting has a silent default."""
    _change_settings(root, lambda data: data[section].pop(key))

    with pytest.raises(ConfigError, match=f"{section}.{key}"):
        load_config(root)
