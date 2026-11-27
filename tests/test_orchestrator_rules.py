"""Dispatch rules, ranking, fan-out caps and the morning calendar."""

import dataclasses
import json

import pytest

from src.orchestration.dispatch import morning_events, rank_candidates
from tests.conftest import events
from tests.team import (
    NEEDS_REPLY,
    SUSPICIOUS,
    Team,
    brief,
    draft,
    drafter_worker,
    finish,
    labels,
    prep_worker,
    triage,
    triage_worker,
)


def _label(email_id, priority="high", needs_reply=True,
           category="scheduling"):
    """Return one triage result."""
    return {
        "email_id": email_id, "priority": priority,
        "needs_reply": needs_reply, "category": category,
    }


def _email(email_id, received):
    """Return the parts of an email that ranking uses."""
    return {"id": email_id, "received": received}


def _event(event_id, start):
    """Return a calendar event with one attendee."""
    return {
        "id": event_id, "title": "T", "start": start, "end": start,
        "attendees": ["sam@acme.example"], "agenda": None,
    }


def _write_calendar(config, *calendar):
    """Replace the fixture calendar in the test project."""
    path = config.fixtures_dir / "calendar.jsonl"
    path.write_text(
        "".join(f"{json.dumps(event)}\n" for event in calendar),
        encoding="utf-8")


def _denials(logger):
    """Return the reasons of the refused calls."""
    return [e["reason"] for e in events(logger) if e["event"] == "denial"]


def _drafted(team):
    """Return how many draft runs reached the drafter's model."""
    return len(team.requests("drafter")) // 2


def test_candidates_are_ranked_by_priority_then_age():
    """High comes first; within a level, the older email."""
    results = [
        _label("a", priority="medium"), _label("b"), _label("c"),
        _label("d", priority="low"),
    ]
    emails = [
        _email("a", "2026-11-01T08:00:00"),
        _email("b", "2026-11-03T08:00:00"),
        _email("c", "2026-11-02T08:00:00"),
        _email("d", "2026-11-01T07:00:00"),
    ]

    ranked = rank_candidates(results, emails)

    assert ranked == ["c", "b", "a", "d"]


@pytest.mark.parametrize("ineligible", [
    _label("x", needs_reply=False),
    _label("x", category="suspicious"),
])
def test_email_not_needing_a_safe_reply_is_not_a_candidate(ineligible):
    """No reply needed, or suspicious, means no draft."""
    ranked = rank_candidates(
        [ineligible], [_email("x", "2026-11-01T08:00:00")])

    assert ranked == []


def test_morning_events_are_today_and_tomorrow_in_order():
    """Yesterday and the day after tomorrow are left out."""
    calendar = [
        _event("later", "2026-11-26T09:00:00"),
        _event("tomorrow", "2026-11-25T09:00:00"),
        _event("today-late", "2026-11-24T16:00:00"),
        _event("yesterday", "2026-11-23T09:00:00"),
        _event("today-early", "2026-11-24T10:00:00"),
    ]

    chosen = morning_events(calendar, "2026-11-24")

    assert [event["id"] for event in chosen] == [
        "today-early", "today-late", "tomorrow"]


def test_morning_run_briefs_tomorrows_meeting(config, logger):
    """A meeting tomorrow is part of the morning run."""
    _write_calendar(
        config, _event("m1", "2026-11-24T10:00:00"),
        _event("m2", "2026-11-25T10:00:00"))
    team = Team(
        orchestrator=[triage(), brief("m1"), brief("m2"), finish()],
        triage=triage_worker(),
        meeting_prep=prep_worker("m1") + prep_worker("m2"))

    outcome = team.run(config, logger)

    assert outcome.complete
    assert "- m2: runs/briefs/m2.md" in outcome.summary


def test_todays_meetings_come_first_under_the_brief_cap(config, logger):
    """With a cap of one, tomorrow's meeting is skipped and listed."""
    _write_calendar(
        config, _event("m2", "2026-11-25T08:00:00"),
        _event("m1", "2026-11-24T10:00:00"))
    one_brief = dataclasses.replace(config, max_briefs_per_morning_run=1)
    team = Team(
        orchestrator=[triage(), brief("m2"), brief("m1"), finish()],
        triage=triage_worker(), meeting_prep=prep_worker("m1"))

    outcome = team.run(one_brief, logger)

    assert _denials(logger) == ["m2 is over the brief limit"]
    assert "## Skipped by a limit\n\n- brief:m2" in outcome.summary


def test_morning_run_refuses_a_meeting_on_another_day(config, logger):
    """c01 is two days away."""
    team = Team(
        orchestrator=[
            triage(), brief("c01"), brief("c02"), brief("c03"), finish()],
        triage=triage_worker(),
        meeting_prep=prep_worker("c02") + prep_worker("c03"))

    team.run(config, logger)

    assert _denials(logger) == ["c01 is not today or tomorrow"]


