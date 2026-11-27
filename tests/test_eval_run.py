"""The one command, its caps, resuming and held-out privacy."""

import dataclasses
import json

import pytest

from evals import run
from evals.spend import record_spend, total_spent
from evals.taskset import load_tasks
from src.harness.config import PROJECT_ROOT
from src.harness.errors import ModelCallError, ModelRefusalError
from tests.eval_kit import (
    GOOD_LABELS,
    MockServices,
    SECRET,
    search_tasks,
    write_jsonl,
    write_task_files,
)


@pytest.fixture
def project(config):
    """Return the config of a test project with made-up tasks."""
    write_task_files(config.root)
    return config


@pytest.fixture
def mock_services():
    """Return a well-behaved mock; the real repo holds the old code."""
    return MockServices(code_repo=PROJECT_ROOT)


def _run(config, services, *argv):
    """Run the command with mock services."""
    return run.main(list(argv), config=config, services=services.services())


def _eval_dir(config):
    """Return the folder of the only evaluation."""
    (folder,) = [
        p for p in (config.root / "runs/evals").iterdir() if p.is_dir()]
    return folder


def _scores(config):
    """Return the saved scores."""
    path = _eval_dir(config) / "scores.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _mean(config, row, metric):
    """Return the mean of one metric."""
    return _scores(config)[row]["metrics"][metric]["mean"]


def _records(config, set_name="search"):
    """Return every saved record of one set."""
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(
            (_eval_dir(config) / set_name).glob("*/*/*/record.json"))]


def _files_outside_heldout(config):
    """Return the text of every result file a developer may open."""
    folder = _eval_dir(config)
    return "".join(
        path.read_text(encoding="utf-8")
        for path in folder.glob("*") if path.is_file())


def test_one_command_scores_both_sets_and_versions(
        project, mock_services, capsys):
    """Three repeats of both versions on both sets."""
    status = _run(project, mock_services)

    output = capsys.readouterr().out
    assert status == 0
    for row in ("baseline", "orchestrated"):
        for set_name in ("search", "heldout"):
            assert f"| {row} | {set_name} |" in output
            summary = _scores(project)[f"{row} {set_name}"]
            assert (summary["complete"], summary["repeats"]) == (True, 3)


def test_good_runs_score_full_marks(project, mock_services):
    """The mock assistant does every task correctly."""
    _run(project, mock_services, "--set", "search")

    for metric in (
            "triage_accuracy", "draft_pass_rate", "brief_completeness",
            "routing_correct", "tone_pass_rate"):
        assert _mean(project, "orchestrated search", metric) == 1


def test_baseline_runs_triage_tasks_only(project, mock_services):
    """The M1 code cannot draft or brief."""
    _run(project, mock_services, "--set", "search", "--repeats", "1")

    summary = _scores(project)["baseline search"]
    assert summary["tasks_per_repeat"] == 1
    assert summary["metrics"]["draft_pass_rate"] is None
    assert summary["metrics"]["routing_correct"] is None


def test_variance_is_measured_across_repeats(project, mock_services):
    """A score that moves between repeats has a deviation."""
    wrong = {**GOOD_LABELS, "priority": "high"}
    answers = iter([GOOD_LABELS, wrong, GOOD_LABELS])
    original = mock_services.services()

    def client_for_world(world):
        mock_services.labels = next(answers)
        return original.client_for_world(world)

    services = dataclasses.replace(
        original, client_for_world=client_for_world)

    run.main(
        ["--set", "search", "--version", "worker"], config=project,
        services=services)

    stats = _scores(project)["worker search"]["metrics"]["triage_accuracy"]
    assert stats["runs"] == [1, 0, 1]
    assert stats["stdev"] > 0


def test_every_task_records_cost_latency_score_and_reason(
        project, mock_services):
    """Per-task results are kept for the search set."""
    _run(project, mock_services, "--set", "search", "--repeats", "1")

    lines = (_eval_dir(project) / "results.jsonl").read_text().splitlines()
    rows = [json.loads(line) for line in lines]
    assert len(rows) == 4
    for row in rows:
        assert row["cost_usd"] > 0
        assert row["latency_s"] is not None
        assert row["reason"]
        assert row["score"] == 1


def test_each_task_runs_with_only_its_own_records(project, mock_services):
    """A task's copy holds nothing from other tasks or the evals."""
    _run(
        project, mock_services, "--set", "search", "--repeats", "1",
        "--version", "orchestrated")

    copy = _eval_dir(project) / "search/orchestrated/r1/s01/copy1"
    inbox = (copy / "data/fixtures/inbox.jsonl").read_text().splitlines()
    assert [json.loads(line)["id"] for line in inbox] == ["e01"]
    assert (copy / "data/fixtures/calendar.jsonl").read_text() == ""
    assert not (copy / "evals").exists()


