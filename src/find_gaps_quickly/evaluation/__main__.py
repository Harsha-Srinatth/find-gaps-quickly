"""Gets everything the accuracy test needs. Only for developers of this tool.

Run: uv run python -m find_gaps_quickly.evaluation benchmarks/inventree.json
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from find_gaps_quickly.evaluation.features import (
    BenchmarkError,
    answers_path,
    load_answers,
    load_questions,
    save_answers,
)
from find_gaps_quickly.evaluation.history import History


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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m find_gaps_quickly.evaluation",
        description="Get the answers and old code for the accuracy test.",
    )
    parser.add_argument("questions", type=Path, help="the file with the questions")
    parser.add_argument(
        "--folder",
        type=Path,
        default=Path.home() / ".find-gaps-quickly" / "benchmarks",
        help="where to save the old code (default: in your home folder)",
    )
    options = parser.parse_args(argv)
    try:
        print(prepare(options.questions, options.folder))
    except (BenchmarkError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
