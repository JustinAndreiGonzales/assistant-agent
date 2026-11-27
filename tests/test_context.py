"""What each task type is given: one skill and its profile lines."""

import hashlib

import pytest

from src.harness.loop import run_task
from tests.conftest import events
from tests.task_scripts import brief_script, draft_script, triage_script


def _first_request(config, logger, task, request, script):
    """Run a task and return the first request the model received."""
    client = script()
    run_task(config, client, logger, task, request=request)
    return client.requests[0]


def _message_text(sent):
    """Return the text of the first user message."""
    return "\n".join(
        block["text"] for block in sent["messages"][0]["content"])


@pytest.mark.parametrize("task, request_data, script, own, other, third", [
    ("triage", None, triage_script,
     "# Triage email", "# Draft reply", "# Meeting prep"),
    ("draft", {"email_id": "e01"}, draft_script,
     "# Draft reply", "# Triage email", "# Meeting prep"),
    ("brief", {"event_id": "c01"}, brief_script,
     "# Meeting prep", "# Triage email", "# Draft reply"),
])
def test_task_is_sent_only_its_own_skill(
        config, logger, task, request_data, script, own, other, third):
    """No other task's instructions reach the model."""
    sent = _first_request(config, logger, task, request_data, script)

    everything = sent["system"] + _message_text(sent)
    assert own in everything
    assert other not in everything
    assert third not in everything


def test_task_does_not_open_other_skills(config, logger):
    """A broken skill does not affect a task that does not use it."""
    broken = config.skills_dir / "draft-reply/SKILL.md"
    broken.write_text("not a skill", encoding="utf-8")

    results, _ = run_task(config, triage_script(), logger, "triage")

    assert len(results) == 6


@pytest.mark.parametrize("task, request_data, script, memory", [
    ("triage", None, triage_script,
     "- **Priority senders:** anyone at acme.example, partners at "
     "partner.example\n"
     "- **Low priority:** newsletters, automated notifications"),
    ("draft", {"email_id": "e01"}, draft_script,
     "- **Tone for replies:** Warm, brief, no exclamation marks, sign off "
     'with "Thanks, Alex"\n'
     "- **Never without asking:** Commit to dates, approve payments, accept "
     "meetings"),
    ("brief", {"event_id": "c01"}, brief_script,
     "- **Summary format:** Bullets, most urgent first, one line each"),
])
def test_task_is_sent_only_its_profile_lines(
        config, logger, task, request_data, script, memory):
    """The memory block holds exactly the lines for the task."""
    sent = _first_request(config, logger, task, request_data, script)

    assert sent["messages"][0]["content"][1]["text"] == (
        f"<memory>\n{memory}\n</memory>")


@pytest.mark.parametrize("absent", [
    "newsletter", "Priority senders", "Warm, brief", "Summary format",
    "save_draft",
])
def test_system_prompt_holds_no_procedure_or_profile(
        config, logger, absent):
    """Procedures and user rules stay out of the system prompt."""
    sent = _first_request(config, logger, "triage", None, triage_script)

    assert absent not in sent["system"]


@pytest.mark.parametrize("task, request_data, script, task_id, skill", [
    ("triage", None, triage_script, "triage:inbox", "triage-email"),
    ("draft", {"email_id": "e01"}, draft_script, "draft:e01",
     "draft-reply"),
    ("brief", {"event_id": "c01"}, brief_script, "brief:c01",
     "meeting-prep"),
])
def test_log_shows_which_skill_loaded_for_task(
        config, logger, task, request_data, script, task_id, skill):
    """One log event names the task, the skill and its exact version."""
    run_task(config, script(), logger, task, request=request_data)

    loaded = [e for e in events(logger) if e["event"] == "skill_loaded"]
    path = config.skills_dir / skill / "SKILL.md"
    assert [
        (e["task_id"], e["skill_name"], e["skill_path"], e["skill_hash"])
        for e in loaded
    ] == [(
        task_id, skill, f"skills/{skill}/SKILL.md",
        hashlib.sha256(path.read_bytes()).hexdigest(),
    )]
