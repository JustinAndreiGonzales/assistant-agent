"""All tools. There is no send, delete or calendar-write tool."""

from src.tools.briefs import brief_tools
from src.tools.calendar import calendar_tools
from src.tools.drafts import draft_tools
from src.tools.emails import email_tools
from src.tools.memory import memory_tools
from src.tools.registry import Registry
from src.tools.tasks import task_tools


def build_registry(config, store, run_id, submitter):
    """Return a registry holding every tool that exists."""
    return Registry([
        *email_tools(store),
        *calendar_tools(store),
        *task_tools(store),
        *draft_tools(config, store, run_id),
        *brief_tools(config, store, run_id),
        *memory_tools(config),
        submitter.tool_spec(),
    ])