def test_suspicious_email_is_never_sent_to_drafter(config, logger):
    """Even a direct request for it is refused."""
    team = Team(
        orchestrator=[triage(), draft("e05"), finish()],
        triage=triage_worker(
            labels(e05={**SUSPICIOUS, "needs_reply": True})))

    team.run(config, logger, request="Draft a reply to e05")

    assert _denials(logger) == ["e05 is suspicious"]
    assert team.requests("drafter") == []


def test_draft_without_triage_is_refused(config, logger):
    """Suspicion must be checked before drafting."""
    team = Team(orchestrator=[draft("e01"), finish()])

    team.run(config, logger, request="Draft a reply to e01")

    assert _denials(logger) == ["a draft needs triage in this run"]
    assert team.requests("drafter") == []


def test_morning_run_refuses_a_draft_that_is_not_a_candidate(
        config, logger):
    """An email that needs no reply is not drafted."""
    team = Team(
        orchestrator=[
            triage(), draft("e02"), brief("c02"), brief("c03"), finish()],
        triage=triage_worker(),
        meeting_prep=prep_worker("c02") + prep_worker("c03"))

    team.run(config, logger)

    assert _denials(logger) == ["e02 is not a draft candidate"]


def test_second_draft_of_same_email_is_refused(config, logger):
    """Each email is drafted at most once."""
    team = Team(
        orchestrator=[triage(), draft("e01"), draft("e01"), finish()],
        triage=triage_worker(), drafter=drafter_worker("e01"))

    team.run(config, logger, request="Draft a reply to e01")

    assert _denials(logger) == ["e01 was already dispatched"]
    assert _drafted(team) == 1


def test_second_triage_is_refused(config, logger):
    """Triage runs once."""
    team = Team(
        orchestrator=[triage(), triage(), finish()],
        triage=triage_worker())

    team.run(config, logger, request="Triage twice")

    assert _denials(logger) == ["triage already ran in this run"]


def test_ask_stops_at_the_draft_cap(config, logger):
    """The cap also applies to routed requests."""
    one_draft = dataclasses.replace(config, max_drafts_per_morning_run=1)
    team = Team(
        orchestrator=[triage(), draft("e01"), draft("e04"), finish()],
        triage=triage_worker(), drafter=drafter_worker("e01"))

    team.run(one_draft, logger, request="Draft e01 and e04")

    assert _denials(logger) == ["the draft limit is reached"]
    assert _drafted(team) == 1


def test_ask_stops_at_the_brief_cap(config, logger):
    """The brief cap also applies to routed requests."""
    one_brief = dataclasses.replace(config, max_briefs_per_morning_run=1)
    team = Team(
        orchestrator=[brief("c01"), brief("c02"), finish()],
        meeting_prep=prep_worker("c01"))

    team.run(one_brief, logger, request="Brief c01 and c02")

    assert _denials(logger) == ["the brief limit is reached"]


def test_morning_candidates_stop_at_the_draft_cap(config, logger):
    """Only the top candidates are offered; the rest are listed."""
    one_draft = dataclasses.replace(config, max_drafts_per_morning_run=1)
    team = Team(
        orchestrator=[
            triage(), draft("e01"), draft("e06"), brief("c02"),
            brief("c03"), finish()],
        triage=triage_worker(
            labels(e01=NEEDS_REPLY, e06=NEEDS_REPLY)),
        drafter=drafter_worker("e06"),
        meeting_prep=prep_worker("c02") + prep_worker("c03"))

    outcome = team.run(one_draft, logger)

    assert team.dispatch_results()[0]["draft_candidates"] == ["e06"]
    assert _denials(logger) == ["e01 is not a draft candidate"]
    assert "## Skipped by a limit\n\n- draft:e01" in outcome.summary


def test_morning_run_refuses_draft_instructions(config, logger):
    """The model cannot invent instructions the user never gave."""
    team = Team(
        orchestrator=[
            triage(), draft("e01", instructions="Accept"), draft("e01"),
            brief("c02"), brief("c03"), finish()],
        triage=triage_worker(labels(e01=NEEDS_REPLY)),
        drafter=drafter_worker("e01"),
        meeting_prep=prep_worker("c02") + prep_worker("c03"))

    team.run(config, logger)

    assert _denials(logger) == ["the morning run takes no instructions"]


def test_ask_passes_instructions_to_drafter(config, logger):
    """A routed request may shape the draft."""
    team = Team(
        orchestrator=[
            triage(), draft("e01", instructions="Say maybe"), finish()],
        triage=triage_worker(), drafter=drafter_worker("e01"))

    team.run(config, logger, request="Reply to e01 and say maybe")

    opening = team.requests("drafter")[0]["messages"][0]["content"][2]
    assert '"instructions":"Say maybe"' in opening["text"]
