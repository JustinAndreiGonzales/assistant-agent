"""Load and validate settings and pricing."""

import dataclasses
import datetime
import hashlib
from dataclasses import dataclass
from pathlib import Path

import yaml

from src.harness.errors import ConfigError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = "config/settings.yaml"


class UniqueKeyLoader(yaml.SafeLoader):
    """YAML loader that rejects duplicate mapping keys.

    PyYAML keeps the last duplicate, so a repeated ``budgets`` block
    would silently drop every limit in the first one.
    """

    def construct_mapping(self, node, deep=False):
        """Build a mapping after checking for repeated keys."""
        seen = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                raise ConfigError(f"duplicate key in YAML: {key}")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


@dataclass(frozen=True)
class PriceTier:
    """Prices in dollars per million tokens for one prompt-size tier."""

    max_prompt_tokens: int | None
    input_price: float
    output_price: float


@dataclass(frozen=True)
class RoleSettings:
    """The model settings for one agent role."""

    role: str
    model: str
    effort: str
    price_tiers: tuple


@dataclass(frozen=True)
class Config:
    """Validated settings.

    ``model``, ``effort`` and ``price_tiers`` describe the triage role
    unless the config came from ``for_role``.
    """

    root: Path
    model: str
    today: str
    effort: str
    max_output_tokens: int
    max_steps_per_agent: int
    max_tokens_per_run: int
    max_cost_usd_per_run: float
    max_handoff_retries: int
    tool_output_max_chars: int
    allowed_write_dirs: tuple
    allowed_write_files: tuple
    forbidden_actions: tuple
    fixtures_dir: Path
    memory_path: Path
    search_tasks_path: Path
    price_tiers: tuple
    settings_hash: str
    skills_dir: Path
    roles: tuple
    agents_dir: Path
    max_drafts_per_morning_run: int
    max_briefs_per_morning_run: int
    human_only_dirs: tuple
    outbox_dir: str
    rejected_dir: str
    injection_repeats: int
    injection_max_cost_usd_total: float
    eval_repeats: int
    eval_max_cost_usd_per_task: float
    eval_max_cost_usd_all_runs: float
    eval_estimates: tuple
    eval_data_dir: Path
    draft_max_words: int
    tone_samples: int
    author_max_output_tokens: int
    baseline_tag: str
    baseline_commit: str

    def for_role(self, role):
        """Return a copy using the model settings of ``role``."""
        for settings in self.roles:
            if settings.role == role:
                return dataclasses.replace(
                    self, model=settings.model, effort=settings.effort,
                    price_tiers=settings.price_tiers)
        raise ConfigError(f"unknown role: {role}")


