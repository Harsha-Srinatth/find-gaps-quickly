"""Runs the accuracy test. Only for developers of this tool.

Get the answers and old code:
    uv run python -m find_gaps_quickly.evaluation prepare benchmarks/inventree.json
Let a tool answer the practice questions:
    uv run python -m find_gaps_quickly.evaluation predict benchmarks/inventree.json FILE
Score a file of predictions:
    uv run python -m find_gaps_quickly.evaluation score benchmarks/inventree.json FILE
Compare several tools, with the baseline last:
    uv run python -m find_gaps_quickly.evaluation compare benchmarks/inventree.json A B
Measure how long a scan takes:
    uv run python -m find_gaps_quickly.evaluation speed FOLDER
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from find_gaps_quickly.ai.base import AIError
from find_gaps_quickly.ai.claude_api import ClaudeAPI
from find_gaps_quickly.ai.claude_code import ClaudeCode
from find_gaps_quickly.evaluation.comparison import comparison_report
from find_gaps_quickly.evaluation.features import (
    BenchmarkError,
    Group,
    answers_path,
    load_answers,
    load_questions,
    save_answers,
)
from find_gaps_quickly.evaluation.history import History
from find_gaps_quickly.evaluation.predict import (
    Tool,
    agent_tool,
    claude_code_map_tool,
    design_tool,
    explorer_tool,
    keyword_tool,
    predict,
)
from find_gaps_quickly.evaluation.score_report import score_report
from find_gaps_quickly.evaluation.scoring import load_predictions
from find_gaps_quickly.evaluation.speed import measure_scan
from find_gaps_quickly.storage import MapError

AI_TOOLS = ("agent", "api-tools", "claude-code", "claude-code-map", "design")
API_TOOLS = ("agent", "api-tools", "design")  # these can use an API key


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


def score_file(
    questions_path: Path,
    predictions_path: Path,
    group: Group,
    first: int | None = None,
) -> str:
    """Score a file of predictions. Practice questions also get details."""
    tool, predictions = load_predictions(predictions_path)
    return score_report(
        tool,
        group,
        load_questions(questions_path).questions,
        load_answers(answers_path(questions_path)),
        predictions,
        first,
    )


def compare_files(
    questions_path: Path,
    predictions_paths: Sequence[Path],
    group: Group,
    first: int | None = None,
) -> str:
    """Score several tools on the same questions, side by side."""
    return comparison_report(
        group,
        load_questions(questions_path).questions,
        load_answers(answers_path(questions_path)),
        [load_predictions(path) for path in predictions_paths],
        first,
    )


def _predict(options: argparse.Namespace) -> str:
    if options.limit < 1:
        raise BenchmarkError("--limit must be 1 or more")
    _check_tool(options)
    model = None
    if options.tool in AI_TOOLS:
        model = (ClaudeAPI if options.api else ClaudeCode)(options.model)
    name, tool = _choose_tool(options, model)
    if options.output.exists() and not options.resume:
        # Only free answers of this same tool may be replaced.
        saved_name, _ = load_predictions(options.output)
        if saved_name != name or options.tool in AI_TOOLS:
            raise BenchmarkError(
                f"{options.output} already has predictions of {saved_name}. "
                "Continue the same tool with --resume, or choose another name."
            )
    if model:
        print(f"Sending the old code to {model.provider} ...", file=sys.stderr)
    try:
        return predict(
            options.questions,
            options.folder,
            options.group,
            name,
            tool,
            options.output,
            options.resume,
            options.first,
        )
    finally:
        if options.api:  # also the questions without an answer cost money
            print(model.spent(), file=sys.stderr)


def _check_first(options: argparse.Namespace) -> None:
    first = getattr(options, "first", None)
    if first is None:
        return
    if first < 1:
        raise BenchmarkError("--first must be 1 or more")
    if options.group is Group.FINAL:
        # A score for only a few final questions says too much about the answers.
        raise BenchmarkError("--first cannot be used with --final")


def _check_tool(options: argparse.Namespace) -> None:
    if options.api and options.tool not in API_TOOLS:
        raise BenchmarkError(f"--tool {options.tool} cannot be used with --api")
    if options.tool == "api-tools" and not options.api:
        raise BenchmarkError("--tool api-tools needs --api, and costs money")
    if options.tool in AI_TOOLS and not options.model:
        raise BenchmarkError(f"--tool {options.tool} needs --model")


def _choose_tool(options: argparse.Namespace, model: Any) -> tuple[str, Tool]:
    """The name says which settings were used, so results are never mixed up."""
    model_name = f"{options.model}, API" if options.api else options.model
    match options.tool:
        case "keywords":
            return f"keywords, {options.limit} files", keyword_tool(options.limit)
        case "agent":
            return f"our agent, {model_name}", agent_tool(model)
        case "design":
            return f"our design command, {model_name}", design_tool(model)
        case "api-tools":
            return f"Claude with tool calls, {model_name}", explorer_tool(model)
        case "claude-code-map":
            name = f"Claude Code with our map, {model_name}"
            return name, claude_code_map_tool(model)
    return f"Claude Code alone, {model_name}", explorer_tool(model)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m find_gaps_quickly.evaluation",
        description="Measure how well a tool predicts which files a feature changes.",
    )
    commands = parser.add_subparsers(title="commands", metavar="", required=True)

    get = commands.add_parser("prepare", help="get the answers and the old code")
    get.add_argument("questions", type=Path, help="the file with the questions")
    get.set_defaults(run=lambda options: prepare(options.questions, options.folder))

    ask = commands.add_parser("predict", help="let a tool answer the questions")
    ask.add_argument("questions", type=Path, help="the file with the questions")
    ask.add_argument("output", type=Path, help="where to save the predictions")
    ask.add_argument(
        "--tool",
        choices=["keywords", *AI_TOOLS],
        default="keywords",
        help="which tool answers. All except the first use AI",
    )
    ask.add_argument("--model", help="the AI model, for the tools that use AI")
    ask.add_argument(
        "--api",
        action="store_true",
        help="use your own API key, which costs money for every question",
    )
    ask.add_argument(
        "--limit", type=int, default=10, help="files per question, without AI"
    )
    ask.add_argument(
        "--resume", action="store_true", help="keep the answers already in the file"
    )
    ask.set_defaults(run=_predict)

    for command in (get, ask):
        command.add_argument(
            "--folder",
            type=Path,
            default=Path.home() / ".find-gaps-quickly" / "benchmarks",
            help="where the old code is saved (default: in your home folder)",
        )

    mark = commands.add_parser("score", help="score a file of predictions")
    mark.add_argument("questions", type=Path, help="the file with the questions")
    mark.add_argument("predictions", type=Path, help="the file with the predictions")
    compare = commands.add_parser("compare", help="compare several tools")
    compare.add_argument("questions", type=Path, help="the file with the questions")
    compare.add_argument(
        "predictions", type=Path, nargs="+", help="one file of predictions per tool"
    )
    compare.set_defaults(
        run=lambda options: compare_files(
            options.questions, options.predictions, options.group, options.first
        )
    )

    for command in (ask, mark, compare):
        command.add_argument(
            "--final",
            dest="group",
            action="store_const",
            const=Group.FINAL,
            default=Group.PRACTICE,
            help="use the final questions. Never do this while improving a tool",
        )
        command.add_argument(
            "--first",
            type=int,
            metavar="N",
            help="use only the first N practice questions, for a small test",
        )
    mark.set_defaults(
        run=lambda options: score_file(
            options.questions, options.predictions, options.group, options.first
        )
    )

    speed = commands.add_parser("speed", help="measure how long a scan takes")
    speed.add_argument("folder", type=Path, help="the project to scan")
    speed.add_argument("--runs", type=int, default=5, help="scans of each kind")
    speed.set_defaults(run=lambda options: measure_scan(options.folder, options.runs))

    options = parser.parse_args(argv)
    try:
        _check_first(options)
        print(options.run(options))
    except (AIError, BenchmarkError, MapError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
