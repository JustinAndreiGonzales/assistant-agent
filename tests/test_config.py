"""Settings and pricing validation."""

import pytest
import yaml

from src.harness.config import load_config
from src.harness.errors import ConfigError


def _rewrite(root, change):
    path = root / "config/settings.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data), encoding="utf-8")


@pytest.mark.parametrize("section, key", [
    ("budgets", "max_steps_per_agent"),
    ("budgets", "max_tokens_per_run"),
    ("budgets", "max_cost_usd_per_run"),
    ("budgets", "max_handoff_retries"),
    ("budgets", "tool_output_max_chars"),
    ("model", "max_output_tokens"),
    ("sampling", "effort"),
    ("run", "today"),
    ("models", "triage"),
])
def test_missing_key_raises(root, section, key):
    """A missing required key fails loudly."""
    _rewrite(root, lambda data: data[section].pop(key))
    with pytest.raises(ConfigError, match=f"{section}.{key}"):
        load_config(root)


def test_duplicate_key_raises(root):
    """A repeated block cannot silently replace the first one."""
    path = root / "config/settings.yaml"
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("\nbudgets:\n  max_handoff_retries: 1\n")
    with pytest.raises(ConfigError, match="duplicate key"):
        load_config(root)


def test_model_without_pricing_raises(root):
    """Cost cannot be tracked for an unpriced model."""
    _rewrite(root, lambda data: data["models"].update(triage="unknown"))
    with pytest.raises(ConfigError, match="no pricing"):
        load_config(root)


def test_project_settings_load(config):
    """The real settings keep every existing budget."""
    assert config.model == "claude-haiku-5-5"
    assert config.today == "2026-11-24"
    assert config.max_steps_per_agent > 0
