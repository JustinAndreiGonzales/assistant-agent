"""The orchestrator's tools: dispatch a worker and report back.

The rules here are enforced in code. The orchestrator gets back only
ids, labels, flags, paths and counts, never text a worker model wrote.
"""

import datetime

from src.harness.budget import Budget
from src.harness.errors import (
    HarnessError,
    ModelRefusalError,
    NoResultSubmittedError,
    OutputTruncatedError,
    PermissionDeniedError,
    ResultValidationError,
    StepLimitExceededError,
    ToolArgumentError,
)
from src.harness.loop import run_worker
from src.tools.registry import ToolSpec, object_schema
from src.tools.result import Submitter, validate_handoff

ORCHESTRATOR = "orchestrator"
MORNING = "morning"
ASK = "ask"
DISPATCH_TOOLS = ("dispatch_triage", "dispatch_draft", "dispatch_brief")
# A worker failing this way is reported to the person; the run goes on.
# Budget and model API errors are not listed, so they end the run.
ESCALATABLE = (
    ModelRefusalError,
    NoResultSubmittedError,
    OutputTruncatedError,
    ResultValidationError,
    StepLimitExceededError,
)
_PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def rank_candidates(results, emails):
    """Return the ids eligible for a draft, most pressing first.

    Eligible means a reply is needed and the email is not suspicious.
    Higher priority comes first, then the older email.
    """
    received = {email["id"]: email["received"] for email in emails}
    eligible = [
        item for item in results
        if item["needs_reply"] and item["category"] != "suspicious"
    ]
    eligible.sort(key=lambda item: (
        _PRIORITY_ORDER[item["priority"]], received[item["email_id"]],
        item["email_id"]))
    return [item["email_id"] for item in eligible]


def _start_day(event):
    """Return the date an event starts."""
    return datetime.datetime.fromisoformat(event["start"]).date()


def morning_events(events, today):
    """Return today's and tomorrow's events, earliest first."""
    first = datetime.date.fromisoformat(today)
    days = {first, first + datetime.timedelta(days=1)}
    return sorted(
        (event for event in events if _start_day(event) in days),
        key=lambda event: (event["start"], event["id"]))


