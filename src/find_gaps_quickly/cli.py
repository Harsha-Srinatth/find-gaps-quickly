"""The command line: the first code that runs when a user types a command.

Keep this file thin. It reads what the user typed and calls the engine.
The real work belongs in other files, so a website or MCP server can reuse it.
"""

import argparse
from collections.abc import Sequence
from importlib.metadata import version

PROGRAM_NAME = "find-gaps-quickly"


def build_parser() -> argparse.ArgumentParser:
    """Describe the options the user can type."""
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description=(
            "Shows where an AI feature fits in an existing codebase "
            "and which files it affects."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{PROGRAM_NAME} {version(PROGRAM_NAME)}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command and return an exit code, where 0 means success.

    Tests pass `argv` directly. In normal use it is None, and argparse
    reads what the user typed in the terminal.
    """
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0