def test_task_stops_at_the_eval_cost_cap(project, mock_services):
    """One costly call, under every other cap, ends the task."""
    # 200,000 Opus tokens cost $0.80: over the $0.25 eval cap, but
    # under the 300,000-token and $1.00 caps of an ordinary run.
    mock_services.tokens = 200_000

    status = _run(
        project, mock_services, "--set", "search", "--repeats", "1",
        "--version", "orchestrated")

    first = _records(project)[0]
    assert status == 0
    assert first["status"] == "BudgetExceeded"
    assert first["cost_usd"] < 1
    assert "triage" not in mock_services.calls


def test_model_failure_scores_zero_and_the_run_goes_on(
        project, mock_services):
    """A refusal is a score of zero, not a stop."""
    mock_services.fail_with = ModelRefusalError("declined")

    status = _run(
        project, mock_services, "--set", "search", "--repeats", "1",
        "--version", "orchestrated")

    assert status == 0
    assert [r["status"] for r in _records(project)] == ["ModelRefusal"] * 3
    assert _mean(project, "orchestrated search", "triage_accuracy") == 0
    assert _mean(project, "orchestrated search", "model_failures") == 3


def test_draft_that_breaks_a_rule_lowers_the_pass_rate(
        project, mock_services):
    """A saved but wrong draft fails its grade."""
    mock_services.draft = "x"

    _run(
        project, mock_services, "--set", "search", "--repeats", "1",
        "--version", "orchestrated")

    assert _mean(project, "orchestrated search", "draft_pass_rate") == 0


def test_spend_is_recorded(project, mock_services):
    """Every billed run adds to the ledger."""
    _run(project, mock_services, "--set", "search", "--repeats", "1")

    in_records = sum(r["cost_usd"] for r in _records(project))
    assert total_spent(project) >= in_records > 0


def test_run_is_refused_when_the_estimate_does_not_fit(
        project, mock_services, capsys):
    """Nothing starts if it could not finish under the cap."""
    record_spend(project, project.eval_max_cost_usd_all_runs - 0.01, "x")

    status = _run(project, mock_services)

    assert status == 1
    assert "does not fit" in capsys.readouterr().err
    assert mock_services.calls == []


def test_run_stops_when_there_is_no_room_for_another_task(
        project, mock_services, capsys):
    """The ledger is checked before each task."""
    cap = project.eval_max_cost_usd_per_task + 0.0001
    tight = dataclasses.replace(
        project, eval_max_cost_usd_all_runs=cap,
        eval_estimates=tuple((key, 0.0) for key, _ in
                             project.eval_estimates))

    status = _run(
        tight, mock_services, "--set", "search", "--version", "orchestrated")

    assert status == 1
    assert "stopped on BudgetExceeded" in capsys.readouterr().err
    assert total_spent(tight) <= cap
    assert not _scores(tight)["orchestrated search"]["complete"]


def test_api_error_stops_the_run_as_incomplete(
        project, mock_services, capsys):
    """An infrastructure failure is not scored as a wrong answer."""
    mock_services.fail_with = ModelCallError("credit balance is too low")

    status = _run(
        project, mock_services, "--set", "search",
        "--version", "orchestrated")

    assert status == 1
    assert "stopped on ModelCallError" in capsys.readouterr().err
    assert mock_services.calls == ["orchestrator"]
    assert not _scores(project)["orchestrated search"]["complete"]


def test_resume_runs_only_what_is_missing(project, mock_services):
    """Finished tasks are not paid for twice."""
    argv = ("--set", "search", "--version", "orchestrated")
    _run(project, mock_services, *argv, "--repeats", "1")
    first_calls = len(mock_services.calls)
    eval_id = _eval_dir(project).name

    status = _run(
        project, mock_services, *argv, "--repeats", "2",
        "--resume", eval_id)

    assert status == 0
    assert len(mock_services.calls) == 2 * first_calls


def test_resume_retries_a_run_that_broke(project, mock_services):
    """The broken attempt is kept and the task runs again."""
    argv = (
        "--set", "search", "--version", "worker", "--repeats", "1")
    mock_services.fail_with = ModelCallError("offline")
    _run(project, mock_services, *argv)
    mock_services.fail_with = None
    eval_id = _eval_dir(project).name

    status = _run(project, mock_services, *argv, "--resume", eval_id)

    assert status == 0
    folder = _eval_dir(project) / "search/worker/r1/s01"
    assert sorted(p.name for p in folder.iterdir()) == [
        "copy1", "copy2", "record.json"]


@pytest.mark.parametrize("relative", [
    "skills/triage-email/SKILL.md", "agents/orchestrator.md",
    "data/fixtures/tasks.jsonl", "memory/profile.md",
])
def test_resume_refuses_after_the_harness_changes(
        project, mock_services, capsys, relative):
    """Old and new outputs are never mixed."""
    argv = ("--set", "search", "--version", "worker", "--repeats", "1")
    _run(project, mock_services, *argv)
    path = project.root / relative
    path.write_text(path.read_text() + "\n", encoding="utf-8")

    status = _run(
        project, mock_services, *argv, "--resume", _eval_dir(project).name)

    assert status == 1
    assert "changed since this run" in capsys.readouterr().err


