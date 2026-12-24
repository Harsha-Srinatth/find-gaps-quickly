"""Says what kind of file a path is, judging only by its name and folders."""

import re
from pathlib import PurePosixPath


def is_test(path: str) -> bool:
    """Say if a file only tests other code."""
    file = PurePosixPath(path)
    return (
        not {"test", "tests", "testing"}.isdisjoint(file.parts[:-1])
        or file.stem in {"test", "tests", "conftest"}
        or file.stem.startswith("test_")
        or file.stem.endswith(("_test", "_tests"))
    )


def is_migration(path: str) -> bool:
    """Say if a file is one numbered step in the history of a database.

    A new feature adds a new step. It almost never changes an old one.
    """
    file = PurePosixPath(path)
    return "migrations" in file.parts[:-1] and re.match(r"\d", file.name) is not None
