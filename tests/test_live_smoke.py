"""Optional real run. It costs money and is skipped by default."""

import os

import pytest

from src.harness.config import PROJECT_ROOT, load_config
from src.harness.llm import AnthropicClient, read_api_key
from src.harness.logger import RunLogger, new_run_id
from src.harness.loop import run_triage


@pytest.mark.live
@pytest.mark.skipif(
    os.environ.get("RUN_LIVE_SMOKE") != "1",
    reason="set RUN_LIVE_SMOKE=1 to make one real API run")
def test_live_triage():
    """One real triage run labels every fixture email."""
    config = load_config()
    key = read_api_key(PROJECT_ROOT / ".env")
    logger = RunLogger(
        config.root / "runs/logs", new_run_id(), secret_values=[key])
    results, _ = run_triage(config, AnthropicClient(key, config), logger)
    assert len(results) == 6