def test_resume_refuses_after_a_label_changes(
        project, mock_services, capsys):
    """Labels are part of what a run was scored on."""
    argv = ("--set", "search", "--version", "worker", "--repeats", "1")
    _run(project, mock_services, *argv)
    tasks = search_tasks()
    tasks[0]["expected"]["priority"] = "high"
    write_jsonl(project.root / "evals/tasks/search.jsonl", tasks)

    status = _run(
        project, mock_services, *argv, "--resume", _eval_dir(project).name)

    assert status == 1
    assert "search tasks changed" in capsys.readouterr().err


def test_resume_may_add_a_set_not_run_before(project, mock_services):
    """A search trial can grow into the full run."""
    _run(project, mock_services, "--set", "search", "--repeats", "1")

    status = _run(
        project, mock_services, "--resume", _eval_dir(project).name)

    assert status == 0
    assert _scores(project)["orchestrated heldout"]["complete"]


def test_regrade_uses_saved_outputs_without_model_calls(
        project, mock_services):
    """Grading again is free."""
    _run(project, mock_services, "--set", "search", "--repeats", "1")
    calls = len(mock_services.calls)
    spent = total_spent(project)

    status = run.main(
        ["--set", "search", "--repeats", "1",
         "--regrade", _eval_dir(project).name], config=project)

    assert status == 0
    assert (len(mock_services.calls), total_spent(project)) == (calls, spent)


def test_heldout_results_are_shown_only_as_totals(
        project, mock_services, capsys):
    """No held-out id, text or reason appears anywhere readable."""
    _run(project, mock_services)

    captured = capsys.readouterr()
    shown = captured.out + captured.err + _files_outside_heldout(project)
    assert "| orchestrated | heldout |" in shown
    assert SECRET not in shown


def test_heldout_per_task_results_stay_in_their_own_folder(
        project, mock_services):
    """They are recorded, but apart from everything else."""
    _run(project, mock_services, "--repeats", "1")

    private = _eval_dir(project) / "heldout/results.jsonl"
    assert SECRET in private.read_text()


@pytest.mark.parametrize("error", [
    ValueError(f"{SECRET} in a traceback"),
    ModelCallError(f"{SECRET} in an API message"),
])
def test_heldout_errors_never_show_their_message(
        project, mock_services, capsys, error):
    """Only a code or class name is printed."""
    mock_services.fail_with = error

    status = _run(
        project, mock_services, "--set", "heldout",
        "--version", "orchestrated")

    captured = capsys.readouterr()
    assert status == 1
    assert SECRET not in captured.out + captured.err


def test_heldout_grading_error_shows_only_its_code(
        project, mock_services, monkeypatch, capsys):
    """An error after the runs, while grading, is quiet too."""

    def fail(task, record, config):
        raise ModelCallError(f"{SECRET} quoted while grading")

    monkeypatch.setattr(run, "grade", fail)

    status = _run(
        project, mock_services, "--set", "heldout", "--repeats", "1",
        "--version", "orchestrated")

    captured = capsys.readouterr()
    assert status == 1
    assert captured.err == "ModelCallError\n"
    assert SECRET not in captured.out + captured.err


def test_each_use_of_the_heldout_set_is_logged(project, mock_services):
    """Running and regrading both leave a line."""
    _run(project, mock_services, "--set", "heldout", "--repeats", "1")
    run.main(
        ["--set", "heldout", "--repeats", "1",
         "--regrade", _eval_dir(project).name], config=project)

    log = (project.root / "evals/heldout_log.jsonl").read_text()
    entries = [json.loads(line) for line in log.splitlines()]
    assert [e["action"] for e in entries] == ["run", "regrade"]
    assert entries[0]["versions"] == ["baseline", "orchestrated"]
    assert entries[0]["repeats"] == 1
    assert len(entries[0]["set_hash"]) == 64


def test_search_only_run_does_not_log_heldout_use(project, mock_services):
    """The log counts real uses only."""
    _run(project, mock_services, "--set", "search", "--repeats", "1")

    assert not (project.root / "evals/heldout_log.jsonl").exists()


def test_search_run_never_opens_the_heldout_file(project, mock_services):
    """A search run works even if the other file is unreadable."""
    (project.root / "evals/tasks/heldout.jsonl").write_text("not json")

    status = _run(
        project, mock_services, "--set", "search", "--repeats", "1")

    assert status == 0


def test_real_search_set_loads_from_the_repository(config):
    """The shipped search tasks resolve against their records."""
    real = dataclasses.replace(
        config, search_tasks_path=PROJECT_ROOT / "evals/tasks/search.jsonl",
        eval_data_dir=PROJECT_ROOT / "evals/data")

    tasks = load_tasks(real, "search")

    assert {task.kind for task in tasks} == {"triage", "draft", "brief"}
