"""Run the original M1 triage inside a copy of its own code.

Started by ``evals/baseline.py`` as a separate Python process, because
the old code has the same package names as the current code. The API
key arrives on standard input.

Usage: python -I baseline_driver.py <copy> <cost cap in dollars>
"""

import dataclasses
import sys
from pathlib import Path


def run(root, cost_cap, client_factory, secret_values=()):
    """Triage the copy's inbox with the code found in ``root``."""
    sys.path.insert(0, str(root))
    # These are the old modules: nothing from "src" is loaded yet.
    from src.harness.config import load_config
    from src.harness.errors import HarnessError
    from src.harness.logger import new_run_id, RunLogger
    from src.harness.loop import run_triage

    config = dataclasses.replace(
        load_config(root), max_cost_usd_per_run=cost_cap)
    logger = RunLogger(
        root / "runs/logs", new_run_id(), secret_values=secret_values)
    try:
        run_triage(config, client_factory(config), logger)
    except HarnessError:
        # The log already holds the failure.
        pass


def main():
    """Read the key and run the live baseline."""
    root, cost_cap = Path(sys.argv[1]), float(sys.argv[2])
    api_key = sys.stdin.read().strip()

    def live_client(config):
        from src.harness.llm import AnthropicClient

        return AnthropicClient(api_key, config)

    run(root, cost_cap, live_client, [api_key])
    return 0


if __name__ == "__main__":
    sys.exit(main())
