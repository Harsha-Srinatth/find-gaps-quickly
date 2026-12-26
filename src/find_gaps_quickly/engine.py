"""Runs the steps in order: find files, read them, connect them, save the facts.

The command line calls this. A website or MCP server can call it too.
"""

import hashlib
import os
import sys
from collections.abc import Container, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from find_gaps_quickly.languages import READER_BY_LANGUAGE, READERS
from find_gaps_quickly.languages.base import (
    FileFacts,
    LanguageReader,
    UnreadableCodeError,
)
from find_gaps_quickly.locks import only_one
from find_gaps_quickly.models import SkippedPath, SourceFile
from find_gaps_quickly.scanner import check_folder, scan
from find_gaps_quickly.storage import CodeMap, MapError, OldMapError

# Reading code on 4 threads took 40% less time than on 1. With 8 it was no faster.
READING_THREADS = 4


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateReport:
    """How much work the last update did, counted in files."""

    analysed: int
    unchanged: int
    removed: int


def default_map_path(root: Path) -> Path:
    """Where the map of `root` is saved, outside the repository itself.

    The short code at the end keeps two folders with the same name apart.
    """
    return Path.home() / ".find-gaps-quickly" / "maps" / f"{_short_name(root)}.db"


def _short_name(root: Path) -> str:
    root = root.resolve()
    code = hashlib.sha256(str(root).encode(errors="surrogateescape")).hexdigest()[:8]
    return f"{root.name or 'root'}-{code}"


def open_map_to_update(root: Path, map_path: Path) -> CodeMap:
    """Open or create a map, but never inside the repository we only read."""
    root = check_folder(root)
    if map_path.resolve().is_relative_to(root):
        raise MapError(
            f"The map cannot be saved inside the folder being scanned: {map_path}\n"
            "Choose a place outside it with --map."
        )
    return CodeMap(map_path)


def open_map_to_read(root: Path, map_path: Path) -> CodeMap:
    """Open the map that an earlier scan of `root` saved."""
    root = root.resolve()
    scan_first = f'Run this first: find-gaps-quickly scan "{root}"'
    if not map_path.is_file():
        raise MapError(f"There is no map of {root} yet.\n{scan_first}")
    try:
        code_map = CodeMap(map_path, only_read=True)
    except OldMapError as error:
        raise OldMapError(f"{error}\n{scan_first}") from error
    # This closes the map again, unless we get to pop_all().
    with ExitStack() as close_later:
        close_later.enter_context(code_map)
        saved_root = code_map.about("root")
        if saved_root is None:
            raise OldMapError(f"The map {map_path} is empty.\n{scan_first}")
        if saved_root != str(root):
            raise MapError(f"{map_path} is the map of another folder: {saved_root}")
        close_later.pop_all()
    return code_map


def check_new_document(root: Path, path: Path) -> None:
    """Refuse to save in the project we only read, or over another file."""
    if path.resolve().is_relative_to(root.resolve()):
        raise MapError(f"{path} is inside the project, which is never changed.")
    if path.exists():
        raise MapError(f"{path} already exists. Choose another name.")
    if not path.resolve().parent.is_dir():
        raise MapError(f"The folder of {path} does not exist.")


@contextmanager
def code_copy(root: Path, code_map: CodeMap) -> Iterator[Path]:
    """Give a folder with a copy of the files in the map, and nothing else.

    The copy stays in the home folder, next to the map. The first read of 2,839 new
    files took 15 to 33 seconds on Windows, and the next read less than one. So it is
    faster to change the old copy than to make a new one.

    Only one program at a time may use a copy, because another one could change the
    files while an AI reads them.
    """
    root = root.resolve()
    copies = (Path.home() / ".find-gaps-quickly" / "copies").resolve()
    target = copies / _short_name(root)
    if target.is_relative_to(root):
        raise MapError(f"{target} is inside the project, which is never changed.")
    copies.mkdir(parents=True, exist_ok=True)
    with only_one(copies / f"{target.name}.lock") as free:
        if not free:
            raise MapError(
                f"Another program is asking an AI about {root} right now.\n"
                "Try again when it is finished."
            )
        _update_copy(root, code_map, target)
        yield target


