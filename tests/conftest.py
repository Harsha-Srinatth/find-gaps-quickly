"""Helpers shared by all test files. pytest finds this file by its name."""

import shutil
from pathlib import Path

import pytest

SAMPLE_REPO = Path(__file__).parent / "sample_repo"


@pytest.fixture
def repo(tmp_path):
    """A temporary copy of the sample repo that a test can change safely."""
    return shutil.copytree(
        SAMPLE_REPO,
        tmp_path / "repo",
        ignore=shutil.ignore_patterns("__pycache__"),
    )


@pytest.fixture(scope="session")
def write():
    """Create a file, and the folders it needs."""

    def write_file(path, text=""):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    return write_file
