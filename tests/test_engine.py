"""Checks that the map follows the repository and only repeats needed work."""

import sqlite3
import sys
import time
from types import SimpleNamespace

import pytest

from find_gaps_quickly import engine
from find_gaps_quickly.engine import UpdateReport, update_map
from find_gaps_quickly.languages.python import PythonReader
from find_gaps_quickly.storage import CodeMap, MapError


@pytest.fixture
def code_map(tmp_path):
    with CodeMap(tmp_path / "map.db") as opened:
        yield opened


def report(analysed=0, unchanged=0, removed=0):
    return UpdateReport(analysed=analysed, unchanged=unchanged, removed=removed)


def names(code_map):
    return {symbol.name for symbol in code_map.symbols()}


def test_first_update_analyses_everything(repo, code_map):
    assert update_map(repo, code_map) == report(analysed=4)
    assert names(code_map) == {
        "main",
        "Cart",
        "Cart.__init__",
        "Cart.add",
        "Cart.total",
        "pay",
    }


def test_second_update_analyses_nothing(repo, code_map, monkeypatch):
    update_map(repo, code_map)
    before = (code_map.symbols(), code_map.imports())

    def must_not_run(*_):
        raise AssertionError("an unchanged file was analysed again")

    monkeypatch.setattr(PythonReader, "read", must_not_run)

    assert update_map(repo, code_map) == report(unchanged=4)
    assert (code_map.symbols(), code_map.imports()) == before


def test_only_the_changed_file_is_analysed(repo, code_map, write):
    update_map(repo, code_map)
    write(repo / "shop/payments.py", "def refund(): ...")

    assert update_map(repo, code_map) == report(analysed=1, unchanged=3)
    assert "refund" in names(code_map)
    assert "pay" not in names(code_map)


def test_new_deleted_and_renamed_files(repo, code_map, write):
    update_map(repo, code_map)
    write(repo / "new.py", "def new(): ...")
    (repo / "app.py").unlink()
    (repo / "shop/cart.py").rename(repo / "shop/basket.py")

    assert update_map(repo, code_map) == report(analysed=2, unchanged=2, removed=2)
    assert [file.path for file in code_map.files()] == [
        "new.py",
        "shop/__init__.py",
        "shop/basket.py",
        "shop/payments.py",
    ]


def test_a_better_reader_analyses_everything_again(repo, code_map, monkeypatch):
    update_map(repo, code_map)
    monkeypatch.setattr(PythonReader, "version", PythonReader.version + 1)

    assert update_map(repo, code_map) == report(analysed=4)


def test_a_file_that_becomes_unreadable_is_removed_and_reported(repo, code_map):
    update_map(repo, code_map)
    (repo / "app.py").write_bytes(b"\xff\xfe\x00")

    assert update_map(repo, code_map) == report(unchanged=3, removed=1)
    assert "main" not in names(code_map)
    [skipped] = code_map.skipped()
    assert skipped.path == "app.py"
    assert "not readable as text" in skipped.reason


def test_a_file_that_cannot_be_opened_is_reported(repo, code_map, monkeypatch):
    blocked = repo.resolve() / "app.py"
    real_read = type(blocked).read_bytes

    def read_bytes(path):
        if path == blocked:
            raise PermissionError(13, "Permission denied", str(path))
        return real_read(path)

    monkeypatch.setattr(type(blocked), "read_bytes", read_bytes)

    assert update_map(repo, code_map) == report(analysed=3)
    [skipped] = code_map.skipped()
    assert (skipped.path, skipped.reason) == (
        "app.py",
        "cannot be opened: Permission denied",
    )


def test_syntax_errors_are_listed(repo, code_map, write):
    write(repo / "broken.py", "def broken(:")

    update_map(repo, code_map)

    assert code_map.files_with_syntax_errors() == ["broken.py"]


def test_a_map_belongs_to_one_folder(repo, code_map, tmp_path, write):
    write(tmp_path / "other/app.py")
    update_map(repo, code_map)

    with pytest.raises(MapError, match="another folder"):
        update_map(tmp_path / "other", code_map)

    assert len(code_map.files()) == 4


def links(code_map):
    return [
        (str(link.location), link.target, str(link.certainty))
        for link in code_map.links()
    ]


