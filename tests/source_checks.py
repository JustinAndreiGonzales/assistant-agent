"""Allowlist checks over the source code, used to prove nothing sends.

Each check takes a project-relative path and its source text and returns
what is not allowed. Anything new fails until a person adds it here.
"""

import ast
import re

from src.harness.config import PROJECT_ROOT

SOURCE_DIRS = ("src", "scripts", "evals")

# Modules any file may import. None of them can open a connection or
# start a process.
_ANY_FILE_IMPORTS = frozenset({
    "argparse", "collections", "collections.abc", "copy", "dataclasses",
    "datetime", "dotenv", "hashlib", "html", "json", "jsonschema",
    "pathlib", "platform", "re", "referencing", "secrets", "statistics",
    "sys", "tempfile", "time", "typing", "unicodedata", "yaml",
})
# Modules that can send, run or delete: who may import each.
_LIMITED_IMPORTS = {
    "anthropic": {"src/harness/llm.py", "src/harness/loop.py"},
    "os": {"src/tools/memory.py"},
    "shutil": {
        "evals/baseline.py", "scripts/check_injection.py",
        "src/tools/memory.py"},
    "subprocess": {"evals/baseline.py", "src/harness/loop.py"},
}
# The only attributes of these modules that may be used, per file.
_ANY = "*"
_ATTRIBUTES = {
    "anthropic": {
        "src/harness/llm.py": {"Anthropic", "AnthropicError"},
        "src/harness/loop.py": {"__version__"},
    },
    "os": {"src/tools/memory.py": {"fdopen", "path", "remove", "replace"}},
    "shutil": {
        "evals/baseline.py": {"copytree"},
        "src/tools/memory.py": {"copymode"},
        "scripts/check_injection.py": {"copy", "copytree"},
    },
    "subprocess": {
        "evals/baseline.py": {"CalledProcessError", "run"},
        "src/harness/loop.py": {"CalledProcessError", "run"},
    },
    "platform": {_ANY: {"python_version"}},
    "sys": {
        _ANY: {"argv", "exit", "stderr", "stdin", "stdout"},
        # The baseline starts the old code with this interpreter, and
        # its driver puts the old code on the import path.
        "evals/baseline.py": {"executable"},
        "evals/baseline_driver.py": {"argv", "exit", "path", "stdin"},
    },
    "tempfile": {_ANY: {"mkstemp"}},
    "yaml": {_ANY: {"SafeLoader", "YAMLError", "load", "safe_dump"}},
}
_BANNED_NAMES = frozenset({
    "__builtins__", "__import__", "compile", "eval", "exec", "globals",
    "locals", "vars",
})
_GIT_COMMANDS = {("rev-parse", "HEAD"), ("status", "--porcelain")}
_GIT_FILE = "src/harness/loop.py"
# The M1 baseline: read-only git commands and one driver script.
_BASELINE_FILE = "evals/baseline.py"
_BASELINE_GIT_COMMANDS = {"rev-parse", "ls-tree", "show"}
_DRIVER_NAME = "DRIVER"
_CLIENT_FILE = "src/harness/llm.py"
# Every place that writes, moves or deletes files, and how.
FILE_CHANGES = {
    "evals/archive.py": {"mkdir", "write_bytes", "write_text"},
    "evals/author_heldout.py": {"open"},
    "evals/baseline.py": {"mkdir", "shutil.copytree", "write_bytes"},
    "evals/run.py": {"mkdir", "open", "write_text"},
    "evals/spend.py": {"mkdir", "open"},
    "evals/tone_check.py": {"write_text"},
    "evals/world.py": {"write_text"},
    "scripts/check_injection.py": {
        "mkdir", "shutil.copy", "shutil.copytree", "write_text"},
    "src/drafts_cli.py": {"mkdir", "open", "unlink"},
    "src/harness/logger.py": {"mkdir", "open"},
    "src/orchestration/orchestrator.py": {"write_text"},
    "src/tools/drafts.py": {"mkdir", "write_text"},
    "src/tools/memory.py": {
        "os.fdopen", "os.remove", "os.replace", "shutil.copymode"},
}
_PATH_CHANGES = frozenset({
    "chmod", "hardlink_to", "mkdir", "rename", "rmdir", "symlink_to",
    "touch", "unlink", "write_bytes", "write_text",
})
_MODULE_CHANGES = {
    "os": {"fdopen", "remove", "replace"},
    "shutil": {"copy", "copymode", "copytree", "move", "rmtree"},
}
# Who may name the outbox, and who may name the approval command.
_OUTBOX_FILES = {
    "scripts/check_injection.py", "src/drafts_cli.py",
    "src/harness/config.py",
}
_APPROVAL_MODULE = "drafts_cli"
_APPROVAL_FILE = "src/drafts_cli.py"
# Who may refer to the held-out tasks.
_HELDOUT_FILES = {
    "evals/author_heldout.py", "evals/check_format.py",
    "evals/heldout.py", "evals/report.py", "evals/run.py",
    "evals/taskset.py",
    # Its docstring says that the harness never reads the path.
    "src/harness/config.py",
}
_HELDOUT_WORD = re.compile(r"held.?out", re.IGNORECASE)
# Where tools may be defined and gathered.
_TOOL_FILES = {
    "ToolSpec": {
        "src/orchestration/dispatch.py", "src/tools/briefs.py",
        "src/tools/calendar.py", "src/tools/drafts.py",
        "src/tools/emails.py", "src/tools/memory.py",
        "src/tools/result.py", "src/tools/tasks.py",
    },
    "Registry": {
        "src/orchestration/orchestrator.py", "src/tools/catalog.py",
        # The schema registry used to validate handoffs.
        "src/tools/result.py",
    },
}


