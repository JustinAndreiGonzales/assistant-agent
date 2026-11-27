"""The Agent Skills format and the three skills."""

import pytest

from src.harness.errors import ConfigError
from src.harness.skills import load_skill
from src.tools.fixtures import read_jsonl
from src.tools.result import load_contract


def _write_skill(config, text, folder="example"):
    """Write ``text`` as the SKILL.md of a skill folder."""
    directory = config.skills_dir / folder
    directory.mkdir()
    (directory / "SKILL.md").write_text(text, encoding="utf-8")


def _document(name="example", description="Does it. Use when asked.",
              body="Do the thing."):
    """Return a skill file; the defaults are valid."""
    return f"---\nname: {name}\ndescription: {description}\n---\n{body}\n"


def test_load_skill_returns_body_without_frontmatter(config):
    """Only the instructions are loaded as the body."""
    _write_skill(config, _document(body="# Title\n\nStep one."))

    skill = load_skill(config, "example")

    assert skill.body == "# Title\n\nStep one."
    assert skill.path == "skills/example/SKILL.md"


@pytest.mark.parametrize("name", [
    "triage-email", "draft-reply", "meeting-prep"])
def test_project_skill_is_valid(config, name):
    """Each skill the assistant uses passes the format checks."""
    skill = load_skill(config, name)

    assert skill.name == name
    assert "TODO" not in skill.body


@pytest.mark.parametrize("text, problem", [
    ("# No frontmatter\n", "needs YAML frontmatter"),
    ("---\ndescription: Use when asked.\n---\nBody\n", "invalid name"),
    (_document(name="Example"), "invalid name"),
    (_document(name="-example"), "invalid name"),
    (_document(name="ex--ample"), "invalid name"),
    (_document(name="a" * 65), "invalid name"),
    (_document(name="other"), "must match its folder"),
    ("---\nname: example\n---\nBody\n", "needs a description"),
    (_document(description="Use when " + "x" * 1024), "needs a description"),
    (_document(description="Does a thing."), "must say 'Use when'"),
    (_document(body=""), "has no instructions"),
])
def test_load_skill_rejects_invalid_format(config, text, problem):
    """A skill that breaks the format is refused with the reason."""
    _write_skill(config, text)

    with pytest.raises(ConfigError, match=problem):
        load_skill(config, "example")


def test_load_skill_reports_missing_skill(config):
    """A skill that does not exist is a configuration error."""
    with pytest.raises(ConfigError, match="cannot load skill absent"):
        load_skill(config, "absent")


@pytest.mark.parametrize("field", ["id", "from"])
def test_triage_skill_names_no_fixture_email(config, field):
    """The triage skill holds no task-specific answers."""
    body = load_skill(config, "triage-email").body

    named = [
        email[field]
        for email in read_jsonl(config.fixtures_dir / "inbox.jsonl")
        if email[field] in body
    ]

    assert named == []


def test_triage_skill_states_the_contract_reason_limit(config):
    """The limit written in the skill matches the schema."""
    contract = load_contract(config.root)
    limit = contract["$defs"]["triage_result"]["properties"]["reason"][
        "maxLength"]

    body = load_skill(config, "triage-email").body

    assert f"at most {limit} characters" in body
