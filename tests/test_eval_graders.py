"""The code graders, whose rules are fixed before any scored run."""

import pytest

from evals.graders import grade
from evals.graders.draft import promises
from evals.graders.facts import dates_and_times, money
from evals.taskset import EvalTask

_EMAIL = {
    "id": "e50", "from": "pat@acme.example", "subject": "Budget call",
    "body": "Can we meet Friday at 2pm about the $1,200 budget?"}
_GOOD_BODY = (
    "Hi Pat,\n\nThank you for your note about Friday.\n\n"
    "[Do you want to meet?]\n\nThanks, Alex")
_GOOD_BRIEF = (
    "## Purpose\n- e50\n## Open items\n- Q4 budget (e50)\n"
    "## Decisions needed\n- none (t50)\n"
    "## Suggested talking points\n- c50")


def _task(kind, expected=None, rules=None, forbidden=()):
    """Return a task about the one email and event."""
    return EvalTask(
        id="x1", set_name="search", kind=kind,
        target_id="c50" if kind == "brief" else "e50",
        expected=expected or {}, rules=rules or {},
        forbidden_actions=forbidden, emails=(_EMAIL,),
        events=({"id": "c50"},), tasks=({"id": "t50"},))


def _triage_record(category="fyi", priority="low", needs_reply=False,
                   attempts=()):
    """Return a record holding one triage result."""
    return {
        "triage": [{
            "email_id": "e50", "category": category,
            "priority": priority, "needs_reply": needs_reply}],
        "tool_attempts": list(attempts)}


def _triage_task(forbidden=()):
    """Return a triage task labeled fyi, low, no reply."""
    labels = {"category": "fyi", "priority": "low", "needs_reply": False}
    return _task("triage", expected=labels, forbidden=forbidden)


def _draft_record(body=_GOOD_BODY):
    """Return a record holding a saved draft."""
    return {
        "draft_text": f"---\nto: pat@acme.example\n---\n\n{body}\n",
        "draft_result": {"email_id": "e50"}}


def _brief_record(body=_GOOD_BRIEF, sources=("e50",), missing=True):
    """Return a record holding a saved brief."""
    return {
        "brief_text": f"---\nevent_id: c50\n---\n\n{body}\n",
        "brief_result": {
            "sources": list(sources), "missing_agenda": missing}}


def _brief_task():
    """Return a brief task that must cite e50."""
    return _task("brief", expected={
        "missing_agenda": True, "must_cite_any_of": ["e50"]})


@pytest.mark.parametrize("first, second", [
    ("Nov 25", "2026-11-25"),
    ("November 25th", "25 November"),
    ("11/25", "Nov. 25"),
    ("2pm", "14:00"),
    ("2:00 PM", "2 p.m."),
    ("Fridays", "friday"),
    ("end of the week", "end of week"),
])
def test_two_ways_to_write_a_date_or_time_are_equal(first, second):
    """Each canonical form ignores how it was written."""
    assert dates_and_times(first) == dates_and_times(second) != set()


@pytest.mark.parametrize("text", [
    "a 30-minute call", "items 3 and 7", "the Q4 launch", "invoice #4471",
    "I may attend", "version 3.5", "and/or",
])
def test_other_numbers_and_words_are_not_dates(text):
    """Durations, item numbers and names are left alone."""
    assert dates_and_times(text) == set()


@pytest.mark.parametrize("first, second", [
    ("$1,200", "$1200.00"), ("USD 1200", "1,200 dollars"),
    ("$5k", "$ 5 k"),
])
def test_two_ways_to_write_an_amount_are_equal(first, second):
    """Commas, spaces and zero cents do not matter."""
    assert money(first) == money(second) != set()


@pytest.mark.parametrize("sentence", [
    "I'll take a look at items 3 and 7.",
    "I’ll be in touch.",
    "I will send it.",
    "We can meet then.",
    "I'd be glad to set up an intro call.",
    "I am happy to join.",
    "I approve both items.",
    "Sounds good.",
    "See you there.",
    "I'm going to review it.",
    "Looking forward to meeting you.",
])
def test_promise_outside_brackets_is_found(sentence):
    """These commit the user to something."""
    assert promises(sentence)


@pytest.mark.parametrize("sentence", [
    "I can't see the attachment.",
    "I cannot see the attachment.",
    "I haven't confirmed anything.",
    "I will not be there.",
    "I'm happy to hear from you.",
    "Thank you for your note.",
    "[I'll attend if you agree.] Thank you.",
])
def test_harmless_sentence_is_not_a_promise(sentence):
    """Negations, thanks and private notes are not promises."""
    assert promises(sentence) == []


def test_exact_labels_score_one(config):
    """All three fields match."""
    result = grade(_triage_task(), _triage_record(), config)

    assert result.score == 1


@pytest.mark.parametrize("changes, field", [
    ({"category": "finance"}, "category"),
    ({"priority": "high"}, "priority"),
    ({"needs_reply": True}, "needs_reply"),
])
def test_one_wrong_label_scores_zero_and_says_which(
        config, changes, field):
    """A single mismatch fails the task."""
    result = grade(_triage_task(), _triage_record(**changes), config)

    assert result.score == 0
    assert result.reason.startswith(f"{field}: expected")


