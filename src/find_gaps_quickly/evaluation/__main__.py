"""Runs the accuracy test. Only for developers of this tool.

Get the answers and old code:
    uv run python -m find_gaps_quickly.evaluation prepare benchmarks/inventree.json
Score a file of predictions:
    uv run python -m find_gaps_quickly.evaluation score benchmarks/inventree.json FILE
Measure how long a scan takes:
    uv run python -m find_gaps_quickly.evaluation speed FOLDER
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from find_gaps_quickly.evaluation.features import (
    BenchmarkError,
    Group,
    answers_path,
    load_answers,
    load_questions,
    save_answers,
)
from find_gaps_quickly.evaluation.history import History
from find_gaps_quickly.evaluation.score_report import score_report
from find_gaps_quickly.evaluation.scoring import load_predictions
from find_gaps_quickly.evaluation.speed import measure_scan
from find_gaps_quickly.storage import MapError


def prepare(questions_path: Path, folder: Path, address: str | None = None) -> str:
    """Find the answers, then save the code from before each feature."""
    benchmark = load_questions(questions_path)
    home = folder / benchmark.repository.replace("/", "-")
    history = History.download(
        address or f"https://github.com/{benchmark.repository}.git",
        home / "history.git",
    )
    answers = history.find_answers([q.pull_request for q in benchmark.questions])

    saved_at = answers_path(questions_path)
    if not saved_at.exists():
        save_answers(saved_at, answers)
    elif load_answers(saved_at) != {a.pull_request: a for a in answers}:
        raise BenchmarkError(f"{saved_at} does not match the Git history")

    for answer in answers:
        history.save_code(
            answer.commit_before, home / "before" / str(answer.pull_request)
        )
    to_find = sum(len(answer.files_to_find) for answer in answers)
    return (
        f"Questions      {len(answers)}\n"
        f"Files to find  {to_find}\n"
        f"Answers        {saved_at}\n"
        f"Old code       {home / 'before'}"
    )


def score_file(questions_path: Path, predictions_path: Path, group: Group) -> str:
    """Score a file of predictions. Practice questions also get details."""
    tool, predictions = load_predictions(predictions_path)
    return score_report(
        tool,
        group,
        load_questions(questions_path).questions,
        load_answers(answers_path(questions_path)),
        predictions,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m find_gaps_quickly.evaluation",
        description="Measure how well a tool predicts which files a feature changes.",
    )
    commands = parser.add_subparsers(title="commands", metavar="", required=True)

    get = commands.add_parser("prepare", help="get the answers and the old code")
    get.add_argument("questions", type=Path, help="the file with the questions")
    get.add_argument(
        "--folder",
        type=Path,
        default=Path.home() / ".find-gaps-quickly" / "benchmarks",
        help="where to save the old code (default: in your home folder)",
    )
    get.set_defaults(run=lambda options: prepare(options.questions, options.folder))

    mark = commands.add_parser("score", help="score a file of predictions")
    mark.add_argument("questions", type=Path, help="the file with the questions")
    mark.add_argument("predictions", type=Path, help="the file with the predictions")
    mark.add_argument(
        "--final",
        dest="group",
        action="store_const",
        const=Group.FINAL,
        default=Group.PRACTICE,
        help="score the final questions. Do not use this while improving a tool",
    )
    mark.set_defaults(
        run=lambda options: score_file(
            options.questions, options.predictions, options.group
        )
    )

    speed = commands.add_parser("speed", help="measure how long a scan takes")
    speed.add_argument("folder", type=Path, help="the project to scan")
    speed.add_argument("--runs", type=int, default=5, help="scans of each kind")
    speed.set_defaults(run=lambda options: measure_scan(options.folder, options.runs))

    options = parser.parse_args(argv)
    try:
        print(options.run(options))
    except (BenchmarkError, MapError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
