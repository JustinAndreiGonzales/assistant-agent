"""Run the orchestrator over the three workers."""

import time
from dataclasses import dataclass

from src.harness.budget import Budget, Ledger
from src.harness.errors import ConfigError, HarnessError
from src.harness.gate import Gate
from src.harness.loop import (
    Agent,
    compact_json,
    run_environment,
    sampling_settings,
    sha256_text,
)
from src.harness.profile import split_profile
from src.harness.prompt import profile_slice
from src.orchestration.dispatch import (
    ASK,
    DISPATCH_TOOLS,
    MORNING,
    ORCHESTRATOR,
    Dispatcher,
    FinishSubmitter,
)
from src.orchestration.summary import build_summary, is_complete
from src.tools.fixtures import FixtureStore
from src.tools.registry import Registry
from src.tools.result import load_contract

ROLE_CARD = "orchestrator.md"
# The only profile line the orchestrator receives (DESIGN.md roles).
PROFILE_LABELS = ("Time zone",)
MORNING_REQUEST = "Run the morning run."
SUMMARY_DIR = "runs/logs"


@dataclass(frozen=True)
class Outcome:
    """What one orchestrated run produced."""

    summary: str
    complete: bool
    totals: dict


def load_role_card(config):
    """Return the orchestrator's role card."""
    path = config.agents_dir / ROLE_CARD
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot load the role card: {exc}") from exc


def build_orchestrator_prompt(config, card):
    """Return the system prompt: the role card and today's date."""
    return f"{card.rstrip()}\n\nToday's date is {config.today}.\n"


def first_message(dispatcher, request_text, time_zone):
    """Return the orchestrator's first message blocks.

    Events are given as ids and start times only.
    """
    events = (
        dispatcher.window_events if dispatcher.mode == MORNING
        else sorted(dispatcher.store.events, key=lambda e: e["start"]))
    context = {
        "date": dispatcher.config.today,
        "events": [
            {"event_id": event["id"], "start": event["start"]}
            for event in events
        ],
        "budget": dispatcher.budget_state(),
    }
    texts = (
        f"<request>\n{request_text}\n</request>",
        f"<memory>\n{time_zone}\n</memory>",
        f"<context>\n{compact_json(context)}\n</context>",
    )
    return [{"type": "text", "text": text} for text in texts]


def _write_summary(config, logger, text):
    """Save the summary next to the run log."""
    if SUMMARY_DIR not in config.allowed_write_dirs:
        raise ConfigError(f"{SUMMARY_DIR} is not an allowed write directory")
    path = config.root / SUMMARY_DIR / f"{logger.run_id}.summary.md"
    path.write_text(text, encoding="utf-8")


def run_orchestrator(config, client_for, logger, request_text=None):
    """Run the morning run, or route ``request_text`` if given.

    ``client_for`` returns a model client for a role name. A run
    that ends early still produces and saves a summary.
    """
    started = time.monotonic()
    mode = MORNING if request_text is None else ASK
    if mode == ASK and not request_text.strip():
        raise ConfigError("the request is empty")
    request_text = request_text or MORNING_REQUEST
    ledger = Ledger()
    status = "UnexpectedError"
    dispatcher = None
    error = None
    own_budget = None
    try:
        role_config = config.for_role(ORCHESTRATOR)
        contract = load_contract(config.root)
        store = FixtureStore.load(config.fixtures_dir)
        dispatcher = Dispatcher(
            config, client_for, logger, ledger, contract, store, mode)
        submitter = FinishSubmitter(dispatcher)
        registry = Registry(
            [*dispatcher.tool_specs(), submitter.tool_spec()])
        exposed = (*DISPATCH_TOOLS, "submit_result")
        card = load_role_card(config)
        system_prompt = build_orchestrator_prompt(config, card)
        rules, _ = split_profile(
            config.memory_path.read_text(encoding="utf-8"))
        time_zone = profile_slice(rules, PROFILE_LABELS)
        api_tools = registry.api_tools(exposed)
        logger.log(
            "run_start",
            agent=ORCHESTRATOR,
            task_type=mode,
            task_id=mode,
            request=request_text,
            **run_environment(role_config),
            sampling=sampling_settings(role_config),
            system_prompt=system_prompt,
            system_prompt_hash=sha256_text(system_prompt),
            profile_slice=time_zone,
            role_card_hash=sha256_text(card),
            skill_path=None,
            skill_hash=None,
            exposed_tools=[tool["name"] for tool in api_tools],
            tool_definitions=api_tools,
        )
        gate = Gate(
            role_config, registry, {ORCHESTRATOR: set(exposed)}, logger)
        own_budget = Budget(role_config, ledger)
        agent = Agent(
            ORCHESTRATOR, role_config, client_for(ORCHESTRATOR), registry,
            gate, logger, own_budget, submitter, system_prompt, exposed)
        agent.run(first_message(dispatcher, request_text, time_zone))
    except HarnessError as exc:
        error = exc
        status = exc.code
        logger.log("error", error_code=exc.code, message=exc.message)
        if dispatcher is None:
            raise
    except Exception as exc:
        logger.log(
            "error", error_code=status,
            message=f"{type(exc).__name__}: {exc}")
        raise
    else:
        status = (
            "success" if is_complete(dispatcher, None)
            else "needs_attention")
    finally:
        agent_totals = [] if dispatcher is None else list(
            dispatcher.agent_totals)
        if own_budget is not None:
            agent_totals.append({
                "task_id": mode, "role": ORCHESTRATOR,
                **own_budget.totals()})
        logger.log(
            "run_end",
            status=status,
            **ledger.totals(),
            agents=agent_totals,
            denials=len(logger.denials),
            wall_time_s=round(time.monotonic() - started, 3),
        )
    summary = build_summary(
        dispatcher, logger.run_id, error, logger.denials)
    _write_summary(config, logger, summary)
    return Outcome(summary, is_complete(dispatcher, error), ledger.totals())
