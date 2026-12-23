"""Runs the steps in order: find files, read them, connect them, save the facts.

The command line calls this. A website or MCP server can call it too.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from find_gaps_quickly.languages import READER_BY_LANGUAGE, READERS
from find_gaps_quickly.languages.base import LanguageReader, UnreadableCodeError
from find_gaps_quickly.models import SkippedPath
from find_gaps_quickly.scanner import scan
from find_gaps_quickly.storage import CodeMap, MapError


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateReport:
    """How much work the last update did, counted in files."""

    analysed: int
    unchanged: int
    removed: int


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

        saved = code_map.fingerprints()
        for file in found.files:
            reader = READER_BY_LANGUAGE[file.language]
            try:
                code = (root / file.path).read_bytes()
                fingerprint = _fingerprint(reader, code)
                if saved.get(file.path) != fingerprint:
                    facts = reader.read(file.path, code)
                    code_map.save_file(file, fingerprint, facts)
                    analysed += 1
            except OSError as error:
                reason = f"cannot be opened: {error.strerror}"
                skipped.append(SkippedPath(path=file.path, reason=reason))
            except UnreadableCodeError as error:
                skipped.append(SkippedPath(path=file.path, reason=str(error)))
            else:
                current.add(file.path)

        removed = saved.keys() - current
        code_map.remove_files(removed)
        code_map.replace_skipped(skipped)
        _connect_files(code_map)

    return UpdateReport(
        analysed=analysed,
        unchanged=len(current) - analysed,
        removed=len(removed),
    )


def _connect_files(code_map: CodeMap) -> None:
    """Connect every import again, even in files that did not change.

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
