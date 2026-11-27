"""The M1 baseline: the original code at its tag, triage only.

Only these two kinds of process are started: read-only git commands to
copy the old code, and ``baseline_driver.py`` to run it. The copy never
includes ``evals/``.
"""

import shutil
import subprocess
import sys
from pathlib import Path

from evals.world import write_records
from src.harness.errors import ConfigError

DRIVER = Path(__file__).with_name("baseline_driver.py")
# What the old triage needs to run.
CODE_PATHS = ("src", "config", "contracts", "memory", "data/fixtures")


def _git(repo, *args):
    """Return the output of one read-only git command."""
    try:
        return subprocess.run(
            ["git", *args], cwd=repo, capture_output=True,
            check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ConfigError(
            f"git {args[0]} failed: {type(exc).__name__}") from exc


def extract_code(config, target, repo):
    """Copy the code at the baseline tag from ``repo`` into ``target``.

    Fails if the tag no longer points at the recorded commit.
    """
    commit = _git(
        repo, "rev-parse",
        f"{config.baseline_tag}^{{commit}}").decode().strip()
    if commit != config.baseline_commit:
        raise ConfigError(
            f"{config.baseline_tag} points at {commit}, not at "
            f"evals.baseline_commit")
    listing = _git(
        repo, "ls-tree", "-r", "--name-only", commit, "--", *CODE_PATHS)
    for name in listing.decode().splitlines():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_git(repo, "show", f"{commit}:{name}"))


def launch_driver(root, cost_cap, api_key):
    """Run the driver; the key goes through standard input only."""
    subprocess.run(
        [sys.executable, "-I", str(DRIVER), str(root), str(cost_cap)],
        input=api_key, capture_output=True, text=True, check=False)


def run_baseline(config, task, root, code_dir, launch):
    """Run the old triage on the task's one email in a fresh copy.

    ``launch`` takes the copy and the cost cap. If it leaves no log,
    the record shows that the run did not finish.
    """
    shutil.copytree(code_dir, root)
    write_records(root / "data/fixtures", task, config.today)
    launch(root, config.eval_max_cost_usd_per_task)