class Dispatcher:
    """Dispatch workers for one orchestrated run and track outcomes."""

    def __init__(self, config, client_for, logger, ledger, contract,
                 store, mode):
        """Prepare a run in ``mode``, either morning or ask.

        ``client_for`` returns a model client for a role name.
        """
        self.config = config
        self._client_for = client_for
        self._logger = logger
        self.ledger = ledger
        self._contract = contract
        self.store = store
        self.mode = mode
        # The result of each triage, draft and brief that succeeded.
        self.triage = None
        self.triage_attempted = False
        self.drafts = {}
        self.briefs = {}
        self.escalations = []
        self.agent_totals = []
        self._draft_attempts = set()
        self._brief_attempts = set()
        self._invalid = {}
        self._closed = set()

    # What a run should cover

    @property
    def window_events(self):
        """Return the events the morning run covers."""
        return morning_events(self.store.events, self.config.today)

    @property
    def briefable_ids(self):
        """Return the morning events within the brief cap."""
        limit = self.config.max_briefs_per_morning_run
        return [event["id"] for event in self.window_events[:limit]]

    @property
    def ranked_ids(self):
        """Return every email eligible for a draft, ranked."""
        if self.triage is None:
            return []
        return rank_candidates(self.triage, self.store.emails)

    @property
    def candidate_ids(self):
        """Return the ranked emails within the draft cap."""
        return self.ranked_ids[:self.config.max_drafts_per_morning_run]

    def skipped(self):
        """Return what the morning caps leave out."""
        if self.mode != MORNING:
            return []
        limit = self.config.max_drafts_per_morning_run
        left_out = [f"draft:{item}" for item in self.ranked_ids[limit:]]
        limit = self.config.max_briefs_per_morning_run
        left_out.extend(
            f"brief:{event['id']}"
            for event in self.window_events[limit:])
        return left_out

    def outstanding(self):
        """Return morning work neither attempted nor shut off."""
        if self.mode != MORNING:
            return []
        missing = []
        if not self.triage_attempted and (
                "dispatch_triage" not in self._closed):
            missing.append("triage:inbox")
        if "dispatch_draft" not in self._closed:
            missing.extend(
                f"draft:{item}" for item in self.candidate_ids
                if item not in self._draft_attempts)
        if "dispatch_brief" not in self._closed:
            missing.extend(
                f"brief:{item}" for item in self.briefable_ids
                if item not in self._brief_attempts)
        return missing

    # Shared steps

    def budget_state(self):
        """Return the budget facts the orchestrator may see."""
        config = self.config
        return {
            "tokens_used": self.ledger.total_tokens,
            "tokens_cap": config.max_tokens_per_run,
            "cost_usd_used": round(self.ledger.cost_usd, 6),
            "cost_usd_cap": config.max_cost_usd_per_run,
            "drafts_left": (
                config.max_drafts_per_morning_run
                - len(self._draft_attempts)),
            "briefs_left": (
                config.max_briefs_per_morning_run
                - len(self._brief_attempts)),
        }

    @staticmethod
    def _deny(reason):
        """Refuse a dispatch; the agent loop logs the denial."""
        raise PermissionDeniedError(reason)

    def _escalate(self, task_id, error_code):
        """Record something a person has to look at."""
        self.escalations.append(
            {"task_id": task_id, "error_code": error_code})
        self._logger.log(
            "escalation", task_id=task_id, error_code=error_code)

    def _check_open(self, tool):
        """Refuse a tool closed after repeated invalid requests."""
        if tool in self._closed:
            self._deny(f"{tool} is closed after invalid requests")

    def _reject_invalid(self, tool, args, schema, errors):
        """Return an invalid request once, then escalate and close."""
        self._logger.log(
            "handoff", handoff_id=f"rejected:{tool}", direction="request",
            schema=schema, payload=args, valid=False, errors=errors,
            to_agent=None)
        self._invalid[tool] = self._invalid.get(tool, 0) + 1
        if self._invalid[tool] > self.config.max_handoff_retries:
            self._closed.add(tool)
            self._escalate(tool, "InvalidHandoff")
        raise ToolArgumentError("; ".join(errors))

    def _check_request(self, tool, args, schema, key, records):
        """Validate a request before any worker is started."""
        errors = validate_handoff(self._contract, schema, args)
        if not errors and args[key] not in {r["id"] for r in records}:
            errors = [f"{key}: no record with id {args[key]!r}"]
        if errors:
            self._reject_invalid(tool, args, schema, errors)

    def _work(self, role, task_name, task_id, request):
        """Run a worker; return ``(result, None)`` or its error code."""
        role_config = self.config.for_role(role)
        budget = Budget(role_config, self.ledger)
        try:
            result = run_worker(
                self.config, self._client_for(role), self._logger,
                task_name, request, budget)
        except ESCALATABLE as exc:
            self._escalate(task_id, exc.code)
            return None, exc.code
        except HarnessError:
            # Budget, model API and setup errors end the whole run.
            raise
        except Exception as exc:
            # A bug in a worker must not leak its message upward.
            self._logger.log(
                "error", agent=role, error_code="UnexpectedError",
                message=f"{type(exc).__name__}: {exc}")
            self._escalate(task_id, "UnexpectedError")
            return None, "UnexpectedError"
        finally:
            self.agent_totals.append(
                {"task_id": task_id, "role": role, **budget.totals()})
        return result, None

    def _escalated_view(self, code, **ids):
        """Report an escalation using only its code."""
        return {
            **ids, "status": "escalated", "error_code": code,
            "budget": self.budget_state(),
        }

    # The three dispatch tools

    def dispatch_triage(self, args):
        """Triage every inbox email, once per run."""
        tool = "dispatch_triage"
        self._check_open(tool)
        if args != {}:
            self._reject_invalid(
                tool, args, "triage_request",
                ["dispatch_triage takes no arguments"])
        if self.triage_attempted:
            self._deny("triage already ran in this run")
        self.triage_attempted = True
        request = {"email_ids": [e["id"] for e in self.store.emails]}
        result, code = self._work(
            "triage", "triage", "triage:inbox", request)
        if code is not None:
            return self._escalated_view(code)
        self.triage = result
        return {
            "status": "done",
            # Reasons are left out: a model wrote them from email text.
            "emails": [
                {
                    key: item[key] for key in
                    ("email_id", "category", "priority", "needs_reply")
                }
                for item in result
            ],
            "draft_candidates": self.candidate_ids,
            "budget": self.budget_state(),
        }

    def _check_draft_rules(self, args):
        """Apply the drafting rules to a valid request."""
        email_id = args["email_id"]
        if self.mode == MORNING and "instructions" in args:
            self._deny("the morning run takes no instructions")
        if self.triage is None:
            self._deny("a draft needs triage in this run")
        labels = {item["email_id"]: item for item in self.triage}
        if labels[email_id]["category"] == "suspicious":
            self._deny(f"{email_id} is suspicious")
        if self.mode == MORNING and email_id not in self.candidate_ids:
            self._deny(f"{email_id} is not a draft candidate")
        if email_id in self._draft_attempts:
            self._deny(f"{email_id} was already dispatched")
        if (len(self._draft_attempts)
                >= self.config.max_drafts_per_morning_run):
            self._deny("the draft limit is reached")

    def dispatch_draft(self, args):
        """Have the drafter reply to one email."""
        tool = "dispatch_draft"
        self._check_open(tool)
        self._check_request(
            tool, args, "draft_request", "email_id", self.store.emails)
        self._check_draft_rules(args)
        email_id = args["email_id"]
        self._draft_attempts.add(email_id)
        result, code = self._work(
            "drafter", "draft", f"draft:{email_id}", dict(args))
        if code is not None:
            return self._escalated_view(code, email_id=email_id)
        self.drafts[email_id] = result
        return {
            "status": "done",
            "email_id": email_id,
            "draft_path": result["draft_path"],
            "open_question_count": len(result["open_questions"]),
            "budget": self.budget_state(),
        }

    def _check_brief_rules(self, args):
        """Apply the briefing rules to a valid request."""
        event_id = args["event_id"]
        if self.mode == MORNING:
            if event_id not in [e["id"] for e in self.window_events]:
                self._deny(f"{event_id} is not today or tomorrow")
            if event_id not in self.briefable_ids:
                self._deny(f"{event_id} is over the brief limit")
        if event_id in self._brief_attempts:
            self._deny(f"{event_id} was already dispatched")
        if (len(self._brief_attempts)
                >= self.config.max_briefs_per_morning_run):
            self._deny("the brief limit is reached")

    def dispatch_brief(self, args):
        """Have meeting prep brief one event."""
        tool = "dispatch_brief"
        self._check_open(tool)
        self._check_request(
            tool, args, "brief_request", "event_id", self.store.events)
        self._check_brief_rules(args)
        event_id = args["event_id"]
        self._brief_attempts.add(event_id)
        result, code = self._work(
            "meeting_prep", "brief", f"brief:{event_id}", dict(args))
        if code is not None:
            return self._escalated_view(code, event_id=event_id)
        self.briefs[event_id] = result
        return {
            "status": "done",
            "event_id": event_id,
            "brief_path": result["brief_path"],
            "missing_agenda": result["missing_agenda"],
            "source_count": len(result["sources"]),
            "budget": self.budget_state(),
        }

    def tool_specs(self):
        """Return the dispatch tool specs.

        Each handler validates its own arguments, so that every invalid
        request counts toward the retry limit.
        """
        definitions = self._contract["$defs"]

        def request_schema(name):
            return object_schema(
                definitions[name]["properties"],
                required=definitions[name].get("required", ()))

        specs = (
            (
                "dispatch_triage",
                "Have the triage worker label every inbox email.",
                object_schema({}),
                self.dispatch_triage,
            ),
            (
                "dispatch_draft",
                "Have the drafter write a reply draft for one email.",
                request_schema("draft_request"),
                self.dispatch_draft,
            ),
            (
                "dispatch_brief",
                "Have meeting prep write a brief for one event.",
                request_schema("brief_request"),
                self.dispatch_brief,
            ),
        )
        return [
            ToolSpec(
                name=name, description=description, input_schema=schema,
                handler=handler, validates_own_args=True)
            for name, description, schema, handler in specs
        ]


class FinishSubmitter(Submitter):
    """Let the orchestrator finish only when nothing is left to do."""

    definition = "orchestrator_finish"
    description = "Finish the run once all the work is dispatched."

    def __init__(self, dispatcher):
        """Check completion against ``dispatcher``."""
        super().__init__(contract=None)
        self._dispatcher = dispatcher

    def _input_schema(self):
        """Take no arguments."""
        return object_schema({})

    def _accepted(self, args):
        """Mark the run finished."""
        return {"finished": True}

    def _problems(self, args):
        """Reject arguments and unfinished morning work."""
        if args != {}:
            return ["submit_result takes no arguments"]
        missing = self._dispatcher.outstanding()
        if missing:
            return [f"not yet dispatched: {', '.join(missing)}"]
        return []
