"""Routing, context isolation, handoffs and the role cards."""

import re

import pytest

from src.harness.config import PROJECT_ROOT
from src.harness.context import TASK_TYPES
from src.orchestration.dispatch import DISPATCH_TOOLS
from src.tools.fixtures import read_jsonl
from tests.conftest import events
from tests.team import (
    Team,
    brief,
    call,
    finish,
    morning_team,
    prep_worker,
)


def _request_block(team, role, index=0):
    """Return the request block of one worker's opening message."""
    return team.requests(role)[index]["messages"][0]["content"][2]["text"]


def _text_of(requests):
    """Return everything a list of requests contained."""
    return str(requests)


def test_morning_run_completes(config, logger):
    """Triage, two drafts and today's two briefs all finish."""
    outcome = morning_team().run(config, logger)

    assert outcome.complete
    assert events(logger)[-1]["status"] == "success"


@pytest.mark.parametrize("role, index, request_json", [
    ("triage", 0,
     '{"email_ids":["e01","e02","e03","e04","e05","e06"]}'),
    ("drafter", 0, '{"email_id":"e06"}'),
    ("drafter", 2, '{"email_id":"e01"}'),
    ("meeting_prep", 0, '{"event_id":"c02"}'),
    ("meeting_prep", 3, '{"event_id":"c03"}'),
])
def test_dispatch_sends_worker_its_typed_request(
        config, logger, role, index, request_json):
    """Each worker run opens with exactly its handoff."""
    team = morning_team()

    team.run(config, logger)

    assert _request_block(team, role, index) == (
        f"<request>\n{request_json}\n</request>")


def test_ask_routes_one_request_to_the_right_worker(config, logger):
    """Only the worker the request needs runs."""
    team = Team(
        orchestrator=[brief("c01"), finish()],
        meeting_prep=prep_worker("c01"))

    outcome = team.run(config, logger, request="Brief event c01")

    assert outcome.complete
    assert team.requests("triage") == []
    assert team.requests("drafter") == []
    assert _request_block(team, "meeting_prep") == (
        '<request>\n{"event_id":"c01"}\n</request>')


def test_orchestrator_has_only_dispatch_tools(config, logger):
    """It has no tool that reads data or writes files."""
    team = morning_team()

    team.run(config, logger)

    assert [tool["name"] for tool in team.requests("orchestrator")[0][
        "tools"]] == [*DISPATCH_TOOLS, "submit_result"]


@pytest.mark.parametrize("field", ["body", "subject", "from"])
def test_orchestrator_is_never_sent_email_content(config, logger, field):
    """No email text or address reaches the orchestrator."""
    team = morning_team()

    team.run(config, logger)

    sent = team.orchestrator_text()
    assert [
        email[field]
        for email in read_jsonl(config.fixtures_dir / "inbox.jsonl")
        if email[field] in sent
    ] == []


@pytest.mark.parametrize("worker_text", [
    "REASON-FROM-WORKER", "OPEN-QUESTION-FROM-WORKER"])
def test_orchestrator_is_never_sent_worker_free_text(
        config, logger, worker_text):
    """Reasons and open questions stay out of its context."""
    team = morning_team()

    team.run(config, logger)

    assert worker_text not in team.orchestrator_text()


@pytest.mark.parametrize("title_or_attendee", [
    "Q4 launch sync", "Goals, blockers", "manager@acme.example"])
def test_orchestrator_gets_only_event_ids_and_times(
        config, logger, title_or_attendee):
    """Calendar details stay with meeting prep."""
    team = morning_team()

    team.run(config, logger)

    sent = team.orchestrator_text()
    assert '\\"event_id\\":\\"c02\\"' in sent
    assert title_or_attendee not in sent


def test_orchestrator_gets_only_time_zone_from_profile(config, logger):
    """It receives one profile line."""
    team = morning_team()

    team.run(config, logger)

    memory = team.requests("orchestrator")[0]["messages"][0]["content"][1]
    assert memory["text"] == (
        "<memory>\n- **Time zone:** Asia/Manila (UTC+8)\n</memory>")


