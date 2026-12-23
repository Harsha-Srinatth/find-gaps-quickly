"""Checks that the scanner finds the right files and explains what it skips."""

import os
import shutil
import sys
from pathlib import Path

import pytest

from find_gaps_quickly.scanner import scan

SAMPLE_REPO = Path(__file__).parent / "sample_repo"
SAMPLE_FILES = ["app.py", "shop/__init__.py", "shop/cart.py", "shop/payments.py"]


@pytest.fixture
def repo(tmp_path):
    """A temporary copy of the sample repo that a test can change safely."""
    return shutil.copytree(
        SAMPLE_REPO,
        tmp_path / "repo",
        ignore=shutil.ignore_patterns("__pycache__"),
    )


def write(path, text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def link_folder(link, target):
    """Make a folder link. Windows junctions do not need admin rights."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def found(result):
    return [file.path for file in result.files]


def reasons(result):
    return {item.path: item.reason for item in result.skipped}


def test_finds_exactly_the_python_files(repo):
    result = scan(repo)

    assert found(result) == SAMPLE_FILES
    assert {file.language for file in result.files} == {"python"}
    assert result.skipped == ()


def test_results_are_in_alphabetical_order(repo):
    write(repo / "a.py")
    write(repo / "shop/__pycache__/x.py")
    write(repo / "node_modules/x.py")

    result = scan(repo)

    assert found(result) == ["a.py", *SAMPLE_FILES]
    assert [item.path for item in result.skipped] == [
        "node_modules",
        "shop/__pycache__",
    ]


def test_extension_can_be_upper_case(repo):
    write(repo / "OLD.PY")

    assert "OLD.PY" in found(scan(repo))


@pytest.mark.parametrize(
    ("file", "skipped_folder", "reason"),
    [
        (".git/hooks/check.py", ".git", "created by a tool"),
        ("shop/__pycache__/x.py", "shop/__pycache__", "created by a tool"),
        ("web/node_modules/gyp/g.py", "web/node_modules", "created by a tool"),
        ("build/lib/shop/cart.py", "build", "build output"),
        ("dist/cart.py", "dist", "build output"),
    ],
)
def test_skips_folders_that_are_not_project_code(repo, file, skipped_folder, reason):
    write(repo / file)

    result = scan(repo)

    assert found(result) == SAMPLE_FILES
    assert reasons(result) == {skipped_folder: reason}


@pytest.mark.parametrize("marker", ["pyvenv.cfg", "conda-meta/history"])
@pytest.mark.parametrize("name", [".venv", "my-python"])
def test_skips_virtual_environments_with_any_name(repo, name, marker):
    write(repo / name / marker)
    write(repo / name / "Lib" / "library.py")

    result = scan(repo)

    assert found(result) == SAMPLE_FILES
    assert reasons(result) == {name: "virtual environment"}


def test_keeps_a_real_package_called_build(repo):
    write(repo / "src/build/__init__.py")
    write(repo / "src/build/run.py")

    result = scan(repo)

    assert "src/build/run.py" in found(result)
    assert result.skipped == ()


def test_does_not_follow_folder_links(repo, tmp_path):
    write(tmp_path / "private" / "secret.py")
    link_folder(repo / "shortcut", tmp_path / "private")
    link_folder(repo / "shop" / "loop", repo)

    result = scan(repo)

    assert found(result) == SAMPLE_FILES
    assert reasons(result) == {
        "shop/loop": "link to another folder",
        "shortcut": "link to another folder",
    }


def test_does_not_follow_file_links(repo, tmp_path):
    write(tmp_path / "secret.py")
    try:
        (repo / "shortcut.py").symlink_to(tmp_path / "secret.py")
    except OSError:
        pytest.skip("this computer does not allow creating file links")

    result = scan(repo)

    assert found(result) == SAMPLE_FILES
    assert reasons(result) == {"shortcut.py": "link to another file"}


@pytest.mark.skipif(sys.platform == "win32", reason="Windows forbids this file name")
def test_reports_a_file_name_it_cannot_store(repo):
    write(repo / "odd\\name.py")

    result = scan(repo)

    assert found(result) == SAMPLE_FILES
    assert reasons(result) == {"odd\\name.py": "file name we cannot store safely"}


def make_unreadable(monkeypatch, blocked):
    """Make one folder fail to open, the way a permission problem does."""
    real_scandir = os.scandir

    def scandir(path):
        if Path(path) == blocked:
            raise PermissionError(13, "Permission denied", str(path))
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", scandir)


def test_reports_a_folder_it_cannot_open(repo, monkeypatch):
    make_unreadable(monkeypatch, repo / "shop")

    result = scan(repo)

    assert found(result) == ["app.py"]
    assert reasons(result) == {"shop": "cannot be opened: Permission denied"}


def test_fails_if_the_repository_itself_cannot_be_opened(repo, monkeypatch):
    make_unreadable(monkeypatch, repo.resolve())

    with pytest.raises(PermissionError):
        scan(repo)


def test_empty_folder_gives_an_empty_result(tmp_path):
    result = scan(tmp_path)

    assert result.files == ()
    assert result.skipped == ()


def test_clear_errors_for_a_wrong_path(repo):
    with pytest.raises(FileNotFoundError, match="does not exist"):
        scan(repo / "missing")
    with pytest.raises(NotADirectoryError, match="not a folder"):
        scan(repo / "app.py")


def test_scanning_changes_nothing(repo):
    def snapshot():
        return {
            path: (path.stat().st_mtime_ns, path.is_file() and path.read_bytes())
            for path in repo.rglob("*")
        }

    before = snapshot()
    scan(repo)

    assert snapshot() == before