def project_sources():
    """Yield ``(relative path, source)`` for every agent source file."""
    for folder in SOURCE_DIRS:
        for path in sorted((PROJECT_ROOT / folder).rglob("*.py")):
            yield (
                path.relative_to(PROJECT_ROOT).as_posix(),
                path.read_text(encoding="utf-8"))


def _nodes(source, kind):
    """Yield every node of one type."""
    return (n for n in ast.walk(ast.parse(source)) if isinstance(n, kind))


def _import_allowed(path, module):
    """Return whether ``path`` may import ``module``."""
    ours = ("src", "scripts", "evals")
    if module in ours or module.startswith(("src.", "scripts.", "evals.")):
        return True
    if module in _LIMITED_IMPORTS:
        return path in _LIMITED_IMPORTS[module]
    return module in _ANY_FILE_IMPORTS


def check_imports(path, source):
    """Report modules that are not on the list for this file."""
    found = []
    for node in _nodes(source, ast.Import):
        for alias in node.names:
            if not _import_allowed(path, alias.name):
                found.append(f"imports {alias.name}")
            if alias.asname and alias.name in _ATTRIBUTES:
                found.append(f"renames {alias.name}")
    for node in _nodes(source, ast.ImportFrom):
        if node.level:
            found.append("uses a relative import")
        elif not _import_allowed(path, node.module):
            found.append(f"imports {node.module}")
        elif node.module in _ATTRIBUTES:
            # "from os import system" would skip the attribute list.
            found.append(f"imports names from {node.module}")
    return found


def check_module_use(path, source):
    """Report module attributes off the list, or a module passed on."""
    found = []
    used_as_attribute = set()
    for node in _nodes(source, ast.Attribute):
        if not isinstance(node.value, ast.Name):
            continue
        module = node.value.id
        if module not in _ATTRIBUTES:
            continue
        used_as_attribute.add((node.value.lineno, node.value.col_offset))
        per_file = _ATTRIBUTES[module]
        if node.attr not in per_file.get(path, per_file.get(_ANY, set())):
            found.append(f"uses {module}.{node.attr}")
    for node in _nodes(source, ast.Name):
        position = (node.lineno, node.col_offset)
        if node.id in _ATTRIBUTES and position not in used_as_attribute:
            found.append(f"passes the {node.id} module around")
    return found


