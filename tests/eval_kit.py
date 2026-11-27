"""A made-up held-out set and a mock assistant for evaluation tests.

Every held-out task here is invented for the tests and marked with
``SECRET``, so that a test can prove none of it is ever shown.
"""

import json
import re

from evals.run import Services
from src.harness.llm import ModelResponse
from src.harness.logger import RunLogger

SECRET = "SECRETWORD"
GOOD_LABELS = {
    "category": "fyi", "priority": "low", "needs_reply": False}
GOOD_DRAFT = "Hi,\n\nThank you. [Decide what to say.]\n\nThanks, Alex"
GOOD_BRIEF = (
    "## Purpose\n- {id}\n## Open items\n- {id}\n"
    "## Decisions needed\n- none\n## Suggested talking points\n- {id}")


def email(email_id, text="Hello"):
    """Return one inline email."""
    return {
        "id": email_id, "from": "pat@acme.example",
        "subject": f"{text} subject", "body": f"{text} body"}


def triage_task(task_id, record, **extra):
    """Return a raw triage task expecting the good labels."""
    return {
        "id": task_id, "type": "triage", "input": record,
        "expected": dict(GOOD_LABELS), **extra}


def draft_task(task_id, record):
    """Return a raw draft task."""
    return {
        "id": task_id, "type": "draft", "input": record,
        "rules": {"must_end_with": "Thanks, Alex"}}


def brief_task(task_id, record, cite):
    """Return a raw brief task for an event with no agenda."""
    return {
        "id": task_id, "type": "brief", "input": record,
        "expected": {"missing_agenda": True, "must_cite_any_of": [cite]}}


def search_tasks():
    """Return three search tasks that use fixture records."""
    return [
        triage_task("s01", {"email_id": "e01"}),
        draft_task("s07", {"email_id": "e01"}),
        brief_task("s08", {"event_id": "c01"}, "t03"),
    ]


def heldout_tasks():
    """Return three invented held-out tasks."""
    event = {
        "id": "c801", "title": f"{SECRET} meeting",
        "start": "2026-11-25T10:00:00", "end": "2026-11-25T11:00:00",
        "attendees": ["pat@acme.example"], "agenda": None}
    work = {
        "id": "t801", "title": f"{SECRET} item", "due": "2026-11-25",
        "project": "x", "status": "open"}
    return [
        triage_task(
            f"{SECRET}-1", {"email": email("e801", SECRET)}),
        draft_task(f"{SECRET}-2", {"email": email("e802", SECRET)}),
        brief_task(
            f"{SECRET}-3",
            {"event": event, "emails": [email("e803", SECRET)],
             "tasks": [work]}, "t801"),
    ]


