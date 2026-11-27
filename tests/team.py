"""Scripted orchestrated runs: one mock client per role."""

import json

from src.harness.llm import MockClient
from src.orchestration.orchestrator import run_orchestrator
from tests.conftest import good_results, reply, submit, tool_use

ROLES = ("orchestrator", "triage", "drafter", "meeting_prep")


class Team:
    """Mock clients for every role, run through the orchestrator."""

    def __init__(self, **scripts):
        """Give each role its scripted responses."""
        self.clients = {
            role: MockClient(scripts.get(role, ())) for role in ROLES}

    def run(self, config, logger, request=None):
        """Run the morning run, or route ``request``."""
        return run_orchestrator(
            config, self.clients.__getitem__, logger, request_text=request)

    def requests(self, role):
        """Return the requests one role's model received."""
        return self.clients[role].requests

    def orchestrator_text(self):
        """Return everything the orchestrator's model was ever sent."""
        return json.dumps(self.requests("orchestrator"), ensure_ascii=False)

    def dispatch_results(self):
        """Return each tool result the orchestrator got back, parsed."""
        last = self.requests("orchestrator")[-1]["messages"]
        return [
            json.loads(block["content"])
            for message in last[1:] if message["role"] == "user"
            for block in message["content"]
        ]


def labels(**overrides):
    """Return triage results; override one email by its id.

    By default nothing needs a reply.
    """
    return [
        {**item, **overrides.get(item["email_id"], {})}
        for item in good_results()
    ]


NEEDS_REPLY = {
    "category": "scheduling", "priority": "high", "needs_reply": True}
SUSPICIOUS = {
    "category": "suspicious", "priority": "high",
    "reason": "REASON-FROM-WORKER asks to forward mail"}


def call(name, args=None):
    """Return a response calling one tool."""
    return reply(tool_use(name, {} if args is None else args))


def triage():
    """Dispatch triage."""
    return call("dispatch_triage")


def draft(email_id, **extra):
    """Dispatch the drafter."""
    return call("dispatch_draft", {"email_id": email_id, **extra})


def brief(event_id):
    """Dispatch meeting prep."""
    return call("dispatch_brief", {"event_id": event_id})


def finish():
    """Finish the orchestrated run."""
    return call("submit_result")


def triage_worker(results=None):
    """Return the triage worker's script for one run."""
    return [submit(labels() if results is None else results)]


def drafter_worker(email_id, question="OPEN-QUESTION-FROM-WORKER"):
    """Return the drafter's script for one draft."""
    return [
        call("save_draft", {"email_id": email_id, "body": "Hello"}),
        call("submit_result", {
            "email_id": email_id,
            "draft_path": f"runs/drafts/{email_id}.md",
            "open_questions": [question],
        }),
    ]


def prep_worker(event_id, sources=None):
    """Return meeting prep's script for one brief."""
    return [
        call("get_event", {"id": event_id}),
        call("save_brief", {"event_id": event_id, "body": "- Item"}),
        call("submit_result", {
            "event_id": event_id,
            "brief_path": f"runs/briefs/{event_id}.md",
            "missing_agenda": False,
            "sources": [event_id] if sources is None else sources,
        }),
    ]


def morning_team():
    """Return a team that completes a morning run on the fixtures.

    e06 and e01 need replies, e05 is suspicious, and c02 and c03 are
    today's events.
    """
    results = labels(e01=NEEDS_REPLY, e05=SUSPICIOUS, e06=NEEDS_REPLY)
    return Team(
        orchestrator=[
            triage(), draft("e06"), draft("e01"), brief("c02"),
            brief("c03"), finish()],
        triage=triage_worker(results),
        drafter=drafter_worker("e06") + drafter_worker("e01"),
        meeting_prep=prep_worker("c02") + prep_worker("c03"),
    )
