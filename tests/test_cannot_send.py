"""No code path can send, delete or write to the calendar.

The source checks are allowlists. A new library, process, tool, write
site or request option fails here until a person has reviewed it. They
cannot prove that deliberately disguised code could not send.
"""

import types

import pytest

from evals import author_heldout
from evals.graders import tone
from src.harness import llm
from src.harness.context import TASK_TYPES
from src.orchestration.dispatch import DISPATCH_TOOLS
from src.tools.catalog import build_registry
from src.tools.fixtures import FixtureStore
from src.tools.result import load_contract, ResultSubmitter
from tests import source_checks
from tests.team import morning_team, ROLES

# Every tool that exists, and the folder each writing tool writes to.
TOOLS = {
    "get_email": None,
    "get_event": None,
    "list_emails": None,
    "list_events": None,
    "list_tasks": None,
    "propose_memory_update": "memory",
    "save_brief": "runs/briefs",
    "save_draft": "runs/drafts",
    "submit_result": None,
}
ROLE_TOOLS = {
    "triage": ("get_email", "list_emails", "submit_result"),
    "drafter": ("get_email", "save_draft", "submit_result"),
    "meeting_prep": (
        "get_email", "get_event", "list_emails", "list_events",
        "list_tasks", "save_brief", "submit_result"),
    "orchestrator": (
        "dispatch_brief", "dispatch_draft", "dispatch_triage",
        "submit_result"),
}
API_TOOL_KEYS = {"name", "description", "input_schema"}


def _violations(check):
    """Return what one check finds across the real source."""
    return [
        f"{path}: {problem}"
        for path, source in source_checks.project_sources()
        for problem in check(path, source)
    ]


def _registry(config):
    """Return the registry every worker is built from."""
    store = FixtureStore.load(config.fixtures_dir)
    submitter = ResultSubmitter(load_contract(config.root), ["e01"])
    return build_registry(config, store, "run-1", submitter)


@pytest.mark.parametrize(
    "check", source_checks.CHECKS, ids=lambda check: check.__name__)
def test_source_passes_check(check):
    """The real source stays inside every allowlist."""
    assert _violations(check) == []


def test_source_checks_read_the_whole_harness():
    """The checks above are not passing over an empty list."""
    paths = {path for path, _ in source_checks.project_sources()}

    assert {"src/cli.py", "src/drafts_cli.py", "src/harness/llm.py",
            "src/tools/drafts.py", "evals/run.py",
            "evals/graders/tone.py"} <= paths


def test_every_listed_file_change_still_exists():
    """A stale entry would let the same change come back unseen."""
    sources = dict(source_checks.project_sources())

    found = {
        path: source_checks.file_changes(sources[path])
        for path in source_checks.FILE_CHANGES}

    assert found == source_checks.FILE_CHANGES


