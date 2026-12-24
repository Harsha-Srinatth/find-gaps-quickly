"""The shape of every fact the tool stores about a codebase.

The other parts of the tool pass these objects to each other. They only hold
data, so this file must not read files, parse code or use the database.
"""

from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import PurePosixPath, PureWindowsPath


class Certainty(StrEnum):
    """Whether a fact was read directly from the code or is a guess."""

    CERTAIN = "certain"
    UNSURE = "unsure"


class SymbolKind(StrEnum):
    """The kinds of named code we record."""

    FUNCTION = "function"
    CLASS = "class"
    METHOD = "method"


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceFile:
    """One code file in the repository."""

    path: str  # from the repository folder, always with "/": "shop/cart.py"
    language: str  # "python"

    def __post_init__(self) -> None:
        _check_repo_path(self.path)


@dataclass(frozen=True, slots=True, kw_only=True)
class Location:
    """The exact place a fact came from, so a user can open it and check."""

    path: str
    line: int  # the first line is 1, the same as in an editor

    def __post_init__(self) -> None:
        _check_repo_path(self.path)
        if self.line < 1:
            raise ValueError(f"Line numbers start at 1, but got {self.line}")

    def __str__(self) -> str:
        return f"{self.path}:{self.line}"


@dataclass(frozen=True, slots=True, kw_only=True)
class Symbol:
    """A function, class or method defined in the code."""

    name: str  # includes the class for methods: "Cart.total"
    kind: SymbolKind
    location: Location
    certainty: Certainty


@dataclass(frozen=True, slots=True, kw_only=True)
class Import:
    """One import, as written in the code.

    This records what the code says. Finding the file it points to is a
    separate step, because that answer can be a guess.
    """

    module: str  # exactly as written: "shop.cart" or "..cart"
    names: tuple[str, ...]  # ("total",), or empty for "import shop.cart"
    location: Location
    certainty: Certainty


@dataclass(frozen=True, slots=True, kw_only=True)
class Link:
    """One file uses another file in the same repository."""

    location: Location  # the import, in the file that needs the other one
    target: str  # the file it needs
    certainty: Certainty

    def __post_init__(self) -> None:
        _check_repo_path(self.target)


@dataclass(frozen=True, slots=True, kw_only=True)
class MissingImport:
    """An import that should point inside the repository, but no file matches."""

    location: Location
    module: str
    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SkippedPath:
    """A file or folder that was left out, and why."""

    path: str
    reason: str


# Every fact carries a path, so one path is checked many times. Remember the good ones.
@lru_cache(maxsize=100_000)
def _check_repo_path(path: str) -> None:
    """Allow only one spelling of each path, and only inside the repository.

    Without this, "shop/cart.py" and "shop\\cart.py" would look like two files.
    """
    posix = PurePosixPath(path)
    if (
        not posix.parts
        or str(posix) != path
        or ".." in posix.parts
        or "\\" in path
        or posix.is_absolute()
        or PureWindowsPath(path).is_absolute()
        or not _is_storable_text(path)
    ):
        raise ValueError(
            f"Expected a path inside the repository, like 'shop/cart.py', "
            f"but got {path!r}"
        )


def _is_storable_text(path: str) -> bool:
    """Linux allows file names that are not valid text. We cannot save those."""
    try:
        path.encode()
    except UnicodeEncodeError:
        return False
    return True
