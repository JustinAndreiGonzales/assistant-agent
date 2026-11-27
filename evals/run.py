"""One command that scores the baseline and the orchestrated version.

``python -m evals.run``                      both sets, every repeat
``python -m evals.run --set search --repeats 1``
``python -m evals.run --resume <id>``        finish a stopped run
``python -m evals.run --regrade <id>``       grade saved runs, free

Running makes billed API calls. Held-out results are shown only as
totals, and each use of that set is logged.
"""

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from evals.baseline import extract_code, launch_driver, run_baseline
from evals.graders import grade
from evals.graders.tone import grade_tone
from evals.orchestrated import run_orchestrated, run_worker_triage
from evals.records import build_record, cost_of, read_events
from evals.report import changed_tasks, format_report, summarize
from evals.spend import record_spend, remaining, require_room, total_spent
from evals.taskset import (
    DRAFT, HELDOUT, load_tasks, SEARCH, set_hash, SETS, TRIAGE)
from src.harness.budget import Budget
from src.harness.config import load_config, PROJECT_ROOT
from src.harness.errors import ConfigError, HarnessError
from src.harness.llm import AnthropicClient, read_api_key
from src.harness.logger import new_run_id, utc_now
from src.harness.loop import run_environment

BASELINE, ORCHESTRATED, WORKER = "baseline", "orchestrated", "worker"
# "worker" is asked for by name; it exists for the M6 baseline.
DEFAULT_VERSIONS = (BASELINE, ORCHESTRATED)
TRIAGE_ONLY = (BASELINE, WORKER)
OUTPUT_DIR = "runs/evals"
HELDOUT_LOG = "evals/heldout_log.jsonl"
# Anything that could change what a model is asked or answers.
_HARNESS_FILES = (
    "agents/*.md", "contracts/*.json", "config/pricing.yaml",
    "data/fixtures/*.jsonl", "memory/profile.md", "skills/*/SKILL.md",
    "src/**/*.py", "scripts/check_injection.py", "evals/baseline.py",
    "evals/baseline_driver.py", "evals/orchestrated.py",
    "evals/records.py", "evals/taskset.py", "evals/world.py",
)


class _StoppedError(Exception):
    """A run broke for a reason outside the task being scored."""


@dataclass(frozen=True)
class Services:
    """What a live evaluation needs; tests give mock versions.

    ``client_for_world`` takes a task copy's config and returns a
    function from a role name to a client. ``launch_baseline`` runs the
    old code in a copy. ``tone_client`` takes the grader's config.
    """

    client_for_world: object
    launch_baseline: object
    tone_client: object
    secret_values: tuple = ()
    code_repo: Path = PROJECT_ROOT


def live_services(config):
    """Return the services that make billed API calls."""
    api_key = read_api_key(config.root / ".env")
    return Services(
        client_for_world=lambda world: (
            lambda role: AnthropicClient(api_key, world.for_role(role))),
        launch_baseline=lambda root, cap: launch_driver(root, cap, api_key),
        tone_client=lambda tone: AnthropicClient(api_key, tone),
        secret_values=(api_key,),
    )


def fingerprint(config):
    """Hash everything that could change a model's output."""
    digest = hashlib.sha256()
    for pattern in _HARNESS_FILES:
        for path in sorted(config.root.glob(pattern)):
            digest.update(path.relative_to(config.root).as_posix().encode())
            digest.update(path.read_bytes())
    settings = (
        config.today, config.max_output_tokens, config.max_steps_per_agent,
        config.max_tokens_per_run, config.max_handoff_retries,
        config.tool_output_max_chars, config.eval_max_cost_usd_per_task,
        config.baseline_commit, config.max_drafts_per_morning_run,
        config.max_briefs_per_morning_run,
        [(r.role, r.model, r.effort) for r in config.roles
         if r.role != "task_author"])
    digest.update(repr(settings).encode())
    return digest.hexdigest()


def applicable(version, tasks):
    """Return the tasks a version can do; the old one only triages."""
    return [
        task for task in tasks
        if version not in TRIAGE_ONLY or task.kind == TRIAGE]


def _plan(tasks_by_set, versions, repeats):
    """Yield ``(repeat, set, version, task)``, one repeat at a time."""
    for number in range(1, repeats + 1):
        for set_name, tasks in tasks_by_set.items():
            for version in versions:
                for task in applicable(version, tasks):
                    yield number, set_name, version, task


def _task_dir(eval_dir, number, set_name, version, task):
    """Return the folder of one task in one repeat."""
    return eval_dir / set_name / version / f"r{number}" / task.id


def _saved_record(folder):
    """Return a finished record, or ``None`` if it must run (again)."""
    path = folder / "record.json"
    if not path.is_file():
        return None
    record = json.loads(path.read_text(encoding="utf-8"))
    return None if record["infrastructure"] else record


