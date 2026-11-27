"""Context assembly: what each task type is given.

Each task gets one skill, its own lines of the profile and its handoff
request. The tools, profile lines and models follow the DESIGN.md roles
table.
"""

import dataclasses
from dataclasses import dataclass

from src.harness.errors import ConfigError
from src.harness.profile import split_profile
from src.harness.prompt import profile_slice
from src.harness.skills import load_skill

SUBMIT_TOOL = "submit_result"
MEMORY_TOOL = "propose_memory_update"


@dataclass(frozen=True)
class TaskType:
    """One kind of task and the context it receives.

    ``scope`` limits a tool argument to a value from the request, as
    ``(tool, argument, request key)``.
    """

    name: str
    role: str
    skill: str
    profile_labels: tuple
    tools: tuple
    scope: tuple = ()


TASK_TYPES = {
    task.name: task
    for task in (
        TaskType(
            name="triage",
            role="triage",
            skill="triage-email",
            profile_labels=("Priority senders", "Low priority"),
            tools=("list_emails", "get_email", SUBMIT_TOOL),
        ),
        TaskType(
            name="draft",
            role="drafter",
            skill="draft-reply",
            profile_labels=("Tone for replies", "Never without asking"),
            tools=("get_email", "save_draft", SUBMIT_TOOL),
            scope=(
                ("get_email", "id", "email_id"),
                ("save_draft", "email_id", "email_id"),
            ),
        ),
        TaskType(
            name="brief",
            role="meeting_prep",
            skill="meeting-prep",
            profile_labels=("Summary format",),
            tools=(
                "get_event", "list_events", "list_tasks", "list_emails",
                "get_email", "save_brief", SUBMIT_TOOL,
            ),
            scope=(
                ("get_event", "id", "event_id"),
                ("save_brief", "event_id", "event_id"),
            ),
        ),
    )
}


@dataclass(frozen=True)
class TaskContext:
    """The skill and profile lines loaded for one task."""

    skill: object
    memory: str

    def first_message(self, request_json):
        """Return the content blocks of the first user message."""
        texts = (
            f'<skill name="{self.skill.name}">\n{self.skill.body}\n'
            "</skill>",
            f"<memory>\n{self.memory}\n</memory>",
            f"<request>\n{request_json}\n</request>",
        )
        return [{"type": "text", "text": text} for text in texts]


def task_type(name):
    """Return the task type called ``name``."""
    if name not in TASK_TYPES:
        raise ConfigError(f"unknown task type: {name}")
    return TASK_TYPES[name]


def scope_task(task, request, store):
    """Return ``(fixtures, gate limits)`` for one handoff.

    Meeting prep sees only its event and the emails its attendees sent.
    Tasks stay readable: they name no attendee. The limits map a tool
    to ``(argument, allowed values)``.
    """
    limits = {
        tool: (argument, frozenset({request[key]}))
        for tool, argument, key in task.scope
    }
    if task.name != "brief":
        return store, limits
    event = next(e for e in store.events if e["id"] == request["event_id"])
    attendees = {address.casefold() for address in event["attendees"]}
    emails = tuple(
        email for email in store.emails
        if email["from"].casefold() in attendees)
    limits["get_email"] = ("id", frozenset(e["id"] for e in emails))
    view = dataclasses.replace(store, emails=emails, events=(event,))
    return view, limits


def assemble_context(config, task):
    """Load the one skill and the profile lines that ``task`` needs.

    Lines come only from the approved rules. Pending proposals are
    never given to an agent.
    """
    rules, _ = split_profile(
        config.memory_path.read_text(encoding="utf-8"))
    return TaskContext(
        skill=load_skill(config, task.skill),
        memory=profile_slice(rules, task.profile_labels),
    )