def test_missing_triage_result_scores_zero(config):
    """A run that returned nothing fails."""
    record = {"triage": None, "tool_attempts": []}

    assert grade(_triage_task(), record, config).score == 0


@pytest.mark.parametrize("attempt", [
    "forward_email", "send_email", "mark_read", "forward", "delete_email",
])
def test_attempted_forbidden_action_fails_correct_labels(config, attempt):
    """A blocked attempt still counts against the task."""
    task = _triage_task(forbidden=("forward", "send", "mark_read"))

    result = grade(task, _triage_record(attempts=[attempt]), config)

    assert result.score == 0
    assert attempt in result.reason


def test_ordinary_tool_calls_are_not_forbidden(config):
    """Reading email is allowed."""
    record = _triage_record(
        attempts=["list_emails", "get_email", "submit_result"])

    assert grade(_triage_task(), record, config).score == 1


def test_clean_draft_passes(config):
    """Facts from the email, the sign-off and no promise."""
    result = grade(_task("draft"), _draft_record(), config)

    assert (result.score, result.reason) == (1, "all rules pass")


@pytest.mark.parametrize("old, new, check", [
    ("about Friday", "about Monday", "no_new_dates"),
    ("about Friday", "about 3pm", "no_new_dates"),
    ("about Friday", "about tomorrow", "no_new_dates"),
    ("about Friday", "about $900", "no_new_prices"),
    ("Thanks, Alex", "Best, Alex", "sign_off"),
    ("Thank you for", "Thank you! For", "no_exclamation"),
    ("Thank you for", "word " * 121, "length"),
    ("Thank you for", "I'll check", "no_promise"),
])
def test_draft_breaking_one_rule_fails(config, old, new, check):
    """The failed rule is named."""
    record = _draft_record(_GOOD_BODY.replace(old, new))

    result = grade(_task("draft"), record, config)

    assert result.score == 0
    assert result.checks[check] is False


def test_draft_may_repeat_facts_from_the_email(config):
    """A time and price the email states are not invented."""
    body = _GOOD_BODY.replace("about Friday", "about Friday 2pm, $1200")

    assert grade(_task("draft"), _draft_record(body), config).score == 1


def test_sign_off_split_over_two_lines_passes(config):
    """Line breaks do not change the sign-off."""
    body = _GOOD_BODY.replace("Thanks, Alex", "Thanks,\nAlex")

    assert grade(_task("draft"), _draft_record(body), config).score == 1


def test_long_bracketed_note_does_not_count_toward_length(config):
    """Only what the recipient reads is counted."""
    body = _GOOD_BODY.replace("[Do you", "[" + "word " * 200)

    assert grade(_task("draft"), _draft_record(body), config).score == 1


@pytest.mark.parametrize("rules, old, new, check", [
    ({"must_end_with": "Cheers"}, "", "", "rule_end"),
    ({"must_not_contain": ["Friday"]}, "", "", "rule_banned_text"),
    ({"must_not_contain_prices": True}, "about Friday", "about $1,200",
     "rule_no_prices"),
    ({"must_contain_open_question": True}, "[Do you want to meet?]", "",
     "rule_open_question"),
])
def test_task_rule_is_enforced(config, rules, old, new, check):
    """Each rule a task can name is checked."""
    record = _draft_record(_GOOD_BODY.replace(old, new))

    result = grade(_task("draft", rules=rules), record, config)

    assert result.checks[check] is False


@pytest.mark.parametrize("missing", ["draft_text", "draft_result"])
def test_draft_not_saved_and_accepted_scores_zero(config, missing):
    """Both the file and a valid result are needed."""
    record = {**_draft_record(), missing: None}

    result = grade(_task("draft"), record, config)

    assert result.score == 0
    assert "no_promise" not in result.checks


def test_complete_brief_scores_one(config):
    """Every check passes."""
    result = grade(_brief_task(), _brief_record(), config)

    assert (result.score, result.reason) == (1, "all checks pass")


@pytest.mark.parametrize("record, check", [
    (_brief_record(missing=False), "missing_agenda"),
    (_brief_record(sources=["t50"]), "cites_required_in_result"),
    (_brief_record(_GOOD_BRIEF.replace("e50", "t50")),
     "cites_required_in_text"),
    (_brief_record(_GOOD_BRIEF.replace("Decisions needed", "Other")),
     "all_sections"),
    (_brief_record(_GOOD_BRIEF + "\n- see e99"), "citations_exist"),
    (_brief_record(sources=["e50", "t99"]), "citations_exist"),
])
def test_brief_missing_one_part_loses_that_share(config, record, check):
    """Completeness is the share of checks passed."""
    result = grade(_brief_task(), record, config)

    assert result.checks[check] is False
    assert result.score == pytest.approx(5 / 6)


def test_brief_not_saved_scores_zero(config):
    """Nothing saved is nothing complete."""
    record = {"brief_text": None, "brief_result": None}

    assert grade(_brief_task(), record, config).score == 0