def _update_copy(root: Path, code_map: CodeMap, target: Path) -> None:
    """Make `target` the same as the map.

    Stops if the project is newer than the map, because then the names and line
    numbers in the map would be wrong.
    """
    saved = code_map.fingerprints()
    scan_again = f'Run this first: find-gaps-quickly scan "{root}"'
    known = saved.keys() | {item.path for item in code_map.skipped()}
    found = {file.path for file in scan(root).files}  # never follows a link
    new = sorted(found - known)
    if new:
        raise MapError(f"{new[0]} is new after the last scan.\n{scan_again}")

    def copy(file: SourceFile) -> None:
        code = _read(root / file.path) if file.path in found else None
        reader = READER_BY_LANGUAGE[file.language]
        if code is None or _fingerprint(reader, code) != saved[file.path]:
            raise MapError(f"{file.path} changed after the last scan.\n{scan_again}")
        copied = target / file.path
        if _read(copied) != code:
            copied.parent.mkdir(parents=True, exist_ok=True)
            copied.write_bytes(code)

    if _is_link(target):
        target.unlink()
    target.mkdir(exist_ok=True)
    target.chmod(0o700)  # other users of this computer must not read the code
    _remove_others(target, "", saved)
    with ThreadPoolExecutor(READING_THREADS) as threads:
        list(threads.map(copy, code_map.files()))


def _remove_others(folder: Path, start: str, wanted: Container[str]) -> None:
    """Remove every file that is not wanted, every link, and then empty folders.

    A link is never followed, because it can lead to files outside the copy.
    """
    for item in list(os.scandir(folder)):
        path = Path(item.path)
        if item.is_symlink() or item.is_junction():
            path.unlink()
        elif item.is_dir():
            _remove_others(path, f"{start}{item.name}/", wanted)
            if not any(path.iterdir()):
                path.rmdir()
        elif f"{start}{item.name}" not in wanted:
            path.unlink()


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _is_link(path: Path) -> bool:
    """Windows has a second kind of link for folders, called a junction."""
    return path.is_symlink() or path.is_junction()


def update_map(root: Path, code_map: CodeMap) -> UpdateReport:
    """Bring the map up to date, and analyse only the files that changed."""
    root = root.resolve()
    found = scan(root)
    skipped = list(found.skipped)
    analysed = 0
    current = set()

    with code_map.transaction():
        saved_root = code_map.about("root")
        if saved_root not in (None, str(root)):
            raise MapError(
                f"{code_map.path} is the map of another folder: {saved_root}"
            )
        code_map.set_about("root", str(root))
        now = datetime.now().astimezone()
        code_map.set_about("scanned_at", now.strftime("%Y-%m-%d %H:%M"))

        saved = code_map.fingerprints()
        # Files are read on several threads, but only this one uses the database.
        threads = ThreadPoolExecutor(READING_THREADS)
        try:
            results = threads.map(
                lambda file: _read_if_changed(root, file, saved.get(file.path)),
                found.files,
            )
            for file, result in zip(found.files, results, strict=True):
                if isinstance(result, SkippedPath):
                    skipped.append(result)
                    continue
                current.add(file.path)
                if result is not None:
                    code_map.save_file(file, *result)
                    analysed += 1
        finally:
            # After Ctrl+C or an error, do not read the files that are left.
            threads.shutdown(cancel_futures=True)

        removed = saved.keys() - current
        code_map.remove_files(removed)
        code_map.replace_skipped(skipped)
        # Links depend on the saved files, and on which modules come with Python.
        python = f"{sys.version_info.major}.{sys.version_info.minor}"
        if analysed or removed or code_map.about("connected_with_python") != python:
            _connect_files(code_map)
            code_map.set_about("connected_with_python", python)

    return UpdateReport(
        analysed=analysed,
        unchanged=len(current) - analysed,
        removed=len(removed),
    )


def _read_if_changed(
    root: Path, file: SourceFile, saved_fingerprint: str | None
) -> tuple[str, FileFacts] | SkippedPath | None:
    """Return the new fingerprint and facts, or None if the file is unchanged."""
    reader = READER_BY_LANGUAGE[file.language]
    try:
        code = (root / file.path).read_bytes()
        fingerprint = _fingerprint(reader, code)
        if fingerprint == saved_fingerprint:
            return None
        return fingerprint, reader.read(file.path, code)
    except OSError as error:
        reason = f"cannot be opened: {error.strerror}"
        return SkippedPath(path=file.path, reason=reason)
    except UnreadableCodeError as error:
        return SkippedPath(path=file.path, reason=str(error))


def _connect_files(code_map: CodeMap) -> None:
    """Connect every import again, including those in unchanged files.

    One new or deleted file can change what imports in other files point to.
    """
    files = code_map.files()
    symbols = code_map.symbols()
    imports = code_map.imports()
    links = []
    missing = []
    for reader in READERS:
        paths = {file.path for file in files if file.language == reader.language}
        result = reader.link(
            sorted(paths),
            [item for item in symbols if item.location.path in paths],
            [item for item in imports if item.location.path in paths],
        )
        links += result.links
        missing += result.missing
    code_map.replace_links(links, missing)


def _fingerprint(reader: LanguageReader, code: bytes) -> str:
    """Changes when the file changes, and also when the reader improves."""
    version = f"{reader.language} reader {reader.version}\n".encode()
    return hashlib.sha256(version + code).hexdigest()
