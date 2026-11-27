"""Pricing tiers and output truncation."""

import pytest

from src.harness.budget import Budget
from src.harness.truncate import truncate
from src.tools.emails import wrap_untrusted


def test_haiku_price_tier_depends_on_prompt_length(config):
    """The whole call is priced by the tier its prompt falls in."""
    low, high = config.price_tiers
    limit = low.max_prompt_tokens
    for tokens, tier in ((limit, low), (limit + 1, high)):
        cost = Budget(config).record(
            {"input_tokens": tokens, "output_tokens": 1000})
        expected = (
            tokens * tier.input_price + 1000 * tier.output_price) / 1e6
        assert cost == pytest.approx(expected)


def test_cache_tokens_count_toward_prompt_length(config):
    """Cache reads and writes are part of the prompt."""
    budget = Budget(config)
    budget.record({
        "input_tokens": 10, "cache_read_input_tokens": 20,
        "cache_creation_input_tokens": 30, "output_tokens": 0,
    })
    assert budget.input_tokens == 60


def test_short_output_is_unchanged():
    """Nothing is added when the text fits."""
    assert truncate("abc", 3) == ("abc", False)


def test_long_output_gets_note_and_flag():
    """A cut is visible and flagged."""
    text, flag = truncate("x" * 50, 10)
    assert flag
    assert text.startswith("x" * 10 + "[truncated: showed 10 of 50 chars")
    assert "fetch one item by id]" in text


def test_truncation_closes_untrusted_wrapper():
    """A cut inside email text never leaves the wrapper open."""
    wrapped = wrap_untrusted("e01", "body", "word " * 100)
    for limit in range(70, len(wrapped)):
        text, _ = truncate(wrapped, limit)
        body = text[:text.index("[truncated")]
        assert body.count("<untrusted_email ") == body.count(
            "</untrusted_email>")