@pytest.mark.parametrize("check, path, source", [
    ("check_imports", "src/tools/x.py", "import smtplib"),
    ("check_imports", "src/tools/x.py", "from email import message"),
    ("check_imports", "src/tools/x.py", "import asyncio"),
    ("check_imports", "src/tools/x.py", "import mailer_library"),
    ("check_imports", "src/tools/x.py", "import subprocess"),
    ("check_imports", "src/tools/x.py", "import os"),
    ("check_imports", "src/tools/x.py", "import anthropic"),
    ("check_imports", "src/harness/loop.py",
     "from subprocess import Popen"),
    ("check_imports", "src/harness/loop.py", "import subprocess as sp"),
    ("check_imports", "src/tools/x.py", "from . import mailer"),
    ("check_module_use", "src/tools/memory.py", "os.system('mail')"),
    ("check_module_use", "src/tools/memory.py", "run = os"),
    ("check_module_use", "src/tools/x.py", "sys.modules['smtplib']"),
    ("check_module_use", "src/tools/x.py", "yaml.unsafe_load(text)"),
    ("check_module_use", "src/harness/loop.py", "subprocess.Popen(x)"),
    ("check_dynamic_code", "src/tools/x.py", "exec(text)"),
    ("check_dynamic_code", "src/tools/x.py", "eval(text)"),
    ("check_dynamic_code", "src/tools/x.py", "__import__('smtplib')"),
    ("check_dynamic_code", "src/tools/x.py", "getattr(thing, name)"),
    ("check_dynamic_code", "src/tools/x.py", "fetch = getattr"),
    ("check_dynamic_code", "src/tools/x.py",
     "yaml.load(text, Loader=yaml.Loader)"),
    ("check_processes", "src/harness/loop.py",
     "subprocess.run(['curl', *args])"),
    ("check_processes", "src/harness/loop.py",
     "subprocess.run(['git', *args], shell=True)"),
    ("check_processes", "src/harness/loop.py",
     "subprocess.run('git push', shell=True)"),
    ("check_processes", "src/harness/loop.py", "git('push')"),
    ("check_processes", "src/tools/x.py",
     "subprocess.run(['git', *args])"),
    ("check_client", "src/harness/llm.py",
     "anthropic.Anthropic(api_key=k, base_url=other)"),
    ("check_client", "src/harness/llm.py",
     "anthropic.Anthropic(api_key=k)"),
    ("check_client", "src/harness/llm.py", "self._client.post(url)"),
    ("check_client", "src/harness/llm.py",
     "self._client.messages.batches(x)"),
    ("check_file_changes", "src/tools/x.py", "path.write_text('x')"),
    ("check_file_changes", "src/tools/x.py", "path.unlink()"),
    ("check_file_changes", "src/tools/x.py", "path.rename(other)"),
    ("check_file_changes", "src/tools/x.py", "path.replace(other)"),
    ("check_file_changes", "src/tools/x.py", "open(path, 'w')"),
    ("check_file_changes", "src/tools/x.py", "open(path, mode=how)"),
    ("check_file_changes", "src/tools/x.py", "path.open('a')"),
    ("check_file_changes", "src/tools/x.py", "shutil.rmtree(path)"),
    ("check_file_changes", "src/tools/drafts.py", "path.unlink()"),
    ("check_outbox", "src/tools/x.py", "DIR = 'runs/Outbox'"),
    ("check_outbox", "src/harness/loop.py", "from src import drafts_cli"),
    ("check_outbox", "src/cli.py", "import src.drafts_cli"),
    ("check_tool_sites", "src/tools/x.py", "ToolSpec(name='send')"),
    ("check_tool_sites", "src/harness/loop.py", "Registry([spec])"),
    ("check_imports", "evals/run.py", "import smtplib"),
    ("check_imports", "evals/run.py", "import subprocess"),
    ("check_processes", "evals/baseline.py",
     "subprocess.run(['curl', *args])"),
    ("check_processes", "evals/baseline.py", "_git(repo, 'push')"),
    ("check_processes", "evals/baseline.py", "_git(repo, command)"),
    ("check_processes", "evals/baseline.py",
     "subprocess.run([sys.executable, '-I', str(other), a, b])"),
    ("check_processes", "evals/baseline.py",
     "subprocess.run([sys.executable, '-c', str(DRIVER), a, b])"),
    ("check_processes", "evals/baseline.py",
     "subprocess.run([sys.executable, '-I', str(DRIVER), a, b], env=e)"),
    ("check_processes", "evals/baseline.py", "DRIVER = Path('/tmp/x.py')"),
    ("check_processes", "evals/baseline.py", "subprocess.Popen(argv)"),
    ("check_processes", "evals/run.py", "subprocess.run(['git', *args])"),
    ("check_file_changes", "evals/report.py", "path.write_text('x')"),
    ("check_heldout", "evals/orchestrated.py", "name = 'heldout.jsonl'"),
    ("check_heldout", "evals/graders/draft.py", "# the Held-out tasks"),
    ("check_heldout", "src/harness/loop.py", "from evals import taskset"),
    ("check_heldout", "scripts/check_run.py", "import evals.heldout"),
])
def test_check_detects_a_planted_violation(check, path, source):
    """Each check can actually fail."""
    assert getattr(source_checks, check)(path, source)