def check_dynamic_code(path, source):
    """Report ways of running code that these checks cannot read."""
    found = [
        f"uses {node.id}" for node in _nodes(source, ast.Name)
        if node.id in _BANNED_NAMES
    ]
    literal_calls = set()
    for node in _nodes(source, ast.Call):
        if (
            isinstance(node.func, ast.Name) and node.func.id == "getattr"
            and len(node.args) > 1
            and isinstance(node.args[1], ast.Constant)
        ):
            literal_calls.add(
                (node.func.lineno, node.func.col_offset))
    found.extend(
        "uses getattr without a literal name"
        for node in _nodes(source, ast.Name)
        if node.id == "getattr"
        and (node.lineno, node.col_offset) not in literal_calls)
    for node in _nodes(source, ast.Call):
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "load"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "yaml"
        ):
            loaders = [
                getattr(word.value, "id", None) for word in node.keywords
                if word.arg == "Loader"]
            if loaders != ["UniqueKeyLoader"]:
                found.append("loads YAML without the safe loader")
    return found


def _is_git_argv(node):
    """Return whether a node is the list ``["git", *args]``."""
    return (
        isinstance(node, ast.List) and len(node.elts) == 2
        and isinstance(node.elts[0], ast.Constant)
        and node.elts[0].value == "git"
        and isinstance(node.elts[1], ast.Starred)
    )


def _is_driver_argv(node):
    """Return whether a node starts this Python on the driver only."""
    if not isinstance(node, ast.List) or len(node.elts) != 5:
        return False
    python, flag, script = node.elts[:3]
    return (
        isinstance(python, ast.Attribute) and python.attr == "executable"
        and getattr(python.value, "id", None) == "sys"
        and getattr(flag, "value", None) == "-I"
        and isinstance(script, ast.Call)
        and getattr(script.func, "id", None) == "str"
        and len(script.args) == 1
        and getattr(script.args[0], "id", None) == _DRIVER_NAME
    )


def _process_allowed(path, node):
    """Return whether one ``subprocess`` call is on the list."""
    if node.func.attr != "run" or len(node.args) != 1:
        return False
    keywords = {word.arg for word in node.keywords}
    plain = {"cwd", "capture_output", "text", "check"}
    if path == _GIT_FILE:
        return _is_git_argv(node.args[0]) and keywords <= plain
    if path != _BASELINE_FILE:
        return False
    if _is_git_argv(node.args[0]):
        return keywords <= plain
    return _is_driver_argv(node.args[0]) and keywords <= plain | {"input"}


def check_processes(path, source):
    """Report any process other than the listed ones."""
    found = []
    for node in _nodes(source, ast.Call):
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == "subprocess"
        ):
            if not _process_allowed(path, node):
                found.append("starts a process that is not allowed")
        elif (
            path == _GIT_FILE and isinstance(func, ast.Name)
            and func.id == "git"
        ):
            command = tuple(
                getattr(arg, "value", None) for arg in node.args)
            if command not in _GIT_COMMANDS:
                found.append(f"runs git {command}")
        elif (
            path == _BASELINE_FILE and isinstance(func, ast.Name)
            and func.id == "_git"
        ):
            command = getattr(
                node.args[1] if len(node.args) > 1 else None,
                "value", None)
            if command not in _BASELINE_GIT_COMMANDS:
                found.append(f"runs git {command}")
    if path == _BASELINE_FILE:
        found.extend(_driver_problems(source))
    return found


def _driver_problems(source):
    """Report a driver constant that names any other script."""
    wanted = ast.dump(ast.parse(
        'Path(__file__).with_name("baseline_driver.py")', mode="eval").body)
    return [
        "points DRIVER at another script"
        for node in _nodes(source, ast.Assign)
        if any(getattr(t, "id", None) == _DRIVER_NAME for t in node.targets)
        and ast.dump(node.value) != wanted
    ]