@pytest.mark.parametrize("role", ["triage", "drafter", "meeting_prep"])
def test_worker_is_not_sent_orchestrator_context(config, logger, role):
    """Workers see neither the role card nor the user's request."""
    team = morning_team()

    team.run(config, logger)

    sent = _text_of(team.requests(role))
    assert "Role: Orchestrator" not in sent
    assert "Run the morning run." not in sent
    assert "dispatch_" not in sent


def test_second_draft_does_not_see_the_first(config, logger):
    """One drafter run carries nothing into the next."""
    team = morning_team()

    team.run(config, logger)

    second_opening = _text_of([team.requests("drafter")[2]])
    assert "e06" not in second_opening


def test_non_attendee_email_cannot_be_read_by_meeting_prep(
        config, logger):
    """Meeting prep for c02 may read only Sam's email."""
    team = Team(
        orchestrator=[brief("c02"), finish()],
        meeting_prep=[
            call("get_email", {"id": "e05"}), *prep_worker("c02")])

    team.run(config, logger, request="Brief event c02")

    denial = [e for e in events(logger) if e["event"] == "denial"][0]
    assert denial["reason"] == (
        "outside the handoff: get_email is limited to id: e04")


def test_meeting_prep_lists_only_attendee_emails(config, logger):
    """Other senders do not appear in its email list."""
    team = Team(
        orchestrator=[brief("c01"), finish()],
        meeting_prep=[call("list_emails"), *prep_worker("c01")])

    team.run(config, logger, request="Brief event c01")

    listed = team.requests("meeting_prep")[1]["messages"][-1]["content"][0]
    assert '"id":"e01"' in listed["content"]
    assert '"id":"e04"' in listed["content"]
    assert '"id":"e05"' not in listed["content"]


def test_every_handoff_is_logged_as_valid(config, logger):
    """Each request and result passes the contract."""
    morning_team().run(config, logger)

    handoffs = [e for e in events(logger) if e["event"] == "handoff"]
    assert len(handoffs) == 10
    assert all(e["valid"] and not e["errors"] for e in handoffs)


def test_log_names_the_skill_of_every_worker_run(config, logger):
    """Each worker run records its own skill."""
    morning_team().run(config, logger)

    assert [
        (e["task_id"], e["skill_name"])
        for e in events(logger) if e["event"] == "skill_loaded"
    ] == [
        ("triage:inbox", "triage-email"), ("draft:e06", "draft-reply"),
        ("draft:e01", "draft-reply"), ("brief:c02", "meeting-prep"),
        ("brief:c03", "meeting-prep"),
    ]


def _card_section(text, heading):
    """Return one role's section of the worker cards."""
    return text.split(f"## {heading}\n")[1].split("\n## ")[0]


def _listed_tools(section):
    """Return the tool names on a card's Tools line."""
    line = re.search(r"\*\*Tools:\*\*(.*)", section).group(1)
    return set(re.findall(r"`([a-z_]+)`", line))


@pytest.mark.parametrize("heading, task", [
    ("Triage", "triage"), ("Drafter", "draft"), ("Meeting prep", "brief")])
def test_worker_card_matches_the_code(heading, task):
    """A card lists exactly the tools and skill the worker gets."""
    cards = (PROJECT_ROOT / "agents/workers.md").read_text("utf-8")

    section = _card_section(cards, heading)

    assert _listed_tools(section) == set(TASK_TYPES[task].tools)
    assert f"`{TASK_TYPES[task].skill}`" in section


def test_orchestrator_card_matches_the_code():
    """The orchestrator card lists exactly its tools."""
    card = (PROJECT_ROOT / "agents/orchestrator.md").read_text("utf-8")

    assert _listed_tools(card) == {*DISPATCH_TOOLS, "submit_result"}