@pytest.mark.parametrize("check", source_checks.CHECKS,
                         ids=lambda check: check.__name__)
def test_check_accepts_harmless_code(check):
    """Ordinary reading and text handling is not reported."""
    source = (
        "import json\n"
        "with open(path) as handle:\n"
        "    text = handle.read().replace('a', 'b')\n")

    assert check("src/tools/x.py", source) == []


@pytest.mark.parametrize("action", [
    "send_email", "forward_email", "reply_email", "delete_email",
    "mark_read", "create_event", "modify_event",
])
def test_policy_forbids_every_outward_action(config, action):
    """The settings name each send, delete and calendar write."""
    assert action in config.forbidden_actions


def test_only_the_listed_tools_exist(config):
    """There is no tool to send, delete or write the calendar."""
    registry = _registry(config)

    found = {
        name: registry.get(name).write_dir for name in registry.names()}

    assert found == TOOLS


def test_only_the_listed_tools_can_write(config):
    """No read tool gains write access unnoticed."""
    registry = _registry(config)

    writers = {
        name for name in registry.names()
        if registry.get(name).access == "write"}

    assert writers == {
        name for name, folder in TOOLS.items() if folder is not None}


@pytest.mark.parametrize("task", TASK_TYPES.values(), ids=lambda t: t.name)
def test_each_worker_has_only_its_listed_tools(task):
    """A role cannot be given another tool unnoticed."""
    assert tuple(sorted(task.tools)) == ROLE_TOOLS[task.role]


def test_orchestrator_dispatches_only():
    """The orchestrator's tools are the three dispatches."""
    exposed = tuple(sorted((*DISPATCH_TOOLS, "submit_result")))

    assert exposed == ROLE_TOOLS["orchestrator"]


@pytest.mark.parametrize("role", ROLES)
def test_no_server_tool_is_sent_to_the_api(config, logger, role):
    """A typed tool would run on the provider's side and reach out."""
    team = morning_team()

    team.run(config, logger)

    for request in team.requests(role):
        assert {tool["name"] for tool in request["tools"]} == set(
            ROLE_TOOLS[role])
        assert all(set(tool) == API_TOOL_KEYS for tool in request["tools"])


@pytest.mark.parametrize(
    "tool", [tone.TOOL, author_heldout.TOOL], ids=lambda t: t["name"])
def test_evaluation_tools_are_plain_client_tools(tool):
    """The grader and task writer send no server tool either."""
    assert set(tool) == API_TOOL_KEYS


def test_client_goes_only_to_the_anthropic_api_with_fixed_options(
        config, monkeypatch):
    """No connector, server option or other address is requested."""
    created = {}

    class _Message:
        content = []
        stop_reason = "end_turn"
        usage = types.SimpleNamespace(model_dump=lambda **kwargs: {})

    class _Anthropic:
        def __init__(self, **kwargs):
            created["client"] = kwargs
            self.messages = types.SimpleNamespace(create=self._create)

        def _create(self, **kwargs):
            created["request"] = kwargs
            return _Message()

    monkeypatch.setattr(llm.anthropic, "Anthropic", _Anthropic)

    messages = [{"role": "user", "content": "hello"}]
    tools = [{"name": "a", "description": "b", "input_schema": {}}]

    llm.AnthropicClient("key", config).create("system", messages, tools)

    assert created["client"] == {
        "api_key": "key", "base_url": "https://api.anthropic.com"}
    assert set(created["request"]) == {
        "model", "max_tokens", "output_config", "system", "messages",
        "tools"}
    assert set(created["request"]["output_config"]) == {"effort"}
    # Nothing is added to or changed in what the harness passed.
    assert created["request"]["system"] == "system"
    assert created["request"]["messages"] == messages
    assert created["request"]["tools"] == tools
