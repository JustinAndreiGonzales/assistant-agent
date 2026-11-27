"""Prompt contents and the table."""

import pytest

from src.cli import format_table
from src.harness.errors import ConfigError
from src.harness.prompt import build_system_prompt, profile_slice
from src.tools.fixtures import read_jsonl
from tests.conftest import good_results


def test_prompt_names_no_fixture_ids_or_senders(config):
    """The prompt holds no task-specific answers."""
    prompt = build_system_prompt(config)
    for email in read_jsonl(config.fixtures_dir / "inbox.jsonl"):
        assert email["id"] not in prompt
        assert email["from"] not in prompt


def test_missing_profile_rule_fails():
    """A renamed profile line fails loudly."""
    with pytest.raises(ConfigError):
        profile_slice(
            "- **Low priority:** newsletters", ("Priority senders",))


def test_table_has_one_line_per_email():
    """Newlines in a reason cannot break the table."""
    results = good_results()
    results[0]["reason"] = "two\nlines"
    assert len(format_table(results).splitlines()) == len(results) + 1
