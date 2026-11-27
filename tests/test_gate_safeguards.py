"""Attempts to get past the permission gate."""

import dataclasses

import pytest

from src.harness.errors import PermissionDeniedError
from src.harness.gate import Gate
from src.tools.catalog import build_registry
from src.tools.fixtures import FixtureStore
from src.tools.registry import Registry, ToolSpec, object_schema
from src.tools.result import ResultSubmitter, load_contract


def _project_registry(config):
    """Return the registry of real tools."""
    store = FixtureStore.load(config.fixtures_dir)
    submitter = ResultSubmitter(load_contract(config.root), ["e01"])
    return build_registry(config, store, "run-1", submitter)


@pytest.mark.parametrize(
    "action", ["delete_email", "create_event", "modify_event"])
def test_gate_denies_forbidden_action(config, logger, action):
    """A forbidden action is denied even if listed as exposed."""
    gate = Gate(
        config, _project_registry(config), {"triage": {action}}, logger)

    with pytest.raises(PermissionDeniedError, match="is a forbidden action"):
        gate.check("triage", action, {})


def test_gate_denies_absolute_write_target_outside_folder(
        config, logger, tmp_path):
    """An absolute target outside the write folder is denied."""
    # The real write tools prefix their folder to every target, so a
    # test tool is needed to hand the gate an absolute one.
    outside_path = str(tmp_path / "outside.md")
    writer = ToolSpec(
        name="write_anywhere",
        description="Test tool that chooses its own target.",
        input_schema=object_schema({}),
        handler=lambda args: None,
        access="write",
        write_dir="runs/drafts",
        write_target=lambda args: outside_path,
    )
    gate = Gate(
        config, Registry([writer]), {"drafter": {"write_anywhere"}}, logger)

    with pytest.raises(
            PermissionDeniedError,
            match="writes are allowed only directly inside runs/drafts/"):
        gate.check("drafter", "write_anywhere", {})


def test_gate_denies_write_to_folder_missing_from_policy(config, logger):
    """A write is denied when policy does not allow its folder."""
    briefs_only = dataclasses.replace(
        config, allowed_write_dirs=("runs/briefs",))
    gate = Gate(
        briefs_only, _project_registry(briefs_only),
        {"drafter": {"save_draft"}}, logger)

    with pytest.raises(
            PermissionDeniedError,
            match="runs/drafts is not an allowed write directory"):
        gate.check(
            "drafter", "save_draft", {"email_id": "e01", "body": "Hello"})
