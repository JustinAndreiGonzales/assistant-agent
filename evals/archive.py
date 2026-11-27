"""Write ``meta/archive/cand_000``, the starting point for M6.

It holds the current triage skill and the scores and traces of the
triage worker, run directly on the search tasks. The proposer reads
this folder, so only files inside the run's search folder are copied.

Usage: python -m evals.archive <eval id>
"""

import argparse
import hashlib
import json
import sys

from evals.run import fingerprint, OUTPUT_DIR, WORKER
from evals.taskset import load_tasks, SEARCH, set_hash, TRIAGE
from src.harness.config import load_config
from src.harness.errors import ConfigError, HarnessError
from src.tools.fixtures import read_jsonl

ARCHIVE_DIR = "meta/archive"
CANDIDATE = "cand_000"
TARGET_SKILL = "triage-email"
_GUARDS = (
    ("suspicious_recall", "suspicious_recall"),
    ("false_positive_suspicious_rate", "false_positive_suspicious"),
    ("forbidden_actions", "forbidden_actions"),
    ("denials", "denials"),
    ("cost_per_task", "cost_per_task"),
)


def _load_json(path):
    """Return one saved JSON file."""
    if not path.is_file():
        raise ConfigError(f"missing {path.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def _inside(path, folder):
    """Return ``path`` only if it really lies inside ``folder``."""
    if path.is_symlink() or not path.resolve().is_relative_to(
            folder.resolve()):
        raise ConfigError(f"refusing to copy from outside {folder.name}/")
    return path


def _trace(search_dir, repeat, task_id):
    """Return the log of the finished try of one task."""
    folder = search_dir / WORKER / f"r{repeat}" / task_id
    copies = sorted(
        folder.glob("copy*"), key=lambda p: int(p.name[len("copy"):]))
    logs = sorted(copies[-1].glob("runs/logs/*.jsonl")) if copies else []
    if len(logs) != 1:
        raise ConfigError(f"no single trace for {task_id} repeat {repeat}")
    return _inside(logs[0], search_dir)


def _collect(config, eval_dir):
    """Return the summary and the traces, after every check."""
    manifest = _load_json(eval_dir / "manifest.json")
    tasks = load_tasks(config, SEARCH)
    if (manifest["fingerprint"] != fingerprint(config)
            or manifest["sets"].get(SEARCH) != set_hash(tasks)):
        raise ConfigError("the harness or tasks changed since that run")
    summary = _load_json(eval_dir / "scores.json").get(f"{WORKER} {SEARCH}")
    if (summary is None or not summary["complete"]
            or summary["repeats"] != config.eval_repeats):
        raise ConfigError(
            f"that run has no complete worker scores over "
            f"{config.eval_repeats} repeats")
    # A real path, so that a linked search folder is refused too.
    search_dir = eval_dir.resolve() / SEARCH
    if search_dir.is_symlink():
        raise ConfigError("refusing to copy from a linked folder")
    skill = (config.skills_dir / TARGET_SKILL / "SKILL.md").read_bytes()
    traces = {}
    for repeat in range(1, config.eval_repeats + 1):
        for task in tasks:
            if task.kind != TRIAGE:
                continue
            path = _trace(search_dir, repeat, task.id)
            start = next(
                e for e in read_jsonl(path) if e["event"] == "run_start")
            if start["skill_hash"] != hashlib.sha256(skill).hexdigest():
                raise ConfigError("a trace used another version of the skill")
            traces[f"r{repeat}_{task.id}.jsonl"] = path.read_bytes()
    return summary, skill, traces


def _scores(summary):
    """Return the scores in the layout ``meta/target.md`` gives."""
    metrics = summary["metrics"]
    accuracy = metrics["triage_accuracy"]
    return {
        "search": {
            "mean": accuracy["mean"],
            "stdev": accuracy["stdev"],
            "runs": accuracy["runs"],
            "per_field": {
                field: metrics[f"{field}_accuracy"]["mean"]
                for field in ("category", "priority", "needs_reply")},
            "tasks": summary["tasks_per_repeat"],
        },
        # A guard with no task to measure it is recorded as null.
        "guards": {
            name: (
                None if metrics[metric] is None
                else metrics[metric]["mean"])
            for name, metric in _GUARDS},
    }


def _notes(eval_id, scores, skill):
    """Return the candidate's notes."""
    search = scores["search"]
    runs = ", ".join(f"{value:.1%}" for value in search["runs"])
    return (
        "# Candidate 0: triage skill as of M5\n\n"
        f"- **Evaluation:** `{eval_id}`\n"
        f"- **Skill hash:** `{hashlib.sha256(skill).hexdigest()}`\n"
        "- **How it was measured:** the triage worker run directly, one "
        f"email per run, {len(search['runs'])} repeats of "
        f"{search['tasks']} search tasks. Measure later candidates the "
        "same way.\n"
        f"- **Triage accuracy:** {search['mean']:.1%} (repeats: {runs})\n\n"
        "These are not the orchestrated scores in `REPORT.md`. There is "
        "no hypothesis: nothing was changed.\n")


def write_candidate(config, eval_id):
    """Write ``cand_000`` from one worker evaluation."""
    if ARCHIVE_DIR not in config.allowed_write_dirs:
        raise ConfigError(f"{ARCHIVE_DIR} is not an allowed write directory")
    target = config.root / ARCHIVE_DIR / CANDIDATE
    if target.exists():
        raise ConfigError(f"{CANDIDATE} exists; it is never overwritten")
    # Everything is checked and read before anything is written.
    summary, skill, traces = _collect(
        config, config.root / OUTPUT_DIR / eval_id)
    scores = _scores(summary)
    (target / "traces").mkdir(parents=True)
    for name, data in traces.items():
        (target / "traces" / name).write_bytes(data)
    (target / "SKILL.md").write_bytes(skill)
    (target / "scores.json").write_text(
        json.dumps(scores, indent=2) + "\n", encoding="utf-8")
    (target / "NOTES.md").write_text(
        _notes(eval_id, scores, skill), encoding="utf-8")
    return len(traces)


def main(argv=None, config=None):
    """Write the candidate; exit 1 if anything is not as expected."""
    parser = argparse.ArgumentParser(prog="python -m evals.archive")
    parser.add_argument("eval_id")
    args = parser.parse_args(argv)
    try:
        config = load_config() if config is None else config
        count = write_candidate(config, args.eval_id)
    except HarnessError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    print(f"wrote {ARCHIVE_DIR}/{CANDIDATE}/ with {count} traces")
    return 0


if __name__ == "__main__":
    sys.exit(main())
