"""Saves the code map in one SQLite file.

This is the only file that uses the database. Moving to another database
later should mean changing this file and nothing else.
"""

import json
import sqlite3
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Self

from find_gaps_quickly.languages.base import FileFacts
from find_gaps_quickly.models import (
    Certainty,
    Import,
    Link,
    Location,
    MissingImport,
    SkippedPath,
    SourceFile,
    Symbol,
    SymbolKind,
)
from find_gaps_quickly.search.words import split_words

# SQLite keeps this number inside the file, so we can recognise our own maps.
APPLICATION_ID = 0x46475131

# Increase this when the tables change, or when split_words() splits differently.
# A map is only a saved copy of facts we can read again, so older maps are emptied
# and filled by the next scan.
SCHEMA_VERSION = 4

_TABLES = """
CREATE TABLE about (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE files (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    language TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    has_syntax_error INTEGER NOT NULL
);
CREATE TABLE symbols (
    path TEXT NOT NULL REFERENCES files (path) ON DELETE CASCADE,
    line INTEGER NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    certainty TEXT NOT NULL
);
CREATE TABLE imports (
    path TEXT NOT NULL REFERENCES files (path) ON DELETE CASCADE,
    line INTEGER NOT NULL,
    module TEXT NOT NULL,
    names TEXT NOT NULL,
    certainty TEXT NOT NULL
);
CREATE TABLE links (
    path TEXT NOT NULL REFERENCES files (path) ON DELETE CASCADE,
    line INTEGER NOT NULL,
    target TEXT NOT NULL REFERENCES files (path) ON DELETE CASCADE,
    certainty TEXT NOT NULL
);
CREATE TABLE missing_imports (
    path TEXT NOT NULL REFERENCES files (path) ON DELETE CASCADE,
    line INTEGER NOT NULL,
    module TEXT NOT NULL,
    reason TEXT NOT NULL
);
CREATE TABLE skipped (
    path TEXT NOT NULL,
    reason TEXT NOT NULL
);
CREATE VIRTUAL TABLE words USING fts5 (
    path, names, code, tokenize = 'porter unicode61'
);
CREATE INDEX symbols_by_path ON symbols (path);
CREATE INDEX imports_by_path ON imports (path);
CREATE INDEX links_by_path ON links (path);
CREATE INDEX links_by_target ON links (target);
CREATE INDEX missing_imports_by_path ON missing_imports (path);
"""


# How long to wait for another program that is saving to the same map.
BUSY_SECONDS = 5.0


class MapError(Exception):
    """The map file cannot be used. The message is written for the user."""


class OldMapError(MapError):
    """The map is empty, or another version of this tool made it."""


