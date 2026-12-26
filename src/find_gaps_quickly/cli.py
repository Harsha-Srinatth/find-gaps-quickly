"""The command line: the first code that runs when a user types a command.

Keep this file thin. It reads what the user typed and calls the engine.
The real work belongs in other files, so a website or MCP server can reuse it.
"""

import argparse
import os
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path, PurePath

from find_gaps_quickly import engine, report
from find_gaps_quickly.ai.agent import find_affected_files
from find_gaps_quickly.ai.base import AIError, Explorer
from find_gaps_quickly.ai.claude_api import KEY_NAME, ClaudeAPI
from find_gaps_quickly.ai.claude_code import ClaudeCode
from find_gaps_quickly.ai.designer import design_feature, suggest_features
from find_gaps_quickly.design_report import design_report, suggestions_report
from find_gaps_quickly.search.keywords import rank_files
from find_gaps_quickly.start import PROBLEMS, start
from find_gaps_quickly.storage import MapError

PROGRAM_NAME = "find-gaps-quickly"


def build_parser() -> argparse.ArgumentParser:
    """Describe the commands and options the user can type."""
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description=(
            "Shows where an AI feature fits in an existing codebase "
            "and which files it affects. For now, it only reads Python projects."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{PROGRAM_NAME} {version(PROGRAM_NAME)}",
    )
    commands = parser.add_subparsers(title="commands", metavar="")

    start = commands.add_parser(
        "start",
        help="begin here: choose a project and ask questions about it",
        description=_start.__doc__,
    )
    start.add_argument(
        "project",
        nargs="?",
        help="a folder, or the link of a public GitHub project (asks if left out)",
    )
    start.add_argument(
        "--ai",
        metavar="MODEL",
        help="the Claude model to use (asks if left out)",
    )
    start.set_defaults(run=_start)

    scan = commands.add_parser(
        "scan", help="read a project and save its map", description=_scan.__doc__
    )
    scan.set_defaults(run=_scan)

    show = commands.add_parser(
        "show", help="show the saved map of a project", description=_show.__doc__
    )
    show.add_argument(
        "--file", metavar="PATH", help="show one file, such as shop/cart.py"
    )
    show.add_argument(
        "--all", action="store_true", help="show complete lists, not only the start"
    )
    show.set_defaults(run=_show)

    find = commands.add_parser(
        "find",
        help="list the files a new feature may affect",
        description=_find.__doc__,
    )
    find.set_defaults(run=_find)

    design = commands.add_parser(
        "design",
        help="let an AI design a new feature, with a picture from before and after",
        description=_design.__doc__,
    )
    design.set_defaults(run=_design)

    suggest = commands.add_parser(
        "suggest",
        help="let an AI suggest where AI could fit in the project",
        description=_suggest.__doc__,
    )
    suggest.set_defaults(run=_suggest)

    mcp = commands.add_parser(
        "mcp",
        help="let an AI app such as Claude Code use the saved map",
        description=_mcp.__doc__,
    )
    mcp.set_defaults(run=_mcp)

    for command in (scan, show, find, design, suggest, mcp):
        command.add_argument("folder", type=Path, help="the project folder")
        command.add_argument(
            "--map",
            type=Path,
            metavar="FILE",
            help="where the map is saved (default: a file in your home folder)",
        )

    for command in (find, design):
        command.add_argument(
            "feature", help="the feature, described in a sentence or two"
        )
    find.add_argument(
        "--limit", type=_at_least_one, default=10, help="how many files to list"
    )
    find.add_argument(
        "--ai",
        metavar="MODEL",
        help="let this Claude model look for the files. Sends parts of your code "
        "to Anthropic",
    )
    for command in (design, suggest):
        command.add_argument(
            "--ai",
            metavar="MODEL",
            required=True,
            help="the Claude model to use. Sends parts of your code to Anthropic",
        )
        command.add_argument(
            "--save",
            type=Path,
            metavar="FILE",
            help="also save the result as a new Markdown file, outside the project",
        )
    for command in (start, find, design, suggest):
        command.add_argument(
            "--api",
            action="store_true",
            help="use your own API key instead of Claude Code. Every question then "
            f"costs money. The key must be in {KEY_NAME}",
        )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command and return an exit code, where 0 means success.

    Tests pass `argv` directly. In normal use it is None, and argparse
    reads what the user typed in the terminal.
    """
    # Some Windows terminals cannot show every letter. Show a code instead.
    sys.stdout.reconfigure(errors="backslashreplace")
    parser = build_parser()
    options = parser.parse_args(argv)
    if "run" not in options:
        parser.print_help()
        return 0
    try:
        text = options.run(options)
        if text:
            print(text, flush=True)
    except BrokenPipeError:
        # The reader stopped early, as in "show . | head". That is not an error.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except PROBLEMS as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        about_scan = (
            " Nothing from this scan was saved." if options.run is _scan else ""
        )
        print(f"Stopped.{about_scan}", file=sys.stderr)
        return 130
    return 0


def _start(options: argparse.Namespace) -> str:
    """Choose a project, and ask questions about it step by step. A project from
    GitHub is downloaded to your home folder, and never run. Nothing is sent to an AI
    before you agree."""
    parser = build_parser()

    def run(command: list[str]) -> None:
        chosen = parser.parse_args(command)
        print(chosen.run(chosen), flush=True)

    start(options.project, options.ai, run, options.api)
    return ""


def _scan(options: argparse.Namespace) -> str:
    """Read a project and save its map. Only changed files are analysed again.
    The project itself is never changed."""
    map_path = options.map or engine.default_map_path(options.folder)
    with engine.open_map_to_update(options.folder, map_path) as code_map:
        print(f"Scanning {options.folder.resolve()} ...", file=sys.stderr)
        update = engine.update_map(options.folder, code_map)
        return report.scan_summary(code_map, update)


def _show(options: argparse.Namespace) -> str:
    """Show what the last scan found."""
    limit = None if options.all else report.SHORT_LIST
    map_path = options.map or engine.default_map_path(options.folder)
    with engine.open_map_to_read(options.folder, map_path) as code_map:
        if not options.file:
            return report.overview(code_map, limit)
        path = _path_in_map(options.file, options.folder)
        if path not in {file.path for file in code_map.files()}:
            raise MapError(
                f"{path} is not in the map. Use a path from the project folder, "
                "such as shop/cart.py, and scan again if the file is new."
            )
        return report.file_details(code_map, path, limit)


def _find(options: argparse.Namespace) -> str:
    """List the files a new feature may affect. Every result is a guess. Without
    --ai, it compares words on your own computer and sends nothing."""
    map_path = options.map or engine.default_map_path(options.folder)
    with engine.open_map_to_read(options.folder, map_path) as code_map:
        if not options.ai:
            if options.api:
                raise AIError("--api also needs --ai with the name of a model")
            matches = rank_files(code_map, options.feature)
            return report.matches(code_map, matches, options.limit)
        with _model(options) as model:
            print(
                f"Sending your question and parts of the code to {model.provider} "
                f"({model.name}) ...{_price(options)}",
                file=sys.stderr,
            )
            found = find_affected_files(
                model, code_map, options.folder, options.feature
            )
            return report.ai_findings(code_map, found)


def _design(options: argparse.Namespace) -> str:
    """Design a new feature: what changes, what could break, and what to decide. An
    AI reads a copy of your Python files, and the saved map checks its answer. Your
    project is never changed. Scan first."""
    if options.save:
        engine.check_new_document(options.folder, options.save)
    map_path = options.map or engine.default_map_path(options.folder)
    with engine.open_map_to_read(options.folder, map_path) as code_map:
        with _model(options) as model:
            _warn_about_sending(model, options)
            design, reply = design_feature(
                model, code_map, options.folder, options.feature
            )
        return _saved(design_report(code_map, options.feature, design, reply), options)


def _suggest(options: argparse.Namespace) -> str:
    """Suggest three AI features that suit the project, each with a design and the
    simplest way without AI. It works like "design": an AI reads a copy of your Python
    files, and the saved map checks its answer. Scan first."""
    if options.save:
        engine.check_new_document(options.folder, options.save)
    map_path = options.map or engine.default_map_path(options.folder)
    with engine.open_map_to_read(options.folder, map_path) as code_map:
        with _model(options) as model:
            _warn_about_sending(model, options)
            found, reply = suggest_features(model, code_map, options.folder)
        return _saved(suggestions_report(code_map, found, reply), options)


@contextmanager
def _model(options: argparse.Namespace) -> Iterator[ClaudeAPI | ClaudeCode]:
    """Only use the API if the user asks for it. A key on the computer is not a yes.

    After any problem, and after Ctrl+C, say what the API cost. No answer is not free.
    """
    if not options.api:
        yield ClaudeCode(options.ai)
        return
    model = ClaudeAPI(options.ai)
    try:
        yield model
    except BaseException:
        print(model.spent(), file=sys.stderr)
        raise


def _warn_about_sending(model: Explorer, options: argparse.Namespace) -> None:
    print(
        f"{model.provider} ({model.name}) can now read every Python file in the map. "
        f"This can take some minutes ...{_price(options)}",
        file=sys.stderr,
    )


def _price(options: argparse.Namespace) -> str:
    return "\nThis costs money, which you pay to Anthropic." if options.api else ""


def _saved(text: str, options: argparse.Namespace) -> str:
    """Save a document if asked. It is also printed, so it cannot get lost."""
    if options.save:
        try:
            with options.save.open("x", encoding="utf-8", newline="\n") as file:
                file.write(text + "\n")
            print(f"Saved to {options.save.resolve()}", file=sys.stderr)
        except OSError as error:
            print(f"Could not save the document: {error}", file=sys.stderr)
    return text


def _mcp(options: argparse.Namespace) -> str:
    """Start an MCP server for one project. An AI app runs this command by itself,
    and stops it at the end. The tools only read the map, and use no network."""
    try:
        from find_gaps_quickly.mcp_server import build_server
    except ModuleNotFoundError as error:
        if (error.name or "").partition(".")[0] not in {"mcp", "mcp_types"}:
            raise
        raise MapError(
            "This command needs one more package. In the folder of this tool, run: "
            "uv sync --extra mcp"
        ) from error
    map_path = options.map or engine.default_map_path(options.folder)
    build_server(options.folder, map_path).run()
    return ""  # printing anything here would disturb the AI app


def _at_least_one(typed: str) -> int:
    number = int(typed)
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def _path_in_map(typed: str, folder: Path) -> str:
    """Accept "shop/cart.py", ".\\shop\\cart.py" and full paths."""
    path = PurePath(typed)
    if path.is_absolute() and path.is_relative_to(folder.resolve()):
        path = path.relative_to(folder.resolve())
    return path.as_posix()
