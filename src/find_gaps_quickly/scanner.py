"""Finds the code files in a repository.

This step is read-only. It looks at file and folder names, and never opens,
changes or runs anything in the repository.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from find_gaps_quickly.languages import LANGUAGE_BY_EXTENSION
from find_gaps_quickly.models import SkippedPath, SourceFile

# Folders that never hold the project's own code.
TOOL_FOLDERS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        ".eggs",
        "node_modules",
        "site-packages",
    }
)

# Usually generated copies, but some projects use these names for real code.
BUILD_FOLDERS = frozenset({"build", "dist"})


@dataclass(frozen=True, slots=True, kw_only=True)
class ScanResult:
    """What the scanner found. Both lists are in alphabetical order."""

    files: tuple[SourceFile, ...]
    skipped: tuple[SkippedPath, ...]


def check_folder(root: Path) -> Path:
    """Return the full path of a folder, or explain why it cannot be scanned."""
    root = root.resolve()
    if not root.exists():
        raise FileNotFoundError(f"This folder does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"This is a file, not a folder: {root}")
    return root


def scan(root: Path) -> ScanResult:
    """List the code files under `root`, and everything left out on purpose.

    Files in languages we do not support yet are not listed as skipped.
    """
    root = check_folder(root)
    files: list[SourceFile] = []
    skipped: list[SkippedPath] = []

    def skip(path: Path, reason: str) -> None:
        relative = path.relative_to(root).as_posix()
        # Show unusual characters as codes, so any name can be saved and printed.
        readable = relative.encode(errors="backslashreplace").decode()
        skipped.append(SkippedPath(path=readable, reason=reason))

    def on_error(error: OSError) -> None:
        folder = Path(error.filename)
        if folder == root:
            raise error  # nothing can be scanned, so do not return an empty result
        skip(folder, f"cannot be opened: {error.strerror}")

    for folder_name, subfolders, file_names in os.walk(root, onerror=on_error):
        folder = Path(folder_name)

        allowed = []
        for name in subfolders:
            reason = _why_skip_folder(folder / name)
            if reason:
                skip(folder / name, reason)
            else:
                allowed.append(name)
        # os.walk only enters the folders that are still in this list.
        subfolders[:] = allowed

        for name in file_names:
            path = folder / name
            language = LANGUAGE_BY_EXTENSION.get(path.suffix.lower())
            if language is None:
                continue
            if path.is_symlink():
                skip(path, "link to another file")
                continue
            relative = path.relative_to(root).as_posix()
            try:
                files.append(SourceFile(path=relative, language=language))
            except ValueError:
                skip(path, "file name we cannot store safely")

    return ScanResult(
        files=tuple(sorted(files, key=lambda file: file.path)),
        skipped=tuple(sorted(skipped, key=lambda item: item.path)),
    )


def _why_skip_folder(folder: Path) -> str | None:
    """Return the reason to skip this folder, or None to scan it."""
    if folder.is_symlink() or folder.is_junction():
        return "link to another folder"
    if folder.name in TOOL_FOLDERS:
        return "created by a tool"
    # These exist in every venv and Conda environment, whatever the folder is called.
    if (folder / "pyvenv.cfg").is_file() or (folder / "conda-meta").is_dir():
        return "virtual environment"
    if folder.name in BUILD_FOLDERS and not (folder / "__init__.py").is_file():
        return "build output"
    return None