def missing(code_map):
    return [(str(item.location), item.module) for item in code_map.missing_imports()]


def test_files_are_connected(repo, code_map):
    update_map(repo, code_map)

    assert links(code_map) == [
        ("app.py:3", "shop/cart.py", "certain"),
        ("app.py:4", "shop/payments.py", "certain"),
        ("shop/payments.py:5", "shop/cart.py", "certain"),
    ]
    assert missing(code_map) == []


def test_a_deleted_file_changes_the_links_of_unchanged_files(repo, code_map):
    update_map(repo, code_map)
    (repo / "shop/cart.py").unlink()

    assert update_map(repo, code_map) == report(unchanged=3, removed=1)
    assert links(code_map) == [("app.py:4", "shop/payments.py", "certain")]
    assert missing(code_map) == [
        ("app.py:3", "shop.cart"),
        ("shop/payments.py:5", ".cart"),
    ]


def test_updating_again_does_not_save_anything_twice(repo, code_map, write):
    write(repo / "old.py", "from shop.gone import x")
    update_map(repo, code_map)
    before = (links(code_map), missing(code_map))

    update_map(repo, code_map)

    assert (links(code_map), missing(code_map)) == before
    assert missing(code_map) == [("old.py:1", "shop.gone")]


def test_files_are_not_connected_again_when_nothing_changed(
    repo, code_map, monkeypatch
):
    update_map(repo, code_map)
    before = links(code_map)

    def must_not_run(*_):
        raise AssertionError("the files were connected again")

    monkeypatch.setattr(PythonReader, "link", must_not_run)
    update_map(repo, code_map)

    assert links(code_map) == before != []


def test_files_are_connected_again_after_a_python_upgrade(
    repo, code_map, monkeypatch, write
):
    """A newer Python can come with a module that has the same name as our file."""
    write(repo / "basket.py")
    write(repo / "main.py", "import basket")
    update_map(repo, code_map)
    assert ("main.py:1", "basket.py", "certain") in links(code_map)

    monkeypatch.setattr(sys, "stdlib_module_names", frozenset({"basket"}))
    monkeypatch.setattr(engine.sys, "version_info", SimpleNamespace(major=3, minor=99))

    assert update_map(repo, code_map) == report(unchanged=6)
    assert ("main.py:1", "basket.py", "unsure") in links(code_map)


def test_an_unexpected_error_keeps_the_old_map(repo, code_map, monkeypatch, write):
    update_map(repo, code_map)
    before = (code_map.fingerprints(), links(code_map))
    write(repo / "app.py", "changed = True")  # read and saved before the error
    write(repo / "shop/payments.py", "changed = True")
    real_read = PythonReader.read

    def broken_read(reader, path, code):
        if path == "shop/payments.py":
            raise RuntimeError("a mistake in the reader")
        return real_read(reader, path, code)

    monkeypatch.setattr(PythonReader, "read", broken_read)

    with pytest.raises(RuntimeError, match="a mistake in the reader"):
        update_map(repo, code_map)

    assert (code_map.fingerprints(), links(code_map)) == before


def test_after_an_error_the_other_files_are_not_read(
    repo, code_map, monkeypatch, write
):
    for number in range(300):
        write(repo / f"many/file_{number}.py")
    read = []
    real_read = PythonReader.read

    def slow_read(reader, path, code):
        read.append(path)
        time.sleep(0.002)
        return real_read(reader, path, code)

    def broken_save(*_):
        raise RuntimeError("the disk is full")

    monkeypatch.setattr(PythonReader, "read", slow_read)
    monkeypatch.setattr(CodeMap, "save_file", broken_save)

    with pytest.raises(RuntimeError, match="the disk is full"):
        update_map(repo, code_map)

    assert len(read) < 150


def test_a_problem_right_after_opening_is_explained(repo, tmp_path, monkeypatch):
    path = tmp_path / "map.db"
    CodeMap(path).close()

    def broken(*_):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(CodeMap, "about", broken)

    with pytest.raises(MapError, match="Cannot read the map"):
        engine.open_map_to_read(repo, path)
    path.unlink()  # Windows refuses this while the map is still open
