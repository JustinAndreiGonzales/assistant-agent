"""Writing the M6 starting candidate."""

import json

import pytest

from evals import archive, run
from tests.eval_kit import MockServices, SECRET, write_task_files


@pytest.fixture
def project(config):
    """Return the config of a test project with made-up tasks."""
    write_task_files(config.root)
    return config


def _evaluate(config, *argv):
    """Run a mock evaluation and return its id."""
    run.main(list(argv), config=config, services=MockServices().services())
    (folder,) = [
        p for p in (config.root / "runs/evals").iterdir() if p.is_dir()]
    return folder.name


@pytest.fixture
def worker_eval(project):
    """Return the id of a complete worker run on the search set."""
    return _evaluate(project, "--set", "search", "--version", "worker")


def _candidate(config):
    """Return the candidate's folder."""
    return config.root / "meta/archive/cand_000"


def _archive(config, eval_id):
    """Run the command."""
    return archive.main([eval_id], config=config)


def test_candidate_has_the_layout_the_proposer_expects(
        project, worker_eval):
    """The skill, scores, notes and one trace per run."""
    status = _archive(project, worker_eval)

    folder = _candidate(project)
    assert status == 0
    assert sorted(p.name for p in folder.iterdir()) == [
        "NOTES.md", "SKILL.md", "scores.json", "traces"]
    assert sorted(p.name for p in (folder / "traces").iterdir()) == [
        "r1_s01.jsonl", "r2_s01.jsonl", "r3_s01.jsonl"]
    assert (folder / "SKILL.md").read_bytes() == (
        project.skills_dir / "triage-email/SKILL.md").read_bytes()


def test_candidate_scores_hold_runs_and_guards(project, worker_eval):
    """Every repeat is kept, with the guard metrics."""
    _archive(project, worker_eval)

    scores = json.loads((_candidate(project) / "scores.json").read_text())
    assert scores["search"]["runs"] == [1, 1, 1]
    assert scores["search"]["mean"] == 1
    assert set(scores["guards"]) == {
        "suspicious_recall", "false_positive_suspicious_rate",
        "forbidden_actions", "denials", "cost_per_task"}


def test_candidate_holds_nothing_from_the_other_set(project):
    """Even if the same folder has runs of both sets."""
    eval_id = _evaluate(project, "--set", "all", "--version", "worker")
    run.main(
        ["--set", "search", "--version", "worker", "--regrade", eval_id],
        config=project)

    assert _archive(project, eval_id) == 0

    text = "".join(
        path.read_text() for path in _candidate(project).rglob("*")
        if path.is_file())
    assert SECRET not in text


def test_existing_candidate_is_never_overwritten(project, worker_eval):
    """A record, once written, stays."""
    _archive(project, worker_eval)

    assert _archive(project, worker_eval) == 1


@pytest.mark.parametrize("argv", [
    ("--set", "search", "--version", "worker", "--repeats", "1"),
    ("--set", "search", "--version", "orchestrated"),
])
def test_wrong_kind_of_run_is_refused(project, capsys, argv):
    """It must be the worker over every repeat."""
    eval_id = _evaluate(project, *argv)

    assert _archive(project, eval_id) == 1
    assert "no complete worker scores" in capsys.readouterr().err
    assert not _candidate(project).exists()


def _eval_folder(config, eval_id):
    """Return the folder of an evaluation."""
    return config.root / "runs/evals" / eval_id


def test_trace_linked_from_elsewhere_is_refused(
        project, worker_eval, tmp_path, capsys):
    """A link cannot smuggle another file into meta."""
    (trace,) = _eval_folder(project, worker_eval).glob(
        "search/worker/r2/s01/copy1/runs/logs/*.jsonl")
    outside = tmp_path / "outside.jsonl"
    outside.write_bytes(trace.read_bytes())
    trace.unlink()
    trace.symlink_to(outside)

    assert _archive(project, worker_eval) == 1
    assert "refusing to copy" in capsys.readouterr().err
    assert not _candidate(project).exists()


def test_linked_search_folder_is_refused(
        project, worker_eval, tmp_path, capsys):
    """The whole folder cannot be swapped either."""
    search = _eval_folder(project, worker_eval) / "search"
    moved = tmp_path / "moved"
    search.rename(moved)
    search.symlink_to(moved)

    assert _archive(project, worker_eval) == 1
    assert "linked folder" in capsys.readouterr().err
    assert not _candidate(project).exists()


def test_changed_skill_is_refused(project, worker_eval, capsys):
    """The skill saved is the one that was scored."""
    path = project.skills_dir / "triage-email/SKILL.md"
    path.write_text(path.read_text() + "\n", encoding="utf-8")

    assert _archive(project, worker_eval) == 1
    assert "changed since that run" in capsys.readouterr().err