class CodeMap:
    """The saved facts about one repository. Use it in a `with` block."""

    def __init__(self, path: Path, only_read: bool = False) -> None:
        """Open the map at `path`, or create it if there is no file yet.

        With `only_read`, a map that cannot be used is left as it is.
        """
        self.path = path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # isolation_level=None: we start and finish transactions ourselves.
            self._db = sqlite3.connect(path, isolation_level=None, timeout=BUSY_SECONDS)
        except (OSError, sqlite3.Error) as error:
            raise MapError(f"Cannot open the map {path}: {error}") from error
        try:
            self._prepare(only_read)
        except BaseException:
            self._db.close()
            raise

    def __enter__(self) -> Self:
        return self

    def __exit__(self, _: object, error: BaseException | None, *__: object) -> None:
        self.close()
        if isinstance(error, sqlite3.Error):
            raise self._problem("Cannot read the map", error) from error

    def close(self) -> None:
        self._db.close()

    def freeze(self) -> None:
        """Keep the facts as they are now, even if another scan changes the file."""
        memory = sqlite3.connect(":memory:", isolation_level=None)
        try:
            self._db.backup(memory)
        except BaseException:
            memory.close()
            raise
        self._db.close()
        self._db = memory

    def _problem(self, what: str, error: sqlite3.Error) -> MapError:
        if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_BUSY:
            return MapError(
                f"Another scan is saving the map {self.path} right now. "
                "Try again in a moment."
            )
        return MapError(f"{what} {self.path}: {error}")

    def _prepare(self, only_read: bool) -> None:
        try:
            self._db.execute("PRAGMA foreign_keys = ON")
            ready = self._is_ready()
        except sqlite3.OperationalError as error:
            raise self._problem("Cannot read the map", error) from error
        except sqlite3.DatabaseError as error:
            raise MapError(f"{self.path} is not a code map: {error}") from error

        if ready:
            return
        if only_read:
            raise OldMapError(
                f"The map {self.path} is empty, or from another version of this tool."
            )
        with self.transaction():
            # Another scan may have filled the map while we waited for our turn.
            if self._is_ready():
                return
            for table in self._table_names():
                self._db.execute(f'DROP TABLE "{table}"')
            for statement in _TABLES.split(";"):
                self._db.execute(statement)
            self._db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def _is_ready(self) -> bool:
        """Say if the tables are ours and up to date. Never touch another program's."""
        if not self._table_names():
            return False
        owner = self._db.execute("PRAGMA application_id").fetchone()[0]
        if owner != APPLICATION_ID:
            raise MapError(
                f"{self.path} belongs to another program, so it was left alone"
            )
        return self._db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION

    def _table_names(self) -> list[str]:
        # Newest first, so a table is dropped before the table it points to.
        # The word search has "shadow" tables, which SQLite manages by itself.
        rows = self._db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT IN "
            "(SELECT name FROM pragma_table_list WHERE type = 'shadow') "
            "ORDER BY rowid DESC"
        )
        return [name for (name,) in rows]

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Save everything in the block, or nothing if any part of it fails."""
        try:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")
        except sqlite3.Error as error:
            raise self._problem("Cannot save the map", error) from error

    # Writing

    def set_about(self, key: str, value: str) -> None:
        self._db.execute("INSERT OR REPLACE INTO about VALUES (?, ?)", (key, value))

    def save_file(self, file: SourceFile, fingerprint: str, facts: FileFacts) -> None:
        """Save one file and its facts, replacing what we knew before."""
        self.remove_files([file.path])
        file_id = self._db.execute(
            "INSERT INTO files (path, language, fingerprint, has_syntax_error) "
            "VALUES (?, ?, ?, ?)",
            (file.path, file.language, fingerprint, facts.has_syntax_error),
        ).lastrowid
        names = " ".join(symbol.name for symbol in facts.symbols)
        self._db.execute(
            "INSERT INTO words (rowid, path, names, code) VALUES (?, ?, ?, ?)",
            (file_id, *map(split_words, (file.path, names, facts.text))),
        )
        self._db.executemany(
            "INSERT INTO symbols VALUES (?, ?, ?, ?, ?)",
            [
                (file.path, item.location.line, item.name, item.kind, item.certainty)
                for item in facts.symbols
            ],
        )
        self._db.executemany(
            "INSERT INTO imports VALUES (?, ?, ?, ?, ?)",
            [
                (
                    file.path,
                    item.location.line,
                    item.module,
                    json.dumps(item.names),
                    item.certainty,
                )
                for item in facts.imports
            ],
        )

    def remove_files(self, paths: Iterable[str]) -> None:
        """Forget these files. SQLite removes their facts too (ON DELETE CASCADE)."""
        rows = [(path,) for path in paths]
        # CASCADE does not work for the word search, so clean that first.
        self._db.executemany(
            "DELETE FROM words WHERE rowid = (SELECT id FROM files WHERE path = ?)",
            rows,
        )
        self._db.executemany("DELETE FROM files WHERE path = ?", rows)

    def replace_links(
        self, links: Iterable[Link], missing: Iterable[MissingImport]
    ) -> None:
        self._db.execute("DELETE FROM links")
        self._db.execute("DELETE FROM missing_imports")
        self._db.executemany(
            "INSERT INTO links VALUES (?, ?, ?, ?)",
            [
                (item.location.path, item.location.line, item.target, item.certainty)
                for item in links
            ],
        )
        self._db.executemany(
            "INSERT INTO missing_imports VALUES (?, ?, ?, ?)",
            [
                (item.location.path, item.location.line, item.module, item.reason)
                for item in missing
            ],
        )

    def replace_skipped(self, skipped: Iterable[SkippedPath]) -> None:
        self._db.execute("DELETE FROM skipped")
        self._db.executemany(
            "INSERT INTO skipped VALUES (?, ?)",
            [(item.path, item.reason) for item in skipped],
        )

    # Counting. SQLite counts much faster than Python can load every fact.

    def count_files(self) -> int:
        return self._db.execute("SELECT COUNT(*) FROM files").fetchone()[0]

    def count_symbols(self) -> Counter[SymbolKind]:
        rows = self._db.execute("SELECT kind, COUNT(*) FROM symbols GROUP BY kind")
        return Counter({SymbolKind(kind): count for kind, count in rows})

    def count_links(self) -> Counter[Certainty]:
        rows = self._db.execute(
            "SELECT certainty, COUNT(*) FROM links GROUP BY certainty"
        )
        return Counter({Certainty(certainty): count for certainty, count in rows})

    # Searching

    def search(self, words: Sequence[str]) -> list[tuple[str, float]]:
        """Files with at least one of the words, best first. A high score is good."""
        if not words:
            return []
        rows = self._db.execute(
            # SQLite gives the best match the lowest number, so turn it around.
            "SELECT files.path, -bm25(words) AS score "
            "FROM words JOIN files ON files.id = words.rowid "
            "WHERE words MATCH ? ORDER BY score DESC, files.path",
            (" OR ".join(map(_quoted, words)),),
        )
        return list(rows)

    def files_with_word(self, word: str) -> set[str]:
        """Files that have the word anywhere: in the path, a name or the code."""
        return self._files_matching(_quoted(word))

    def paths_with_word(self, word: str) -> set[str]:
        """Files that have the word in their own path."""
        return self._files_matching(f"path : {_quoted(word)}")

    def _files_matching(self, search: str) -> set[str]:
        rows = self._db.execute(
            "SELECT files.path FROM words JOIN files ON files.id = words.rowid "
            "WHERE words MATCH ?",
            (search,),
        )
        return {path for (path,) in rows}

    # Reading

    def about(self, key: str) -> str | None:
        row = self._db.execute(
            "SELECT value FROM about WHERE key = ?", (key,)
        ).fetchone()
        return row[0] if row else None

    def fingerprints(self) -> dict[str, str]:
        return dict(self._db.execute("SELECT path, fingerprint FROM files"))

    def files(self) -> list[SourceFile]:
        rows = self._db.execute("SELECT path, language FROM files ORDER BY path")
        return [SourceFile(path=path, language=language) for path, language in rows]

    def files_with_syntax_errors(self) -> list[str]:
        rows = self._db.execute(
            "SELECT path FROM files WHERE has_syntax_error ORDER BY path"
        )
        return [path for (path,) in rows]

    def symbols(self, path: str | None = None) -> list[Symbol]:
        """All names, or only the ones in one file."""
        rows = self._db.execute(
            "SELECT path, line, name, kind, certainty FROM symbols "
            "WHERE ?1 IS NULL OR path = ?1 ORDER BY path, line, rowid",
            (path,),
        )
        return [
            Symbol(
                name=name,
                kind=SymbolKind(kind),
                location=Location(path=path, line=line),
                certainty=Certainty(certainty),
            )
            for path, line, name, kind, certainty in rows
        ]

    def imports(self) -> list[Import]:
        rows = self._db.execute(
            "SELECT path, line, module, names, certainty FROM imports "
            "ORDER BY path, line, rowid"
        )
        return [
            Import(
                module=module,
                names=tuple(json.loads(names)),
                location=Location(path=path, line=line),
                certainty=Certainty(certainty),
            )
            for path, line, module, names, certainty in rows
        ]

    def links(self, source: str | None = None, target: str | None = None) -> list[Link]:
        """All links, or only those from `source` or to `target`."""
        rows = self._db.execute(
            "SELECT path, line, target, certainty FROM links "
            "WHERE (?1 IS NULL OR path = ?1) AND (?2 IS NULL OR target = ?2) "
            "ORDER BY path, line, target",
            (source, target),
        )
        return [
            Link(
                location=Location(path=path, line=line),
                target=target,
                certainty=Certainty(certainty),
            )
            for path, line, target, certainty in rows
        ]

    def missing_imports(self) -> list[MissingImport]:
        rows = self._db.execute(
            "SELECT path, line, module, reason FROM missing_imports "
            "ORDER BY path, line, module"
        )
        return [
            MissingImport(
                location=Location(path=path, line=line), module=module, reason=reason
            )
            for path, line, module, reason in rows
        ]

    def skipped(self) -> list[SkippedPath]:
        rows = self._db.execute("SELECT path, reason FROM skipped ORDER BY path")
        return [SkippedPath(path=path, reason=reason) for path, reason in rows]


def _quoted(word: str) -> str:
    """Make SQLite read this as a plain word, never as a search command."""
    return '"' + word.replace('"', '""') + '"'
