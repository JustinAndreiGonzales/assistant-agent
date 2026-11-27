"""The agent loop and the single-task run around it."""

import hashlib
import json
import platform
import subprocess
import time

import anthropic

from src.harness.budget import Budget
from src.harness.context import (
    MEMORY_TOOL,
    SUBMIT_TOOL,
    TASK_TYPES,
    assemble_context,
    scope_task,
    task_type,
)
from src.harness.errors import (
    ConfigError,
    HarnessError,
    ModelCallError,
    ModelRefusalError,
    NoResultSubmittedError,
    OutputTruncatedError,
    PermissionDeniedError,
    ResultValidationError,
    RunError,
    ToolError,
    ToolExecutionError,
)
from src.harness.gate import Gate
from src.harness.prompt import build_system_prompt
from src.harness.truncate import truncate
from src.tools.catalog import build_registry
from src.tools.fixtures import FixtureStore
from src.tools.result import (
    BriefSubmitter,
    DraftSubmitter,
    ResultSubmitter,
    contract_errors,
    load_contract,
    validate_handoff,
)

# The triage tool set (D13).
DEFAULT_TOOLS = TASK_TYPES["triage"].tools


def compact_json(value):
    """Serialize without extra whitespace."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def sha256_text(text):
    """Return the SHA-256 hex digest of ``text``."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _git_state(root):
    """Return the current commit and whether the tree has changes."""

    def git(*args):
        try:
            return subprocess.run(
                ["git", *args], cwd=root, capture_output=True, text=True,
                check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    status = git("status", "--porcelain")
    return {
        "git_commit": git("rev-parse", "HEAD"),
        "git_dirty": None if status is None else bool(status),
    }


class Agent:
    """Run one agent until it submits a valid result."""

    def __init__(self, name, config, client, registry, gate, logger,
                 budget, submitter, system_prompt, exposed):
        """Wire the loop to its collaborators."""
        self._name = name
        self._config = config
        self._client = client
        self._registry = registry
        self._gate = gate
        self._logger = logger
        self._budget = budget
        self._submitter = submitter
        self._system = system_prompt
        self._tools = registry.api_tools(exposed)
        self._submit_failures = 0

    def run(self, first_message):
        """Loop until a result is accepted or a run error is raised."""
        messages = [{"role": "user", "content": first_message}]
        while self._submitter.results is None:
            response = self._call_model(messages)
            calls = self._tool_calls(response)
            # The content goes back unchanged, thinking blocks included.
            messages.append(
                {"role": "assistant", "content": response.content})
            messages.append({
                "role": "user",
                "content": [self._run_tool(call) for call in calls],
            })
        return self._submitter.results

    def _call_model(self, messages):
        """Check budgets, make one call, then record and log it."""
        self._budget.check_before_call()
        started = time.monotonic()
        response = self._client.create(self._system, messages, self._tools)
        latency = time.monotonic() - started
        cost = self._budget.record(response.usage)
        self._logger.log(
            "model_call",
            agent=self._name,
            step=self._budget.steps,
            system_prompt_hash=sha256_text(self._system),
            request_messages=messages,
            response_content=response.content,
            stop_reason=response.stop_reason,
            stop_details=response.stop_details,
            usage=response.usage,
            cost_usd=cost,
            latency_s=round(latency, 3),
        )
        return response

    @staticmethod
    def _tool_calls(response):
        """Return the tool calls, or raise if the run cannot go on.

        The stop reason is checked first, so no tool runs from a
        cut-off or refused response.
        """
        reason = response.stop_reason
        if reason == "max_tokens":
            raise OutputTruncatedError(
                "the response hit model.max_output_tokens")
        if reason == "refusal":
            raise ModelRefusalError(
                f"the model declined the request: {response.stop_details}")
        if reason == "end_turn":
            raise NoResultSubmittedError(
                f"the model ended its turn without {SUBMIT_TOOL}")
        calls = [
            block for block in response.content
            if block.get("type") == "tool_use"
        ]
        if reason != "tool_use" or not calls:
            raise ModelCallError(f"unexpected stop_reason: {reason}")
        return calls

    def _execute(self, name, args):
        """Pass the call through the gate, then run its handler."""
        self._gate.check(self._name, name, args)
        try:
            output = self._registry.get(name).handler(args)
            if name != SUBMIT_TOOL:
                self._submitter.observe(name, output)
            return compact_json(output)
        except PermissionDeniedError as exc:
            # The gate logs its own denials. This logs those raised
            # by a handler: path checks and dispatch rules.
            self._logger.log(
                "denial", agent=self._name, tool=name, arguments=args,
                reason=exc.message)
            raise
        except (ToolError, RunError, ConfigError):
            # A run error from a dispatched worker must end the run,
            # not turn into a tool result.
            raise
        except Exception as exc:
            # Every handler failure must reach the model as an error.
            raise ToolExecutionError(
                f"{type(exc).__name__}: {exc}") from exc

    def _run_tool(self, call):
        """Run one tool call and return its ``tool_result`` block."""
        name, args = call["name"], call["input"]
        started = time.monotonic()
        error = None
        try:
            output = self._execute(name, args)
        except ToolError as exc:
            error = exc
            output = compact_json(
                {"error": exc.code, "message": exc.message})
        output, truncated = truncate(
            output, self._config.tool_output_max_chars)
        extra = {}
        if name == SUBMIT_TOOL:
            if error is not None:
                self._submit_failures += 1
            extra["submit_failures"] = self._submit_failures
        self._logger.log(
            "tool_call",
            agent=self._name,
            step=self._budget.steps,
            tool_use_id=call["id"],
            tool=name,
            arguments=args,
            result=output,
            truncated=truncated,
            error_code=None if error is None else error.code,
            latency_s=round(time.monotonic() - started, 3),
            **extra,
        )
        if (
            name == SUBMIT_TOOL
            and error is not None
            and self._submit_failures > self._config.max_handoff_retries
        ):
            raise ResultValidationError(
                f"retries used up: {error.message}")
        block = {
            "type": "tool_result",
            "tool_use_id": call["id"],
            "content": output,
        }
        if error is not None:
            block["is_error"] = True
        return block


def _prepare_request(contract, store, task, request):
    """Fill in, validate and check the handoff request."""
    if task.name == "triage" and request is None:
        request = {"email_ids": [email["id"] for email in store.emails]}
    definition = f"{task.name}_request"
    errors = contract_errors(contract, definition, request)
    if errors:
        raise ConfigError(f"invalid {definition}: {'; '.join(errors)}")
    known = {
        "email_id": (store.emails, "email"),
        "event_id": (store.events, "event"),
    }
    for key, (records, kind) in known.items():
        if key in request and request[key] not in {r["id"] for r in records}:
            raise ConfigError(f"no {kind} with id {request[key]!r}")
    return request


def _make_submitter(contract, task, request):
    """Return the result checker for this task."""
    if task.name == "triage":
        return ResultSubmitter(contract, request["email_ids"])
    if task.name == "draft":
        return DraftSubmitter(contract, request["email_id"])
    return BriefSubmitter(contract, request["event_id"])


def _task_id(task, request):
    """Return a readable id such as ``draft:e01``."""
    subject = request.get("email_id") or request.get("event_id") or "inbox"
    return f"{task.name}:{subject}"


def log_handoff(logger, contract, handoff_id, schema, payload, **fields):
    """Validate one handoff, log it and return its errors."""
    errors = validate_handoff(contract, schema, payload)
    direction = "result" if schema.endswith("_result") else "request"
    logger.log(
        "handoff", handoff_id=handoff_id, direction=direction,
        schema=schema, payload=payload, valid=not errors, errors=errors,
        **fields)
    return errors


def _perform_task(config, client, logger, task, request, budget,
                  start_event, exposed=None, memory_proposals=False):
    """Assemble one agent's context, run it and return its result.

    ``config`` is already set to the task's role.
    """
    contract = load_contract(config.root)
    store = FixtureStore.load(config.fixtures_dir)
    request = _prepare_request(contract, store, task, request)
    submitter = _make_submitter(contract, task, request)
    view, limits = scope_task(task, request, store)
    registry = build_registry(config, view, logger.run_id, submitter)
    exposed = tuple(task.tools if exposed is None else exposed)
    if MEMORY_TOOL in exposed and not memory_proposals:
        raise ConfigError(f"{MEMORY_TOOL} is enabled only by the memory flag")
    if memory_proposals and MEMORY_TOOL not in exposed:
        exposed += (MEMORY_TOOL,)
    unknown = set(exposed) - set(registry.names())
    if unknown or SUBMIT_TOOL not in exposed:
        raise ConfigError(
            f"exposed tools must exist and include {SUBMIT_TOOL}: "
            f"{', '.join(exposed)}")
    context = assemble_context(config, task)
    system_prompt = build_system_prompt(config, memory_proposals)
    api_tools = registry.api_tools(exposed)
    task_id = _task_id(task, request)
    logger.log(
        start_event,
        agent=task.role,
        task_type=task.name,
        task_id=task_id,
        **run_environment(config),
        sampling=sampling_settings(config),
        system_prompt=system_prompt,
        system_prompt_hash=sha256_text(system_prompt),
        profile_slice=context.memory,
        skill_path=context.skill.path,
        skill_hash=context.skill.sha256,
        exposed_tools=[tool["name"] for tool in api_tools],
        tool_definitions=api_tools,
    )
    logger.log(
        "skill_loaded",
        agent=task.role,
        task_type=task.name,
        task_id=task_id,
        skill_name=context.skill.name,
        skill_path=context.skill.path,
        skill_hash=context.skill.sha256,
        skill_text=context.skill.body,
    )
    log_handoff(
        logger, contract, task_id, f"{task.name}_request", request,
        to_agent=task.role)
    gate = Gate(
        config, registry, {task.role: set(exposed)}, logger,
        scopes={task.role: limits})
    agent = Agent(
        task.role, config, client, registry, gate, logger, budget,
        submitter, system_prompt, exposed)
    result = agent.run(context.first_message(compact_json(request)))
    # Validated again as it crosses back out of the worker.
    errors = log_handoff(
        logger, contract, task_id, submitter.definition, result,
        from_agent=task.role)
    if errors:
        raise ResultValidationError("; ".join(errors))
    return result


def run_environment(config):
    """Return the code, library and model facts of a run."""
    return {
        **_git_state(config.root),
        "python_version": platform.python_version(),
        "sdk_version": anthropic.__version__,
        "model": config.model,
        "today": config.today,
        "settings_hash": config.settings_hash,
    }


def sampling_settings(config):
    """Return the sampling settings sent with each model call."""
    return {
        "temperature": "model default (not accepted)",
        "effort": config.effort,
        "thinking": "model default (adaptive)",
        "max_output_tokens": config.max_output_tokens,
    }


def run_worker(config, client, logger, task_name, request, budget):
    """Run one worker inside an orchestrated run.

    The worker shares the run's log and, through ``budget``, its token
    and cost ledger. Errors are logged and re-raised.
    """
    started = time.monotonic()
    task = task_type(task_name)
    status = "UnexpectedError"
    try:
        result = _perform_task(
            config.for_role(task.role), client, logger, task, request,
            budget, "worker_start")
        status = "success"
        return result
    except HarnessError as exc:
        status = exc.code
        logger.log(
            "error", agent=task.role, error_code=exc.code,
            message=exc.message)
        raise
    finally:
        logger.log(
            "worker_end", agent=task.role, task_type=task.name,
            status=status, **budget.totals(),
            wall_time_s=round(time.monotonic() - started, 3))


def run_task(config, client, logger, task_name, request=None, exposed=None,
             memory_proposals=False):
    """Run one task on its own and return ``(result, totals)``.

    The task type decides the skill, profile lines, tools and role.
    Run errors are logged, followed by ``run_end``, and re-raised.
    """
    started = time.monotonic()
    budget = None
    status = "error"
    try:
        task = task_type(task_name)
        config = config.for_role(task.role)
        budget = Budget(config)
        result = _perform_task(
            config, client, logger, task, request, budget, "run_start",
            exposed, memory_proposals)
        status = "success"
        return result, budget.totals()
    except HarnessError as exc:
        status = exc.code
        logger.log("error", error_code=exc.code, message=exc.message)
        raise
    except Exception as exc:
        status = "UnexpectedError"
        logger.log(
            "error", error_code=status,
            message=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        totals = {} if budget is None else budget.totals()
        logger.log(
            "run_end",
            status=status,
            **totals,
            denials=len(logger.denials),
            wall_time_s=round(time.monotonic() - started, 3),
        )


def run_triage(config, client, logger, exposed=DEFAULT_TOOLS):
    """Triage every fixture email and return ``(results, totals)``."""
    return run_task(config, client, logger, "triage", exposed=exposed)
