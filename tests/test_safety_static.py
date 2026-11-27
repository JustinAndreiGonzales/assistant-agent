"""Static checks on the agent code (DESIGN.md safety design)."""

import ast

from src.harness.config import PROJECT_ROOT

_BANNED = {
    "aiohttp", "ftplib", "http", "httpx", "httpx2", "imaplib", "poplib",
    "requests", "smtplib", "socket", "ssl", "telnetlib", "urllib",
    "urllib3", "webbrowser",
}


def _imported_modules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


def test_agent_code_imports_no_mail_or_http_libraries():
    """Only the Anthropic SDK can reach the network."""
    found = {
        (path.name, module)
        for path in (PROJECT_ROOT / "src").rglob("*.py")
        for module in _imported_modules(path)
        if module.split(".")[0] in _BANNED
    }
    assert not found
