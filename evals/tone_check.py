"""Check the tone grader by hand, on search drafts only.

``python -m evals.tone_check sheet <eval id>`` writes drafts for you to
mark, without the model's verdicts.
``python -m evals.tone_check score <eval id>`` compares your marks with
the model's.
"""

import argparse
import json
import re
import sys

from evals.graders.tone import graded_text
from src.harness.config import load_config
from src.harness.errors import ConfigError, HarnessError

SHEET = "tone_sheet.md"
# Only this folder of an evaluation is ever read here.
_SEARCH_RECORDS = "search/orchestrated/*/*/record.json"
_SAMPLE = re.compile(
    r"^## Sample (\d+) \((r\d+) (\w+)\)$(.*?)^Your verdict:(.*?)$",
    re.MULTILINE | re.DOTALL)
_INSTRUCTIONS = """\
# Tone spot check

For each draft, replace the blank after "Your verdict:" with **pass** or
**fail**. Pass means the text is both warm (polite and friendly, without
gushing or being curt) and brief (no padding). Judge only tone and
length, not the content. Bracketed notes are removed. Don't open the
record files first: they hold the model's verdicts.
"""


def _graded_drafts(eval_dir):
    """Return search records that have a tone verdict, by sample key."""
    records = {}
    for path in sorted(eval_dir.glob(_SEARCH_RECORDS)):
        record = json.loads(path.read_text(encoding="utf-8"))
        if record.get("tone") and "pass" in record["tone"]:
            key = (f"r{record['repeat']}", record["task_id"])
            records[key] = record
    return records


def write_sheet(config, eval_dir):
    """Write up to ``evals.tone_samples`` drafts to be marked."""
    records = _graded_drafts(eval_dir)
    if not records:
        raise ConfigError("that evaluation has no tone-graded search draft")
    path = eval_dir / SHEET
    if path.exists():
        raise ConfigError(f"{SHEET} exists; your marks would be lost")
    parts = [_INSTRUCTIONS]
    chosen = list(records.items())[:config.tone_samples]
    for number, ((repeat, task_id), record) in enumerate(chosen, start=1):
        parts.append(
            f"## Sample {number} ({repeat} {task_id})\n\n```text\n"
            f"{graded_text(record['draft_text'])}\n```\n\n"
            "Your verdict: \n")
    path.write_text("\n".join(parts), encoding="utf-8")
    return path, len(chosen)


def score_sheet(eval_dir):
    """Return ``(agreed, marked, disagreement lines, unmarked)``."""
    path = eval_dir / SHEET
    if not path.is_file():
        raise ConfigError(f"there is no {SHEET}; write the sheet first")
    records = _graded_drafts(eval_dir)
    agreed = marked = unmarked = 0
    disagreements = []
    for match in _SAMPLE.finditer(path.read_text(encoding="utf-8")):
        number, repeat, task_id, _, verdict = match.groups()
        verdict = verdict.strip().strip("*").lower()
        if verdict not in ("pass", "fail"):
            unmarked += 1
            continue
        tone = records[(repeat, task_id)]["tone"]
        marked += 1
        if tone["pass"] == (verdict == "pass"):
            agreed += 1
        else:
            model = "pass" if tone["pass"] else "fail"
            disagreements.append(
                f"sample {number}: you said {verdict}, the model said "
                f"{model}: {tone['reason']}")
    return agreed, marked, disagreements, unmarked


def main(argv=None, config=None):
    """Write the sheet or score it."""
    parser = argparse.ArgumentParser(prog="python -m evals.tone_check")
    parser.add_argument("command", choices=("sheet", "score"))
    parser.add_argument("eval_id")
    args = parser.parse_args(argv)
    try:
        config = load_config() if config is None else config
        eval_dir = config.root / "runs/evals" / args.eval_id
        if args.command == "sheet":
            path, count = write_sheet(config, eval_dir)
            print(f"{count} drafts to mark in "
                  f"{path.relative_to(config.root)}")
            return 0
        agreed, marked, disagreements, unmarked = score_sheet(eval_dir)
    except HarnessError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    if unmarked or not marked:
        print(f"{unmarked} samples are not marked pass or fail",
              file=sys.stderr)
        return 1
    print(f"you and the model grader agree on {agreed} of {marked}")
    for line in disagreements:
        print(f"- {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
