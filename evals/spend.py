"""The running total of billed evaluation work.

Costs are calculated from token counts and ``pricing.yaml``. The
console balance is the real figure.
"""

import json

from src.harness.errors import BudgetExceededError

LEDGER = "runs/evals/spend.jsonl"


def total_spent(config):
    """Return the dollars recorded so far."""
    path = config.root / LEDGER
    if not path.is_file():
        return 0.0
    with open(path, encoding="utf-8") as handle:
        return sum(json.loads(line)["cost_usd"] for line in handle)


def record_spend(config, cost_usd, what):
    """Add one billed item to the ledger."""
    path = config.root / LEDGER
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"cost_usd": cost_usd, "what": what}) + "\n")


def remaining(config):
    """Return the dollars left under the cap for all evaluation work."""
    return config.eval_max_cost_usd_all_runs - total_spent(config)


def require_room(config):
    """Refuse to start unless a whole task cap still fits."""
    if remaining(config) < config.eval_max_cost_usd_per_task:
        raise BudgetExceededError(
            f"evaluation spend is ${total_spent(config):.4f} of "
            f"${config.eval_max_cost_usd_all_runs:.2f}; there is no room "
            f"for another task")
