"""Step, token and cost budgets for one run."""

from src.harness.errors import BudgetExceededError, StepLimitExceededError

TOKENS_PER_PRICE_UNIT = 1_000_000


class Ledger:
    """Token and cost use shared by every agent in one run."""

    def __init__(self):
        """Start with nothing used."""
        self.input_tokens = 0
        self.output_tokens = 0
        self.cost_usd = 0.0

    @property
    def total_tokens(self):
        """Return input plus output tokens used so far."""
        return self.input_tokens + self.output_tokens

    def add(self, input_tokens, output_tokens, cost_usd):
        """Add one model call."""
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.cost_usd += cost_usd

    def totals(self):
        """Return the run's totals for the log."""
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": round(self.cost_usd, 8),
        }


class Budget:
    """One agent's budget: stop before a call once a cap is hit.

    Steps are counted per agent. Token and cost caps apply to the whole
    run, through a ledger that agents share. The cost of a call is only
    known afterwards, so a run can overshoot a token or cost cap by at
    most one call (D6).
    """

    def __init__(self, config, ledger=None):
        """Use the limits and prices in ``config``.

        Without ``ledger``, this agent is the whole run.
        """
        self._config = config
        self.ledger = Ledger() if ledger is None else ledger
        self.steps = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.cost_usd = 0.0

    @property
    def total_tokens(self):
        """Return input plus output tokens used so far."""
        return self.input_tokens + self.output_tokens

    def check_before_call(self):
        """Raise if no further model call is allowed."""
        config = self._config
        if self.steps >= config.max_steps_per_agent:
            raise StepLimitExceededError(
                f"used {self.steps} of {config.max_steps_per_agent} steps")
        if self.ledger.total_tokens >= config.max_tokens_per_run:
            raise BudgetExceededError(
                f"token cap: used {self.ledger.total_tokens} of "
                f"{config.max_tokens_per_run}")
        if self.ledger.cost_usd >= config.max_cost_usd_per_run:
            raise BudgetExceededError(
                f"cost cap: used ${self.ledger.cost_usd:.6f} of "
                f"${config.max_cost_usd_per_run:.2f}")

    def _tier_for(self, prompt_tokens):
        """Return the price tier for a prompt of this size."""
        for tier in self._config.price_tiers:
            limit = tier.max_prompt_tokens
            if limit is None or prompt_tokens <= limit:
                return tier
        return self._config.price_tiers[-1]

    def record(self, usage):
        """Add one model call's usage and return its cost in dollars.

        Caching is off (D9). Any cache tokens that still appear count
        as input tokens at the base input price.
        """
        prompt_tokens = sum(
            usage.get(key) or 0
            for key in (
                "input_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
            )
        )
        output_tokens = usage.get("output_tokens") or 0
        tier = self._tier_for(prompt_tokens)
        cost = (
            prompt_tokens * tier.input_price
            + output_tokens * tier.output_price
        ) / TOKENS_PER_PRICE_UNIT
        self.steps += 1
        self.input_tokens += prompt_tokens
        self.output_tokens += output_tokens
        self.cost_usd += cost
        self.ledger.add(prompt_tokens, output_tokens, cost)
        return cost

    def totals(self):
        """Return the usage totals for the run log."""
        return {
            "steps": self.steps,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": round(self.cost_usd, 8),
        }
