"""Read-only tools that let an AI look around in one folder.

Our code runs them, not the AI. It can only name a file from a list that we made
before it started, so it cannot reach another folder, and nothing here can change or
run anything.
"""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

RESULT_LETTERS = 30_000  # the most that one tool may answer
LINE_LETTERS = 500  # one line can be a whole data file
_RESULTS = 200  # paths or lines


def _tool(name: str, description: str, **inputs: dict[str, str]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": inputs,
            "required": list(inputs),
            "additionalProperties": False,
        },
        "strict": True,  # the provider makes sure that the inputs have this shape
    }


# In the form that the Claude API expects.
FOLDER_TOOLS = [
    _tool(
        "find_files",
        "List the files whose path contains a text. Use an empty text for all files.",
        text={"type": "string", "description": "A part of a path, such as shop/"},
    ),
    _tool(
        "search",
        "Find the lines that contain a text. Large and small letters are the same. "
        "This is plain text, not a regular expression. "
        "Returns lines such as shop/cart.py:12: def total(self):",
        text={"type": "string", "description": "The text to find, such as def total"},
        path={
            "type": "string",
            "description": "Only search paths that contain this. Empty for all files",
        },
    ),
    _tool(
        "read_file",
        "Read one file, with line numbers. A long file is cut, and the answer says "
        "from which line to go on.",
        path={"type": "string", "description": "Such as shop/cart.py"},
        first_line={"type": "integer", "description": "Where to start. 1 is the top"},
    ),
]


class FolderTools:
    """Runs the tools for one folder."""

    def __init__(self, folder: Path) -> None:
        self._files = dict(sorted(_files(folder)))
        self._texts: dict[str, list[str]] = {}

    def run(self, name: str, inputs: Any) -> tuple[str, bool]:
        """Do what the AI asked. Returns the result, and if it worked.

        Mistakes are explained to the AI, so it can try again.
        """
        # The provider should follow the shape, but never trust that it does.
        match name, inputs:
            case "find_files", {"text": str(text)}:
                return self._find_files(text), True
            case "search", {"text": str(text), "path": str(path)} if text.strip():
                return self._search(text, path), True
            case "read_file", {"path": str(path), "first_line": int(first_line)}:
                return self._read(path, first_line)
        return "There is no such tool, or an input is missing or wrong.", False

    def _find_files(self, text: str) -> str:
        text = same_style(text).lower()
        return _join([path for path in self._files if text in path.lower()])

    def _search(self, text: str, path: str) -> str:
        text, path = text.strip().lower(), same_style(path).lower()
        found = []
        for file in self._files:
            if path in file.lower():
                found += [
                    f"{file}:{number}: {line.strip()[:LINE_LETTERS]}"
                    for number, line in enumerate(self._lines(file), start=1)
                    if text in line.lower()
                ]
        return _join(found)

    def _read(self, path: str, first_line: int) -> tuple[str, bool]:
        path = same_style(path)
        if path not in self._files:
            return "There is no such file. Use find_files to see the paths.", False
        lines = self._lines(path)
        start = max(first_line, 1)
        if start > len(lines):
            return f"The file has {len(lines)} lines.", True
        kept, letters = [], 0
        for number, line in enumerate(lines[start - 1 :], start=start):
            text = f"{number}: {line}"
            if letters + len(text) > RESULT_LETTERS:
                if not kept:  # one huge line: show its start, then go on after it
                    kept.append(text[:RESULT_LETTERS])
                    number += 1
                if number <= len(lines):
                    kept.append(f"... cut here. Go on with first_line {number}")
                break
            kept.append(text)
            letters += len(text) + 1
        return "\n".join(kept), True

    def _lines(self, path: str) -> list[str]:
        """Read a file once, because the AI searches the same files many times."""
        if path not in self._texts:
            try:
                code = self._files[path].read_bytes()
            except OSError:
                code = b""  # it was there a moment ago
            self._texts[path] = split_lines(code)
        return self._texts[path]


def split_lines(code: bytes) -> list[str]:
    """Count lines like the language reader does, so the numbers are the same.

    splitlines() would also split at rare signs, such as a form feed.
    """
    text = code.decode(errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    return text.removesuffix("\n").split("\n")


def same_style(path: str) -> str:
    return path.replace("\\", "/").removeprefix("./")


def _files(folder: Path) -> Iterator[tuple[str, Path]]:
    """Every normal file. Links are left out, because they can lead outside."""
    for parent, folders, names in os.walk(folder, followlinks=False):
        # Windows has a second kind of link for folders, which os.walk() follows.
        folders[:] = [f for f in folders if not Path(parent, f).is_junction()]
        for name in names:
            path = Path(parent, name)
            if not path.is_symlink():
                yield path.relative_to(folder).as_posix(), path


def _join(found: list[str]) -> str:
    """Show the first results. Say how many are left out, so nothing looks complete."""
    kept, letters = [], 0
    for line in found[:_RESULTS]:
        letters += len(line) + 1
        if letters > RESULT_LETTERS:
            break
        kept.append(line)
    left_out = len(found) - len(kept)
    if left_out:
        kept.append(f"... and {left_out} more. Use a longer text to see fewer.")
    return "\n".join(kept) or "nothing"