def check_client(path, source):
    """Report another way to reach the network through the SDK."""
    found = []
    if path != _CLIENT_FILE:
        return found
    for node in _nodes(source, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "Anthropic":
            words = {word.arg: word.value for word in node.keywords}
            if (
                node.args or set(words) != {"api_key", "base_url"}
                or getattr(words["base_url"], "id", None) != "API_BASE_URL"
            ):
                found.append("builds the client another way")
    for node in _nodes(source, ast.Attribute):
        inner = node.value
        if (
            isinstance(inner, ast.Attribute) and inner.attr == "_client"
            and node.attr != "messages"
        ):
            found.append(f"uses the client's {node.attr}")
        if (
            isinstance(inner, ast.Attribute) and inner.attr == "messages"
            and getattr(inner.value, "attr", None) == "_client"
            and node.attr != "create"
        ):
            found.append(f"calls messages.{node.attr}")
    return found


def _open_mode(node):
    """Return the mode of an ``open`` call, ``None`` if not literal."""
    modes = [word.value for word in node.keywords if word.arg == "mode"]
    modes += node.args[1:2]
    if not modes:
        return "r"
    return getattr(modes[0], "value", None)


def file_changes(source):
    """Return the kinds of file change found in ``source``."""
    kinds = set()
    for node in _nodes(source, ast.Call):
        func = node.func
        if isinstance(func, ast.Name) and func.id == "open":
            mode = _open_mode(node)
            if mode is None or set(mode) & set("wax+"):
                kinds.add("open")
        if not isinstance(func, ast.Attribute):
            continue
        module = getattr(func.value, "id", None)
        if module in _MODULE_CHANGES:
            if func.attr in _MODULE_CHANGES[module]:
                kinds.add(f"{module}.{func.attr}")
        elif func.attr in _PATH_CHANGES or func.attr == "open":
            kinds.add(func.attr)
        elif (
            # str.replace takes two values; Path.replace takes one.
            func.attr == "replace" and len(node.args) == 1
            and not node.keywords
        ):
            kinds.add("replace")
    return kinds


def check_file_changes(path, source):
    """Report a file change from a place not listed for it."""
    extra = file_changes(source) - FILE_CHANGES.get(path, set())
    return [f"changes files with {kind}" for kind in sorted(extra)]


def check_outbox(path, source):
    """Report a mention of the outbox or of the approval command."""
    found = []
    if path not in _OUTBOX_FILES:
        lowered = source.lower()
        found.extend(
            f"refers to {word}" for word in ("outbox", "rejected_dir")
            if word in lowered)
    if path != _APPROVAL_FILE and _APPROVAL_MODULE in source:
        found.append("refers to the approval command")
    return found


def check_heldout(path, source):
    """Report held-out access, or agent code reaching the evals."""
    found = []
    if path not in _HELDOUT_FILES and _HELDOUT_WORD.search(source):
        found.append("refers to the held-out tasks")
    if path.startswith(("src/", "scripts/")):
        modules = [
            alias.name for node in _nodes(source, ast.Import)
            for alias in node.names]
        modules += [
            node.module or "" for node in _nodes(source, ast.ImportFrom)]
        if any(m == "evals" or m.startswith("evals.") for m in modules):
            found.append("imports the evals")
    return found


def check_tool_sites(path, source):
    """Report a tool defined or registered somewhere new."""
    found = []
    for node in _nodes(source, ast.Call):
        name = getattr(
            node.func, "id", getattr(node.func, "attr", None))
        if name in _TOOL_FILES and path not in _TOOL_FILES[name]:
            found.append(f"builds a {name}")
    return found


CHECKS = (
    check_imports, check_module_use, check_dynamic_code, check_processes,
    check_client, check_file_changes, check_outbox, check_tool_sites,
    check_heldout,
)