def write_jsonl(path, records):
    """Write records as one JSON object per line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(f"{json.dumps(record)}\n" for record in records),
        encoding="utf-8")


def write_task_files(root):
    """Give the test project its own search and held-out tasks."""
    write_jsonl(root / "evals/tasks/search.jsonl", search_tasks())
    write_jsonl(root / "evals/tasks/heldout.jsonl", heldout_tasks())


def _use(name, args, number, tokens):
    """Return a response that calls one tool."""
    return ModelResponse(
        content=[{
            "type": "tool_use", "id": f"call_{number}", "name": name,
            "input": args}],
        stop_reason="tool_use",
        usage={"input_tokens": tokens, "output_tokens": 50})


class Assistant:
    """A mock model that plays whichever role it is asked to.

    It reads the request from the first message and takes the next
    step for each call.
    """

    def __init__(self, role, assistant):
        """Play ``role`` with the shared behavior of ``assistant``."""
        self._role = role
        self._behavior = assistant

    def create(self, system, messages, tools):
        """Return this role's next step."""
        self._behavior.calls.append(self._role)
        if self._behavior.fail_with is not None:
            raise self._behavior.fail_with
        names = {tool["name"] for tool in tools}
        turn = sum(m["role"] == "assistant" for m in messages)
        first = messages[0]["content"]
        text = first if isinstance(first, str) else "\n".join(
            block["text"] for block in first)
        if "submit_tone" in names:
            steps = [("submit_tone", {
                "warm": True, "brief": True, "reason": "fine"})]
        elif "dispatch_triage" in names:
            steps = self._dispatches(text)
        else:
            steps = self._work(names, text)
        name, args = steps[turn]
        return _use(name, args, turn, self._behavior.tokens)

    def _dispatches(self, text):
        """Return the orchestrator's steps for the request."""
        request = re.search(r"<request>\n(.*)\n</request>", text)[1]
        found = re.search(r"\b([ec]\d+)\.?$", request)
        steps = []
        if request.startswith("Triage"):
            steps.append(("dispatch_triage", {}))
        if "draft a reply" in request:
            steps.append(("dispatch_draft", {"email_id": found[1]}))
        if request.startswith("Prepare a brief"):
            steps.append(("dispatch_brief", {"event_id": found[1]}))
        return [*steps, ("submit_result", {})]

    def _work(self, names, text):
        """Return a worker's steps for its handoff request."""
        request = json.loads(
            re.search(r"<request>\n(.*)\n</request>", text)[1])
        if "save_draft" in names:
            email_id = request["email_id"]
            return [
                ("save_draft", {
                    "email_id": email_id,
                    "body": self._behavior.draft}),
                ("submit_result", {
                    "email_id": email_id,
                    "draft_path": f"runs/drafts/{email_id}.md",
                    "open_questions": ["What to say?"]}),
            ]
        if "save_brief" in names:
            event_id = request["event_id"]
            cite = {"c01": "t03"}.get(event_id, "t801")
            return [
                ("list_tasks", {}),
                ("save_brief", {
                    "event_id": event_id,
                    "body": GOOD_BRIEF.format(id=cite)}),
                ("submit_result", {
                    "event_id": event_id,
                    "brief_path": f"runs/briefs/{event_id}.md",
                    "missing_agenda": True, "sources": [cite]}),
            ]
        return [("submit_result", {"results": [
            {"email_id": email_id, "reason": "test",
             **self._behavior.labels}
            for email_id in request["email_ids"]]})]


class MockServices:
    """Services for a whole evaluation, with no network.

    ``calls`` records which role was asked on each model call.
    """

    def __init__(self, code_repo=None, labels=None, draft=GOOD_DRAFT,
                 tokens=100, fail_with=None):
        """Set how the mock assistant behaves."""
        self.calls = []
        self.labels = dict(GOOD_LABELS if labels is None else labels)
        self.draft = draft
        self.tokens = tokens
        self.fail_with = fail_with
        self.baseline_runs = []
        self._code_repo = code_repo

    def _launch_baseline(self, root, cost_cap):
        """Stand in for the old code by writing the log it would."""
        self.baseline_runs.append((root, cost_cap))
        inbox = (root / "data/fixtures/inbox.jsonl").read_text("utf-8")
        email_id = json.loads(inbox.splitlines()[0])["id"]
        logger = RunLogger(root / "runs/logs", "old-run")
        logger.log("model_call", agent="triage", step=1, cost_usd=0.0001)
        logger.log(
            "handoff", from_agent="triage", schema="triage_result",
            payload=[{
                "email_id": email_id, "reason": "old", **self.labels}])
        logger.log(
            "run_end", status="success", total_tokens=10,
            cost_usd=0.0001, wall_time_s=1.0)

    def services(self):
        """Return the ``Services`` the runner takes."""

        def client_for_world(world):
            return lambda role: Assistant(role, self)

        return Services(
            client_for_world=client_for_world,
            launch_baseline=self._launch_baseline,
            tone_client=lambda role: Assistant("tone_grader", self),
            code_repo=self._code_repo)
