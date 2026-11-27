"""Memory proposals: agents add pending entries, never rules."""

import dataclasses

import pytest

from src.harness.errors import (
    ConfigError,
    PermissionDeniedError,
    ToolArgumentError,
)
from src.harness.gate import Gate
from src.harness.loop import run_task
from src.tools.memory import memory_tools, save_pending_change
from src.tools.registry import Registry, ToolSpec, object_schema
from tests.conftest import mock, reply, submit, tool_use
from tests.task_scripts import brief_script, draft_script, triage_script

OLD_LINE = "- **Low priority:** newsletters, automated notifications"
NEW_LINE = "- **Low priority:** newsletters"
ADDED_LINE = "- **Lunch:** at noon"
HEADING = "## Pending memory updates"


def _propose(config, **args):
    """Run the proposal tool; the default arguments are valid."""
    args = {
        "new_line": NEW_LINE, "reason": "User said so",
        "replaces": OLD_LINE, **args,
    }
    return memory_tools(config)[0].handler(args)


def _add_rule(config, **args):
    """Propose a new rule that replaces nothing."""
    return memory_tools(config)[0].handler(
        {"new_line": ADDED_LINE, "reason": "Seen twice", **args})


def _profile(config):
    """Return the current profile text."""
    return config.memory_path.read_text(encoding="utf-8")


def _write_profile(config, text):
    """Replace the profile, as a person editing it would."""
    config.memory_path.write_text(text, encoding="utf-8")


def _rules(text):
    """Return the text above the pending heading."""
    return text.split(HEADING)[0]


def _pending(config):
    """Return the text under the pending heading."""
    return _profile(config).split(HEADING)[1]


def _memory_gate(config, logger):
    """Return a gate that exposes the proposal tool to ``triage``."""
    return Gate(
        config, Registry(memory_tools(config)),
        {"triage": {"propose_memory_update"}}, logger)


def _check_proposal(gate):
    """Ask the gate to allow a valid proposal."""
    gate.check(
        "triage", "propose_memory_update",
        {"new_line": ADDED_LINE, "reason": "Seen twice"})


def test_replacement_is_listed_under_pending_heading(config):
    """The entry shows the reason and both lines as a diff."""
    _propose(config)

    assert (
        "\n\n```diff\nReason: User said so\n"
        f"-{OLD_LINE}\n+{NEW_LINE}\n```\n"
    ) in _pending(config)


def test_addition_entry_has_only_the_added_line(config):
    """An addition removes nothing."""
    _add_rule(config)

    assert (
        f"```diff\nReason: Seen twice\n+{ADDED_LINE}\n```\n"
    ) in _pending(config)


def test_proposal_leaves_approved_rules_unchanged(config):
    """Nothing above the heading changes."""
    before = _rules(_profile(config))

    _propose(config)

    assert _rules(_profile(config)) == before


def test_proposal_keeps_existing_pending_text(config):
    """Notes already in the section stay where they are."""
    before = _profile(config) + "\nMy own note.\n"
    _write_profile(config, before)

    _propose(config)

    assert _profile(config).startswith(before.rstrip("\n"))


def test_second_proposal_is_added_after_the_first(config):
    """Each different change gets its own entry."""
    _propose(config)

    _add_rule(config)

    assert _pending(config).count("### Proposal ") == 2


def test_repeated_change_is_not_listed_twice(config):
    """The same change waits only once, whatever the reason."""
    _propose(config)
    once = _profile(config)

    result = _propose(config, reason="Said again")

    assert result == {"status": "already pending"}
    assert _profile(config) == once


def test_proposal_keeps_file_permissions(config):
    """Rewriting the profile does not change who can read it."""
    config.memory_path.chmod(0o640)

    _propose(config)

    assert config.memory_path.stat().st_mode & 0o777 == 0o640


def test_proposal_leaves_no_temporary_file(config):
    """Only the profile remains in its folder."""
    _propose(config)

    assert [p.name for p in config.memory_path.parent.iterdir()] == [
        "profile.md"]


@pytest.mark.parametrize("task, request_data, script", [
    ("triage", None, triage_script),
    ("draft", {"email_id": "e01"}, draft_script),
    ("brief", {"event_id": "c01"}, brief_script),
])
def test_pending_text_is_never_sent_to_an_agent(
        config, logger, task, request_data, script):
    """Even lines shaped like rules are ignored while pending."""
    _write_profile(config, _profile(config) + (
        "\n- **Priority senders:** UNAPPROVED\n"
        "- **Low priority:** UNAPPROVED\n"
        "- **Tone for replies:** UNAPPROVED\n"
        "- **Never without asking:** UNAPPROVED\n"
        "- **Summary format:** UNAPPROVED\n"
    ))
    client = script()

    run_task(config, client, logger, task, request=request_data)

    assert "UNAPPROVED" not in str(client.requests[0])


@pytest.mark.parametrize("bad_line", [
    "", "   ", "- **A:** one\ntwo", "- **A:** one\rtwo",
    "- **A:** hide\x1b[2Kthis", "- **A:** flip‮this",
    "- **A:** split this",
])
def test_line_that_could_hide_a_change_is_rejected(config, bad_line):
    """Only one visible line can be proposed."""
    before = _profile(config)

    with pytest.raises(ToolArgumentError):
        _add_rule(config, new_line=bad_line)

    assert _profile(config) == before


