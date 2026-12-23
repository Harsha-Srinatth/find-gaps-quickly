"""The command line: the first code that runs when a user types a command.

Keep this file thin. It reads what the user typed and calls the engine.
The real work belongs in other files, so a website or MCP server can reuse it.
"""

import argparse
import os
import sys
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path, PurePath

from find_gaps_quickly import engine, report
from find_gaps_quickly.storage import MapError

PROGRAM_NAME = "find-gaps-quickly"


def build_parser() -> argparse.ArgumentParser:
    """Describe the commands and options the user can type."""
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description=(
            "Shows where an AI feature fits in an existing codebase "
            "and which files it affects. For now, it maps how the files of a "
            "Python project are connected."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{PROGRAM_NAME} {version(PROGRAM_NAME)}",
    )
    commands = parser.add_subparsers(title="commands", metavar="")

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

    for command in (scan, show):
        command.add_argument("folder", type=Path, help="the project folder")
        command.add_argument(
            "--map",
            type=Path,
            metavar="FILE",
            help="where the map is saved (default: a file in your home folder)",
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
        print(options.run(options), flush=True)
    except BrokenPipeError:
        # The reader stopped early, as in "show . | head". That is not an error.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except (MapError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Stopped. Nothing from this scan was saved.", file=sys.stderr)
        return 130
    return 0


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


def _path_in_map(typed: str, folder: Path) -> str:
    """Accept "shop/cart.py", ".\\shop\\cart.py" and full paths."""
    path = PurePath(typed)
    if path.is_absolute() and path.is_relative_to(folder.resolve()):
        path = path.relative_to(folder.resolve())
    return path.as_posix()
