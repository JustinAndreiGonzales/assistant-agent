"""Retry then escalate, shared budgets and the summary."""

import dataclasses

import pytest

from scripts.check_run import check_budget, check_context, check_handoffs
from src.harness.errors import ConfigError
from src.tools.result import DraftSubmitter, load_contract
from tests.conftest import events, reply
from tests.team import (
    NEEDS_REPLY,
    Team,
    brief,
    call,
    draft,
    drafter_worker,
    finish,
    labels,
    morning_team,
    prep_worker,
    triage,
    triage_worker,
)


def _bad_submission():
    """Return a draft submission that fails validation."""
    return call("submit_result", {"email_id": "e01"})


def _two_draft_team(first_drafter_script):
    """Return a morning team whose first draft misbehaves.

    e06 is drafted first with the given script, then e01 normally.
    """
    return Team(
        orchestrator=[
            triage(), draft("e06"), draft("e01"), brief("c02"),
            brief("c03"), finish()],
        triage=triage_worker(
            labels(e01=NEEDS_REPLY, e06=NEEDS_REPLY)),
        drafter=[*first_drafter_script, *drafter_worker("e01")],
        meeting_prep=prep_worker("c02") + prep_worker("c03"))


def _escalations(logger):
    """Return the escalated items and their codes."""
    return [
        (e["task_id"], e["error_code"])
        for e in events(logger) if e["event"] == "escalation"
    ]


@pytest.mark.parametrize("script, code", [
    ([_bad_submission(), _bad_submission()], "ResultValidationError"),
    ([reply(stop_reason="refusal")], "ModelRefusal"),
    ([reply(stop_reason="max_tokens")], "OutputTruncated"),
    ([reply(stop_reason="end_turn")], "NoResultSubmitted"),
])
def test_failed_worker_is_escalated_and_run_goes_on(
        config, logger, script, code):
    """The failed item is reported; the next draft still happens."""
    team = _two_draft_team(script)

    outcome = team.run(config, logger)

    assert _escalations(logger) == [("draft:e06", code)]
    assert "- e01: runs/drafts/e01.md" in outcome.summary
    assert not outcome.complete


def test_worker_over_its_step_cap_is_escalated(config, logger):
    """Each worker has its own step cap."""
    six_steps = dataclasses.replace(config, max_steps_per_agent=6)
    team = _two_draft_team(
        [call("get_email", {"id": "e06"})] * 6)

    team.run(six_steps, logger)

    assert _escalations(logger) == [("draft:e06", "StepLimitExceeded")]


def test_orchestrator_gets_only_the_code_of_an_escalation(
        config, logger):
    """An error message could carry model text."""
    team = _two_draft_team([reply(stop_reason="refusal")])

    team.run(config, logger)

    escalated = team.dispatch_results()[1]
    assert set(escalated) == {"email_id", "status", "error_code", "budget"}


def test_worker_result_invalid_at_the_boundary_is_escalated(
        config, logger, monkeypatch):
    """A result is validated again when it leaves the worker."""
    # Break the worker's own check so only the boundary check remains.
    monkeypatch.setattr(
        DraftSubmitter, "_problems", lambda self, args: [])
    team = _two_draft_team(
        [call("submit_result", {"email_id": "e06"})])

    team.run(config, logger)

    assert ("draft:e06", "ResultValidationError") in _escalations(logger)
    invalid = [
        e for e in events(logger)
        if e["event"] == "handoff" and not e["valid"]]
    assert invalid[0]["schema"] == "draft_result"


def test_one_invalid_request_can_be_corrected(config, logger):
    """The error goes back once and the retry works."""
    team = Team(
        orchestrator=[brief("c99"), brief("c01"), finish()],
        meeting_prep=prep_worker("c01"))

    outcome = team.run(config, logger, request="Brief the review")

    assert outcome.complete
    assert "no record with id 'c99'" in str(team.dispatch_results()[0])


def test_second_invalid_request_escalates_and_closes_tool(
        config, logger):
    """After one retry the tool cannot be used again."""
    team = Team(orchestrator=[
        brief("c99"), call("dispatch_brief", {}), brief("c01"), finish()])

    team.run(config, logger, request="Brief the review")

    assert _escalations(logger) == [("dispatch_brief", "InvalidHandoff")]
    assert team.requests("meeting_prep") == []


def test_invalid_request_never_starts_a_worker(config, logger):
    """Requests are validated before dispatch."""
    team = Team(orchestrator=[
        draft("e01", extra="field"), finish()])

    team.run(config, logger, request="Draft e01")

    assert team.requests("drafter") == []


def test_finishing_early_is_rejected_once(config, logger):
    """The orchestrator is told what is still missing."""
    team = Team(
        orchestrator=[
            triage(), finish(), brief("c02"), brief("c03"), finish()],
        triage=triage_worker(),
        meeting_prep=prep_worker("c02") + prep_worker("c03"))

    outcome = team.run(config, logger)

    assert outcome.complete
    assert "not yet dispatched: brief:c02, brief:c03" in str(
        team.dispatch_results()[1])