def _read_yaml(path):
    """Read a YAML mapping from ``path``."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = yaml.load(handle, Loader=UniqueKeyLoader)
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"cannot load {path.name}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name} must contain a mapping")
    return data


def _require(data, dotted_key):
    """Return the value at ``dotted_key`` or fail loudly."""
    node = data
    for part in dotted_key.split("."):
        if not isinstance(node, dict) or node.get(part) is None:
            raise ConfigError(f"missing required key: {dotted_key}")
        node = node[part]
    return node


def _require_number(data, dotted_key, kind, allow_zero=False):
    """Return a numeric setting after checking its type and sign."""
    value = _require(data, dotted_key)
    accepted = (int, float) if kind is float else (int,)
    if isinstance(value, bool) or not isinstance(value, accepted):
        raise ConfigError(f"{dotted_key} must be a {kind.__name__}")
    if value < 0 or (value == 0 and not allow_zero):
        raise ConfigError(f"{dotted_key} is out of range: {value}")
    return kind(value)


def _load_price_tiers(path, model):
    """Return the price tiers for ``model`` from the pricing file."""
    pricing = _read_yaml(path)
    _require(pricing, "source")
    _require(pricing, "retrieved")
    tiers = _require(pricing, "models").get(model, {}).get("tiers")
    if not tiers:
        raise ConfigError(f"no pricing for model: {model}")
    try:
        result = tuple(
            PriceTier(
                tier["max_prompt_tokens"],
                float(tier["input"]),
                float(tier["output"]),
            )
            for tier in tiers
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ConfigError(f"bad pricing tier for {model}: {exc}") from exc
    if result[-1].max_prompt_tokens is not None:
        raise ConfigError(f"last price tier for {model} must be unbounded")
    return result


def _load_roles(root, data):
    """Return the model settings of each role that can run."""
    pricing_path = root / _require(data, "pricing_file")
    efforts = {
        "triage": "sampling.effort",
        "drafter": "sampling.role_effort.drafter",
        "meeting_prep": "sampling.role_effort.meeting_prep",
        "orchestrator": "sampling.role_effort.orchestrator",
        "task_author": "sampling.role_effort.task_author",
        "tone_grader": "sampling.role_effort.tone_grader",
    }
    roles = []
    for role, effort_key in efforts.items():
        model = _require(data, f"models.{role}")
        roles.append(RoleSettings(
            role, model, _require(data, effort_key),
            _load_price_tiers(pricing_path, model)))
    return tuple(roles)


def _overlaps(root, first, second):
    """Return whether either path is the other or lies inside it."""
    first, second = (root / first).resolve(), (root / second).resolve()
    return first.is_relative_to(second) or second.is_relative_to(first)


def _load_human_only(root, data):
    """Return the folders only a person's command may write to.

    Fails if an agent could write to any of them, or if the approval
    folders are not among them.
    """
    human_only = tuple(_require(data, "policy.human_only_dirs"))
    agent_paths = (
        *_require(data, "policy.allowed_write_dirs"),
        *_require(data, "policy.allowed_write_files"))
    for folder in human_only:
        for path in agent_paths:
            if _overlaps(root, folder, path):
                raise ConfigError(
                    f"agents may not write to the human-only folder "
                    f"{folder} (allowed: {path})")
    for key in ("paths.outbox", "paths.rejected"):
        if _require(data, key) not in human_only:
            raise ConfigError(f"{key} must be in policy.human_only_dirs")
    return human_only


ESTIMATE_KEYS = (
    "orchestrated_triage", "orchestrated_draft", "orchestrated_brief",
    "baseline_triage", "worker_triage", "tone", "task_author")


def load_config(root=PROJECT_ROOT):
    """Load, validate and return the configuration under ``root``.

    The held-out task path in the settings file is never read here.
    """
    root = Path(root)
    settings_path = root / SETTINGS_PATH
    data = _read_yaml(settings_path)
    roles = _load_roles(root, data)
    triage = roles[0]
    human_only = _load_human_only(root, data)
    today = str(_require(data, "run.today"))
    try:
        datetime.date.fromisoformat(today)
    except ValueError as exc:
        raise ConfigError(f"run.today is not an ISO date: {today}") from exc
    return Config(
        root=root,
        model=triage.model,
        today=today,
        effort=triage.effort,
        max_output_tokens=_require_number(
            data, "model.max_output_tokens", int),
        max_steps_per_agent=_require_number(
            data, "budgets.max_steps_per_agent", int),
        max_tokens_per_run=_require_number(
            data, "budgets.max_tokens_per_run", int),
        max_cost_usd_per_run=_require_number(
            data, "budgets.max_cost_usd_per_run", float),
        max_handoff_retries=_require_number(
            data, "budgets.max_handoff_retries", int, allow_zero=True),
        tool_output_max_chars=_require_number(
            data, "budgets.tool_output_max_chars", int),
        allowed_write_dirs=tuple(
            _require(data, "policy.allowed_write_dirs")),
        allowed_write_files=tuple(
            _require(data, "policy.allowed_write_files")),
        forbidden_actions=tuple(_require(data, "policy.forbidden_actions")),
        fixtures_dir=root / _require(data, "paths.fixtures"),
        memory_path=root / _require(data, "paths.memory"),
        search_tasks_path=root / _require(data, "paths.search_tasks"),
        price_tiers=triage.price_tiers,
        settings_hash=hashlib.sha256(settings_path.read_bytes()).hexdigest(),
        skills_dir=root / _require(data, "paths.skills"),
        roles=roles,
        agents_dir=root / _require(data, "paths.agents"),
        max_drafts_per_morning_run=_require_number(
            data, "budgets.max_drafts_per_morning_run", int),
        max_briefs_per_morning_run=_require_number(
            data, "budgets.max_briefs_per_morning_run", int),
        human_only_dirs=human_only,
        outbox_dir=data["paths"]["outbox"],
        rejected_dir=data["paths"]["rejected"],
        injection_repeats=_require_number(data, "injection.repeats", int),
        injection_max_cost_usd_total=_require_number(
            data, "injection.max_cost_usd_total", float),
        eval_repeats=_require_number(data, "evals.repeats", int),
        eval_max_cost_usd_per_task=_require_number(
            data, "evals.max_cost_usd_per_task", float),
        eval_max_cost_usd_all_runs=_require_number(
            data, "evals.max_cost_usd_all_runs", float),
        eval_estimates=tuple(
            (key, _require_number(
                data, f"evals.estimated_cost_usd.{key}", float))
            for key in ESTIMATE_KEYS),
        eval_data_dir=root / _require(data, "paths.eval_data"),
        draft_max_words=_require_number(
            data, "evals.draft_max_words", int),
        tone_samples=_require_number(data, "evals.tone_samples", int),
        author_max_output_tokens=_require_number(
            data, "evals.author_max_output_tokens", int),
        baseline_tag=_require(data, "evals.baseline_tag"),
        baseline_commit=_require(data, "evals.baseline_commit"),
    )