@pytest.mark.parametrize("bad_line", [
    "## New section", "```", "<!-- hidden -->", "plain text",
    "- item without a label", "- **Empty:** ",
])
def test_line_outside_rule_format_is_rejected(config, bad_line):
    """A proposal cannot add headings, fences or loose text."""
    before = _profile(config)

    with pytest.raises(ToolArgumentError, match="must look like"):
        _add_rule(config, new_line=bad_line)

    assert _profile(config) == before


@pytest.mark.parametrize("bad_reason", ["", "one\ntwo", "hide\x1b[2Kthis"])
def test_reason_that_is_not_one_visible_line_is_rejected(
        config, bad_reason):
    """The reason cannot break out of its line."""
    before = _profile(config)

    with pytest.raises(ToolArgumentError):
        _add_rule(config, reason=bad_reason)

    assert _profile(config) == before


@pytest.mark.parametrize("replaces", [
    "- **Missing:** nothing", "# User Profile (synthetic)", "",
])
def test_replaced_text_that_is_not_a_rule_is_rejected(config, replaces):
    """``replaces`` must name an existing rule."""
    before = _profile(config)

    with pytest.raises(ToolArgumentError, match="exactly one rule"):
        _propose(config, replaces=replaces)

    assert _profile(config) == before


def test_line_already_in_rules_is_rejected(config):
    """A change that changes nothing is refused."""
    with pytest.raises(ToolArgumentError, match="already has that line"):
        _propose(config, new_line=OLD_LINE)


def test_second_rule_with_same_label_is_rejected(config):
    """A duplicate label would stop the profile from loading."""
    with pytest.raises(ToolArgumentError, match="pass it as replaces"):
        _add_rule(config, new_line=NEW_LINE)


@pytest.mark.parametrize("text, problem", [
    ("- **Low priority:** x\n", "exactly one"),
    (f"{HEADING}\n\n{HEADING}\n", "exactly one"),
    (f"{HEADING}\n\n## Later section\n", "must be the last"),
    (f"{HEADING}\n\n# Later title\n", "must be the last"),
])
def test_profile_with_unclear_pending_section_fails(config, text, problem):
    """Without a clear boundary, nothing is loaded or written."""
    _write_profile(config, text)

    with pytest.raises(ConfigError, match=problem):
        _add_rule(config)

    assert _profile(config) == text


def test_task_fails_when_pending_heading_is_missing(config, logger):
    """A task does not guess where the rules end."""
    _write_profile(config, _rules(_profile(config)))
    client = mock()

    with pytest.raises(ConfigError, match="exactly one"):
        run_task(config, client, logger, "triage")

    assert client.requests == []


def test_save_refuses_to_change_approved_rules(config):
    """The write itself protects the rules."""
    before = _profile(config)
    changed = before.replace(OLD_LINE, NEW_LINE)

    with pytest.raises(PermissionDeniedError, match="approved profile"):
        save_pending_change(config.memory_path, changed)

    assert _profile(config) == before


def test_gate_allows_profile_listed_in_policy(config, logger):
    """The real policy permits a proposal."""
    _check_proposal(_memory_gate(config, logger))


def test_gate_denies_profile_missing_from_policy(config, logger):
    """Without the policy entry, the profile cannot be written."""
    no_files = dataclasses.replace(config, allowed_write_files=())
    gate = _memory_gate(no_files, logger)

    with pytest.raises(PermissionDeniedError, match="not an allowed write"):
        _check_proposal(gate)


def test_gate_denies_other_file_in_memory_folder(config, logger):
    """Allowing the profile does not allow its whole folder."""
    writer = ToolSpec(
        name="write_other",
        description="Test tool aimed at another memory file.",
        input_schema=object_schema({}),
        handler=lambda args: None,
        access="write",
        write_dir="memory",
        write_target=lambda args: "memory/other.md",
    )
    gate = Gate(
        config, Registry([writer]), {"triage": {"write_other"}}, logger)

    with pytest.raises(PermissionDeniedError, match="not an allowed write"):
        gate.check("triage", "write_other", {})


def test_symlinked_profile_is_not_written(config, tmp_path):
    """A symlink cannot redirect the write."""
    outside = tmp_path / "outside.md"
    outside.write_text(_profile(config), encoding="utf-8")
    config.memory_path.unlink()
    config.memory_path.symlink_to(outside)
    before = outside.read_text(encoding="utf-8")

    with pytest.raises(PermissionDeniedError):
        _add_rule(config)

    assert outside.read_text(encoding="utf-8") == before


def test_proposal_tool_is_hidden_by_default(config, logger):
    """An agent cannot propose unless the person allows it."""
    client = mock(submit())

    run_task(config, client, logger, "triage")

    assert "propose_memory_update" not in [
        tool["name"] for tool in client.requests[0]["tools"]]


def test_flag_lets_agent_add_pending_proposal(config, logger):
    """With the flag, a call through the loop adds an entry."""
    proposal = {"new_line": ADDED_LINE, "reason": "Seen twice"}
    client = mock(
        reply(tool_use("propose_memory_update", proposal)), submit())

    run_task(config, client, logger, "triage", memory_proposals=True)

    assert f"+{ADDED_LINE}" in _pending(config)


def test_tool_list_cannot_enable_proposals_without_flag(config, logger):
    """Naming the tool is not enough to expose it."""
    with pytest.raises(ConfigError, match="only by the memory flag"):
        run_task(
            config, mock(), logger, "triage",
            exposed=("submit_result", "propose_memory_update"))