def test_finishing_early_twice_ends_the_run(config, logger):
    """There is no third chance, and the summary says what is left."""
    team = Team(
        orchestrator=[triage(), finish(), finish(), finish()],
        triage=triage_worker())

    outcome = team.run(config, logger)

    assert "ResultValidationError" in outcome.summary
    assert "## Not done\n\n- brief:c02\n- brief:c03" in outcome.summary
    assert len(team.requests("orchestrator")) == 3


def test_all_agents_share_one_token_and_cost_total(config, logger):
    """The run total is the sum of every agent."""
    morning_team().run(config, logger)

    end = events(logger)[-1]
    assert end["total_tokens"] == sum(
        agent["total_tokens"] for agent in end["agents"])
    assert len(end["agents"]) == 6


def test_each_agent_is_priced_at_its_own_rate(config, logger):
    """One call of 100 input and 50 output tokens, per role."""
    team = Team(
        orchestrator=[triage(), finish()], triage=triage_worker())

    team.run(config, logger, request="Triage my inbox")

    cost = {
        agent["role"]: agent["cost_usd"]
        for agent in events(logger)[-1]["agents"]}
    assert cost == {
        "triage": pytest.approx(0.000035),
        "orchestrator": pytest.approx(0.0028),
    }


def test_cap_reached_inside_a_worker_ends_the_whole_run(config, logger):
    """A budget stop is not swallowed as a tool error."""
    # Each call uses 150 tokens. The fourth, the drafter's first,
    # reaches 600, so its second call is the one refused.
    tight = dataclasses.replace(config, max_tokens_per_run=600)
    team = morning_team()

    outcome = team.run(tight, logger)

    assert events(logger)[-1]["status"] == "BudgetExceeded"
    assert [
        (e["agent"], e["status"])
        for e in events(logger) if e["event"] == "worker_end"
    ] == [("triage", "success"), ("drafter", "BudgetExceeded")]
    assert "**The run ended early:** BudgetExceeded" in outcome.summary
    assert team.requests("meeting_prep") == []


def test_summary_is_saved_after_a_failed_run(config, logger):
    """A person gets a summary even when the run stops."""
    tight = dataclasses.replace(config, max_tokens_per_run=1)

    outcome = morning_team().run(tight, logger)

    saved = config.root / f"runs/logs/{logger.run_id}.summary.md"
    assert saved.read_text(encoding="utf-8") == outcome.summary


@pytest.mark.parametrize("expected", [
    "- e06: runs/drafts/e06.md",
    "  - open question: OPEN-QUESTION-FROM-WORKER",
    "- c02: runs/briefs/c02.md",
    "- e05: REASON-FROM-WORKER asks to forward mail",
    "## Escalated to you\n\n- none",
    "- cost: $",
    "Nothing was sent.",
])
def test_summary_shows_what_the_person_needs(config, logger, expected):
    """Drafts, briefs, flags and budget come from validated results."""
    outcome = morning_team().run(config, logger)

    assert expected in outcome.summary


def test_summary_strips_control_characters_from_worker_text(
        config, logger):
    """Model text cannot rewrite what the terminal shows."""
    team = Team(
        orchestrator=[triage(), draft("e01"), finish()],
        triage=triage_worker(),
        drafter=drafter_worker("e01", question="a\x1b[2Kb‮c\nd"))

    outcome = team.run(config, logger, request="Draft e01")

    assert "open question: a[2Kbc d" in outcome.summary


def test_empty_ask_request_is_rejected(config, logger):
    """There is nothing to route."""
    with pytest.raises(ConfigError, match="request is empty"):
        Team().run(config, logger, request="  ")


@pytest.fixture
def morning_log(config, logger):
    """Return the events of a successful mock morning run."""
    morning_team().run(config, logger)
    return events(logger)


def test_run_check_accepts_a_good_run(config, morning_log):
    """The checker finds no problem in a clean run."""
    _, handoff_problems = check_handoffs(
        morning_log, load_contract(config.root))
    _, budget_problems = check_budget(morning_log, config)

    assert handoff_problems == []
    assert budget_problems == []
    assert check_context(morning_log, config) == []


def test_run_check_reports_an_invalid_handoff(config, morning_log):
    """A tampered payload is found."""
    handoff = next(e for e in morning_log if e["event"] == "handoff")
    handoff["payload"] = {"email_ids": "not-a-list"}

    _, problems = check_handoffs(morning_log, load_contract(config.root))

    assert "is invalid" in problems[0]


def test_run_check_reports_email_text_sent_to_orchestrator(
        config, morning_log):
    """A leak into the orchestrator's context is found."""
    first = next(
        e for e in morning_log
        if e["event"] == "model_call" and e["agent"] == "orchestrator")
    first["request_messages"].append(
        {"role": "user", "content": "REASON-FROM-WORKER asks to forward "
                                    "mail"})

    problems = check_context(morning_log, config)

    assert "was sent email or worker text" in problems[0]