def estimate(config, eval_dir, tasks_by_set, versions, repeats):
    """Return the expected cost of the runs not yet finished."""
    prices = dict(config.eval_estimates)
    total = 0.0
    for number, set_name, version, task in _plan(
            tasks_by_set, versions, repeats):
        folder = _task_dir(eval_dir, number, set_name, version, task)
        if _saved_record(folder) is not None:
            continue
        total += prices[f"{version}_{task.kind}"]
        if version == ORCHESTRATED and task.kind == DRAFT:
            total += prices["tone"]
    return total


def _add_tone(config, services, record):
    """Have the model grader rate a saved draft."""
    require_room(config)
    role = config.for_role("tone_grader")
    budget = Budget(role)
    record["tone"] = grade_tone(
        services.tone_client(role), budget, record["draft_text"],
        config.max_handoff_retries)
    record_spend(config, budget.totals()["cost_usd"], "tone")


def _run_one(config, services, code_dir, folder, number, version, task):
    """Run one task once and save its record."""
    require_room(config)
    folder.mkdir(parents=True, exist_ok=True)
    # An earlier broken attempt is kept; each try gets a new copy.
    attempt = 1
    while (folder / f"copy{attempt}").exists():
        attempt += 1
    root = folder / f"copy{attempt}"
    try:
        if version == BASELINE:
            run_baseline(
                config, task, root, code_dir, services.launch_baseline)
        elif version == ORCHESTRATED:
            run_orchestrated(
                config, task, root, services.client_for_world,
                services.secret_values)
        else:
            run_worker_triage(
                config, task, root, services.client_for_world,
                services.secret_values)
    finally:
        # Money already spent counts, however the run ended.
        record_spend(config, cost_of(read_events(root)), version)
    record = build_record(root, task, version, number)
    if (version == ORCHESTRATED and task.kind == DRAFT
            and record["draft_text"] and not record["infrastructure"]):
        _add_tone(config, services, record)
    (folder / "record.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    return record


def execute(config, services, eval_dir, tasks_by_set, versions, repeats):
    """Run every task not already finished, one at a time."""
    code_dir = eval_dir / "baseline_code"
    if BASELINE in versions and not code_dir.exists():
        extract_code(config, code_dir, services.code_repo)
    for number, set_name, version, task in _plan(
            tasks_by_set, versions, repeats):
        folder = _task_dir(eval_dir, number, set_name, version, task)
        if _saved_record(folder) is not None:
            continue
        record = _run_one(
            config, services, code_dir, folder, number, version, task)
        # Held-out progress names no task.
        label = task.id if set_name == SEARCH else "task"
        print(f"r{number} {set_name} {version} {label}: "
              f"{record['status']}", flush=True)
        if record["infrastructure"]:
            raise _StoppedError(record["status"])


def log_heldout_use(config, action, eval_id, tasks, versions, repeats):
    """Record that the held-out set was used."""
    environment = run_environment(config)
    entry = {
        "ts": utc_now().isoformat(), "action": action, "eval_id": eval_id,
        "git_commit": environment["git_commit"],
        "git_dirty": environment["git_dirty"],
        "set_hash": set_hash(tasks), "versions": list(versions),
        "repeats": repeats,
    }
    with open(config.root / HELDOUT_LOG, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


def write_report(config, eval_dir, tasks_by_set, versions, repeats):
    """Grade the saved records and write the report and scores.

    Per-task grades of the held-out set stay in its own folder; the
    report and scores hold totals only.
    """
    summaries = {}
    flips = []
    for set_name, tasks in tasks_by_set.items():
        by_id = {task.id: task for task in tasks}
        lines = []
        for version in versions:
            rows = []
            for number, _, _, task in _plan(
                    {set_name: tasks}, [version], repeats):
                record = _saved_record(_task_dir(
                    eval_dir, number, set_name, version, task))
                if record is not None:
                    rows.append((record, grade(task, record, config)))
            summaries[(version, set_name)] = summarize(
                rows, by_id, repeats,
                len(applicable(version, tasks)), config)
            lines += [
                json.dumps({
                    **{key: record[key] for key in (
                        "task_id", "version", "repeat", "kind", "status",
                        "cost_usd", "latency_s", "total_tokens", "tone")},
                    "score": result.score, "reason": result.reason,
                }, ensure_ascii=False)
                for record, result in rows]
            if set_name == SEARCH:
                flips += changed_tasks(rows)
        if lines:
            folder = eval_dir if set_name == SEARCH else eval_dir / set_name
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "results.jsonl").write_text(
                "".join(f"{line}\n" for line in lines), encoding="utf-8")
    text = format_report(summaries)
    if SEARCH in tasks_by_set:
        text += (
            "\nSearch tasks whose score changed between repeats: "
            f"{', '.join(flips) or 'none'}\n")
    text += (
        f"\nEvaluation spend so far: ${total_spent(config):.4f} of "
        f"${config.eval_max_cost_usd_all_runs:.2f}\n")
    eval_dir.mkdir(parents=True, exist_ok=True)
    (eval_dir / "report.md").write_text(text, encoding="utf-8")
    scores = {
        f"{version} {set_name}": summary
        for (version, set_name), summary in summaries.items()}
    (eval_dir / "scores.json").write_text(
        json.dumps(scores, indent=2) + "\n", encoding="utf-8")
    print(f"\n{text}")
    return all(summary["complete"] for summary in summaries.values())


def _manifest(eval_dir):
    """Return what an earlier run of this evaluation recorded."""
    path = eval_dir / "manifest.json"
    if not path.is_file():
        raise ConfigError(f"there is no evaluation at {eval_dir.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def _check_unchanged(config, manifest, tasks_by_set):
    """Refuse to mix outputs from different harness or task versions."""
    if manifest["fingerprint"] != fingerprint(config):
        raise ConfigError(
            "the harness, skills, models or fixtures changed since this "
            "run; start a new evaluation")
    for set_name, tasks in tasks_by_set.items():
        earlier = manifest["sets"].get(set_name)
        if earlier is not None and earlier != set_hash(tasks):
            raise ConfigError(f"the {set_name} tasks changed since this run")


def _parse_args(argv):
    """Parse the command line."""
    parser = argparse.ArgumentParser(prog="python -m evals.run")
    parser.add_argument("--set", choices=(*SETS, "all"), default="all")
    parser.add_argument(
        "--version", choices=(*DEFAULT_VERSIONS, WORKER, "all"),
        default="all")
    parser.add_argument("--repeats", type=int)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--resume", metavar="ID")
    group.add_argument("--regrade", metavar="ID")
    return parser.parse_args(argv)


def _evaluate(config, args, services):
    """Run or regrade one evaluation and return the exit status."""
    sets = SETS if args.set == "all" else (args.set,)
    versions = (
        DEFAULT_VERSIONS if args.version == "all" else (args.version,))
    repeats = config.eval_repeats if args.repeats is None else args.repeats
    if repeats < 1:
        raise ConfigError("--repeats must be at least 1")
    tasks_by_set = {name: load_tasks(config, name) for name in sets}
    eval_id = args.resume or args.regrade or new_run_id()
    eval_dir = config.root / OUTPUT_DIR / eval_id
    if args.regrade:
        manifest = _manifest(eval_dir)
        for set_name, tasks in tasks_by_set.items():
            if manifest["sets"].get(set_name) not in (None, set_hash(tasks)):
                print(f"Note: the {set_name} tasks changed since the run.")
        if HELDOUT in tasks_by_set:
            log_heldout_use(
                config, "regrade", eval_id, tasks_by_set[HELDOUT],
                versions, repeats)
        complete = write_report(
            config, eval_dir, tasks_by_set, versions, repeats)
        return 0 if complete else 1
    manifest = {"fingerprint": fingerprint(config), "sets": {}}
    if args.resume:
        manifest = _manifest(eval_dir)
        _check_unchanged(config, manifest, tasks_by_set)
    expected = estimate(config, eval_dir, tasks_by_set, versions, repeats)
    print(f"Evaluation {eval_id}: estimated ${expected:.2f}; "
          f"${remaining(config):.2f} left under the cap.")
    if expected > remaining(config):
        raise ConfigError(
            "the estimate does not fit under evals.max_cost_usd_all_runs")
    services = services or live_services(config)
    for name, tasks in tasks_by_set.items():
        manifest["sets"][name] = set_hash(tasks)
    eval_dir.mkdir(parents=True, exist_ok=True)
    (eval_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if HELDOUT in tasks_by_set:
        log_heldout_use(
            config, "run", eval_id, tasks_by_set[HELDOUT], versions, repeats)
    stopped = None
    try:
        execute(
            config, services, eval_dir, tasks_by_set, versions, repeats)
    except _StoppedError as exc:
        stopped = str(exc)
    except HarnessError as exc:
        # Only the code: a message could quote a held-out task.
        stopped = exc.code
    complete = write_report(
        config, eval_dir, tasks_by_set, versions, repeats)
    print(f"Saved in {OUTPUT_DIR}/{eval_id}/")
    if stopped:
        print(
            f"INCOMPLETE: stopped on {stopped}. Continue with --resume "
            f"{eval_id}", file=sys.stderr)
    return 0 if complete and not stopped else 1


def main(argv=None, config=None, services=None):
    """Run the command and return the exit status."""
    args = _parse_args(argv)
    uses_heldout = args.set in (HELDOUT, "all")
    try:
        config = load_config() if config is None else config
        return _evaluate(config, args, services)
    except HarnessError as exc:
        message = "" if uses_heldout and exc.code != "ConfigError" else (
            f": {exc.message}")
        print(f"{exc.code}{message}", file=sys.stderr)
        return 1
    except Exception as exc:
        if not uses_heldout:
            raise
        # A traceback could print held-out text.
        print(f"stopped on {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
