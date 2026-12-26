"""The guided start: a short conversation that leads to the other commands.

It does no work itself. Each answer becomes a normal command, so both ways always
give the same result.
"""

import shlex
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from find_gaps_quickly import engine
from find_gaps_quickly.ai.base import AIError
from find_gaps_quickly.ai.claude_api import check_ready
from find_gaps_quickly.ai.claude_code import find_claude
from find_gaps_quickly.downloads import DownloadError, download, is_link
from find_gaps_quickly.scanner import check_folder
from find_gaps_quickly.storage import MapError

PROBLEMS = (AIError, DownloadError, MapError, OSError)

_MENU = """
What do you want to know?
  1  Where could AI help in this product?        (asks an AI)
  2  What changes if we add a feature?           (asks an AI)
  3  Which files may a feature change?           (guesses from words, without AI)
  4  Which files do most other files depend on?  (without AI)
  q  Stop"""

type Run = Callable[[list[str]], None]


def start(project: str | None, model: str | None, run: Run, api: bool = False) -> None:
    """Ask for a project, map it, and answer questions until the user stops.

    `run` runs one normal command, such as ["scan", "--", "shop"].
    With `api`, questions go through the user's own API key instead of Claude Code.
    """
    try:
        folder = _choose_project(project)
        run(["scan", "--", str(folder)])
        with engine.open_map_to_read(folder, engine.default_map_path(folder)) as found:
            if not found.files():
                print(f"\nThere are no Python files in {folder}. We only read Python.")
                return
        while True:
            print(_MENU)
            choice = _ask("Your choice: ").lower()
            if choice in {"q", "quit", "exit"}:
                return
            try:
                if choice in {"1", "2"}:
                    model = _ask_ai(choice, folder, model, run, api)
                elif choice == "3":
                    _show_and_run(["find"], [str(folder), _feature()], run)
                elif choice == "4":
                    _show_and_run(["show"], [str(folder)], run)
                else:
                    print("Type 1, 2, 3, 4 or q.")
            except PROBLEMS as error:
                # One failed question should not end the conversation.
                print(f"Error: {error}", file=sys.stderr)
    except EOFError:
        print()  # there is nobody to answer, for example at the end of a script


def _choose_project(typed: str | None) -> Path:
    """Get a folder. Ask again after a mistake, but not if it came with the command."""
    if typed is not None:
        return _open_project(typed)
    print("Which project? Type a folder, or the link of a public GitHub project.")
    while True:
        try:
            return _open_project(_ask("Project: "))
        except PROBLEMS as error:
            print(f"Error: {error}", file=sys.stderr)


def _open_project(typed: str) -> Path:
    typed = typed.strip().strip("\"'")  # Windows copies a path with quotes
    if not typed:
        raise DownloadError("Type a folder or a link.")
    if not is_link(typed):
        try:
            return check_folder(Path(typed).expanduser())
        except (RuntimeError, ValueError) as error:  # such as an unknown "~name"
            raise NotADirectoryError(f"This is not a folder: {error}") from error
    print("Getting the project from GitHub. This can take some minutes ...")
    found = download(typed)
    if found.problem:
        print(
            f"This can be an older version, because the update failed: {found.problem}",
            file=sys.stderr,
        )
    print(f"The project is in {found.folder}")
    return found.folder


def _ask_ai(
    choice: str, folder: Path, model: str | None, run: Run, api: bool
) -> str | None:
    """Ask everything first, so nothing is sent by surprise. Returns the model."""
    # Say it now if something is missing, not after all the questions.
    if api:
        check_ready()
    else:
        find_claude()
    feature = [_feature()] if choice == "2" else []
    if not model:
        examples = "claude-opus-5-6" if api else "opus or sonnet"
        model = _ask(f"Which Claude model? For example {examples}: ")
        if not model:
            print("Nothing was sent.")
            return None
    save = _document(folder)
    price = (
        "It costs money on your API account"
        if api
        else "It counts towards the limits of your Claude plan"
    )
    print(
        "\nClaude can then read every Python file in the map. What it reads is sent to "
        f"Anthropic.\n{price}, and can take some minutes."
    )
    if _ask("Send it? (y/n) ").lower() not in {"y", "yes"}:
        print("Nothing was sent.")
        return model
    # The project may have changed during the conversation, and an old map is refused.
    with engine.open_map_to_update(folder, engine.default_map_path(folder)) as code_map:
        engine.update_map(folder, code_map)
    command = "suggest" if choice == "1" else "design"
    options = [command, f"--ai={model}", *(["--api"] if api else []), *save]
    _show_and_run(options, [str(folder), *feature], run)
    return model


def _feature() -> str:
    print("Describe the feature in one or two sentences, and say who it is for.")
    while True:
        feature = _ask("Feature: ")
        if feature:
            return feature


def _document(folder: Path) -> list[str]:
    while True:
        name = _ask("Save the result as a file? Type a name, or press Enter for no: ")
        name = name.strip("\"'")
        if not name:
            return []
        try:
            path = Path(name).expanduser()
            if not path.suffix:
                path = path.with_suffix(".md")
            engine.check_new_document(folder, path)
        except (MapError, OSError, RuntimeError, ValueError) as error:
            print(f"Error: {error}", file=sys.stderr)
        else:
            return [f"--save={path}"]


def _show_and_run(options: list[str], values: list[str], run: Run) -> None:
    # After "--", a feature such as "-5% discount" is not read as an option.
    dashes = ["--"] if any(value.startswith("-") for value in values) else []
    command = [*options, *dashes, *values]
    join = subprocess.list2cmdline if sys.platform == "win32" else shlex.join
    print(f"\nThe same as: find-gaps-quickly {join(command)}\n", flush=True)
    run(command)


def _ask(question: str) -> str:
    while True:
        try:
            return input(question).strip()
        except UnicodeDecodeError:
            print("Some letters could not be read. Type it again.", file=sys.stderr)
