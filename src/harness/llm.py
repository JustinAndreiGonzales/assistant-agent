"""Model client interface, the Anthropic client and a scripted mock.

Requests send no ``temperature``: API version 2026-10-21 removed it and
``claude-haiku-5-5`` rejects it. Thinking is left at the model default
(adaptive) and its depth is set with ``output_config.effort``.
"""

import copy
from dataclasses import dataclass
from typing import Protocol

import anthropic
from dotenv import dotenv_values

from src.harness.errors import ConfigError, ModelCallError

API_BASE_URL = "https://api.anthropic.com"
API_KEY_NAME = "ANTHROPIC_API_KEY"


@dataclass
class ModelResponse:
    """The parts of a model response that the harness uses."""

    content: list
    stop_reason: str | None
    usage: dict
    stop_details: dict | None = None


class ModelClient(Protocol):
    """Interface shared by the real client and the mock."""

    def create(self, system, messages, tools):
        """Make one model call and return a ``ModelResponse``."""


def read_api_key(env_path):
    """Read the API key from the ``.env`` file without exporting it."""
    key = dotenv_values(env_path).get(API_KEY_NAME)
    if not key:
        raise ConfigError(f"{API_KEY_NAME} is not set in .env")
    return key


class AnthropicClient:
    """Call the Messages API.

    Transient errors rely on the SDK's built-in retries (D8). No prompt
    caching is requested (D9).
    """

    def __init__(self, api_key, config):
        """Create a client pinned to the Anthropic API."""
        self._client = anthropic.Anthropic(
            api_key=api_key, base_url=API_BASE_URL)
        self._config = config

    def create(self, system, messages, tools):
        """Make one non-streaming call."""
        try:
            message = self._client.messages.create(
                model=self._config.model,
                max_tokens=self._config.max_output_tokens,
                output_config={"effort": self._config.effort},
                system=system,
                messages=messages,
                tools=tools,
            )
        except anthropic.AnthropicError as exc:
            raise ModelCallError(f"{type(exc).__name__}: {exc}") from exc
        details = getattr(message, "stop_details", None)
        return ModelResponse(
            # exclude_unset keeps each block as the API sent it, which
            # matters because thinking blocks must be returned intact.
            content=[
                block.model_dump(mode="json", exclude_unset=True)
                for block in message.content
            ],
            stop_reason=message.stop_reason,
            usage=message.usage.model_dump(mode="json", exclude_unset=True),
            stop_details=(
                None if details is None else details.model_dump(mode="json")
            ),
        )


class MockClient:
    """Replay scripted responses and record every request."""

    def __init__(self, responses):
        """Store the scripted responses (or exceptions to raise)."""
        self._responses = list(responses)
        self.requests = []

    def create(self, system, messages, tools):
        """Return the next scripted response."""
        self.requests.append(copy.deepcopy(
            {"system": system, "messages": messages, "tools": tools}))
        if not self._responses:
            raise ModelCallError("mock has no more scripted responses")
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return copy.deepcopy(response)
