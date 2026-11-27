"""The M1 baseline: the old code, copied from its tag and run."""

import dataclasses
import json
import subprocess
import sys

import pytest

from evals import baseline
from evals.records import build_record
from evals.taskset import load_tasks
from src.harness.config import PROJECT_ROOT
from src.harness.errors import ConfigError
from tests.eval_kit import write_task_files

# Runs the real driver and old code in a new process with a mock model.
_MOCK_LAUNCH = """\
import sys
sys.path.insert(0, sys.argv[2])
import baseline_driver

root = __import__("pathlib").Path(sys.argv[1])


def client(config):
    from src.harness.llm import MockClient, ModelResponse
    results = [{"email_id": "e01", "category": "scheduling",
                "priority": "high", "needs_reply": True, "reason": "ok"}]
    return MockClient([ModelResponse(
        [{"type": "tool_use", "id": "1", "name": "submit_result",
          "input": {"results": results}}],
        "tool_use", {"input_tokens": 100, "output_tokens": 50})])


baseline_driver.run(root, 0.25, client)
"""


@pytest.fixture(scope="module")
def code_dir(tmp_path_factory):
    """Return the old code, copied once from the real repository."""
    from src.harness.config import load_config

    target = tmp_path_factory.mktemp("baseline") / "code"
    baseline.extract_code(load_config(), target, PROJECT_ROOT)
    return target


def test_copy_is_the_code_at_the_tag(code_dir):
    """The old single-agent prompt is there and later parts are not."""
    prompt = (code_dir / "src/harness/prompt.py").read_text()

    assert "You triage a user's email inbox." in prompt
    assert not (code_dir / "src/orchestration/dispatch.py").exists()


@pytest.mark.parametrize("folder", ["evals", "tests", "meta", "skills"])
def test_copy_leaves_out_what_the_old_triage_does_not_need(
        code_dir, folder):
    """Above all, no evaluation task is copied."""
    assert not (code_dir / folder).exists()


def test_moved_tag_is_refused(config, tmp_path):
    """The baseline cannot silently become another commit."""
    moved = dataclasses.replace(config, baseline_commit="0" * 40)

    with pytest.raises(ConfigError, match="points at"):
        baseline.extract_code(moved, tmp_path / "code", PROJECT_ROOT)

    assert not (tmp_path / "code").exists()


def test_old_code_labels_the_tasks_email(config, code_dir, tmp_path):
    """The real M1 loop runs on one email and is scored from its log."""
    write_task_files(config.root)
    task = load_tasks(config, "search")[0]
    root = tmp_path / "copy"

    def launch(copy, cap):
        subprocess.run(
            [sys.executable, "-I", "-c", _MOCK_LAUNCH, str(copy),
             str(PROJECT_ROOT / "evals")],
            check=True, capture_output=True)

    baseline.run_baseline(config, task, root, code_dir, launch)
    record = build_record(root, task, "baseline", 1)

    assert record["status"] == "success"
    assert record["triage"][0]["email_id"] == "e01"
    assert record["cost_usd"] > 0
    inbox = (root / "data/fixtures/inbox.jsonl").read_text().splitlines()
    assert [json.loads(line)["id"] for line in inbox] == ["e01"]


def test_run_that_leaves_no_log_is_not_scored(config, code_dir, tmp_path):
    """A driver that crashes counts as infrastructure."""
    write_task_files(config.root)
    task = load_tasks(config, "search")[0]
    root = tmp_path / "copy"

    baseline.run_baseline(
        config, task, root, code_dir, lambda copy, cap: None)

    record = build_record(root, task, "baseline", 1)
    assert (record["status"], record["infrastructure"]) == ("NoRunEnd", True)


def test_api_key_reaches_the_driver_on_standard_input_only(
        monkeypatch, tmp_path):
    """The key is not an argument or an environment variable."""
    seen = {}

    def fake_run(argv, **options):
        seen.update(argv=argv, options=options)

    monkeypatch.setattr(baseline.subprocess, "run", fake_run)

    baseline.launch_driver(tmp_path, 0.25, "test-key-value")

    assert seen["options"]["input"] == "test-key-value"
    assert "test-key-value" not in " ".join(seen["argv"])
    assert "env" not in seen["options"]
    assert seen["argv"][1:3] == ["-I", str(baseline.DRIVER)]
