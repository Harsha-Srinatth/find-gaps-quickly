"""The rules every language reader follows.

The rest of the tool only knows about these shapes, so adding a language means
adding one file here and listing it in __init__.py.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from find_gaps_quickly.models import Import, Link, MissingImport, Symbol


class UnreadableCodeError(Exception):
    """The file cannot be read as code, for example because it is not text."""


@dataclass(frozen=True, slots=True, kw_only=True)
class FileFacts:
    """Everything a reader found in one file, in the order it appears."""

    symbols: tuple[Symbol, ...]
    imports: tuple[Import, ...]
    has_syntax_error: bool
    text: str  # the code itself, for the word search


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkResult:
    """How the files of one language are connected.

    Imports of outside packages are in neither list, because they do not point
    to a file in the repository.
    """

    links: tuple[Link, ...]
    missing: tuple[MissingImport, ...]


class LanguageReader(Protocol):
    """Turns the code of one file into facts."""

    language: str
    extensions: frozenset[str]
    # Increase this when read() or link() finds different facts in the same code,
    # so files that were already saved are read and connected again.
    version: int

    def read(self, path: str, code: bytes) -> FileFacts:
        """Return the facts in `code`. `path` is only used to label them.

        Raises UnreadableCodeError if the file is not readable text.
        """
        ...

    def link(
        self, paths: Sequence[str], symbols: Sequence[Symbol], imports: Sequence[Import]
    ) -> LinkResult:
        """Connect imports to files. `paths` are all files in this language."""
        ...
