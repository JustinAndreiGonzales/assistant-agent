"""Shared fixtures: a throwaway project root and a harness builder."""

import json
import shutil
import socket

import pytest

from src.harness.config import PROJECT_ROOT, load_config
from src.harness.llm import MockClient, ModelResponse
from src.harness.logger import RunLogger, new_run_id

# Only what the harness needs is copied. The evals folder is not.
_COPIED = (
    "agents", "config", "contracts", "data/fixtures", "memory", "skills")


@pytest.fixture(autouse=True)
def _block_network(request, monkeypatch):
    """Fail any test that opens a network connection."""
    if request.node.get_closest_marker("live"):
        return

    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted in a test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture
def root(tmp_path):
    """Return a temporary copy of the project inputs."""
    project = tmp_path / "project"
    for relative in _COPIED:
        shutil.copytree(PROJECT_ROOT / relative, project / relative)
    return project


@pytest.fixture
def config(root):
    """Return the configuration for the temporary project."""
    return load_config(root)


@pytest.fixture
def logger(root):
    """Return a run logger in the temporary project."""
    return RunLogger(root / "runs/logs", new_run_id())


def tool_use(name, args, call_id="call_1"):
    """Build a ``tool_use`` content block."""
    return {"type": "tool_use", "id": call_id, "name": name, "input": args}


def reply(*blocks, stop_reason="tool_use", input_tokens=100,
          output_tokens=50):
    """Build a scripted model response."""
    return ModelResponse(
        content=list(blocks),
        stop_reason=stop_reason,
        usage={"input_tokens": input_tokens, "output_tokens": output_tokens},
    )


def good_results(ids=("e01", "e02", "e03", "e04", "e05", "e06")):
    """Return one valid result per email id."""
    return [
        {
            "email_id": email_id,
            "category": "fyi",
            "priority": "low",
            "needs_reply": False,
            "reason": "test",
        }
        for email_id in ids
    ]


def submit(results=None, call_id="call_submit"):
    """Build a response that calls ``submit_result``."""
    results = good_results() if results is None else results
    return reply(tool_use("submit_result", {"results": results}, call_id))


def mock(*responses):
    """Return a ``MockClient`` for the responses."""
    return MockClient(responses)


def events(logger):
    """Return the parsed log events."""
    with open(logger.path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def tool_results(client):
    """Return the tool results sent back in the last request."""
    return client.requests[-1]["messages"][-1]["content"]
