"""Checks that the map file is saved safely and never damages other files."""

import sqlite3
from pathlib import Path

import pytest

from find_gaps_quickly import storage
from find_gaps_quickly.languages.python import PythonReader
from find_gaps_quickly.models import SkippedPath, SourceFile
from find_gaps_quickly.storage import CodeMap, MapError

FILE = SourceFile(path="shop/cart.py", language="python")
FACTS = PythonReader().read(
    FILE.path,
    b"from .tax import rate, rule\nimport_module('late')\nclass Cart:\n def add(): ...",
)


@pytest.fixture
def map_path(tmp_path):
    return tmp_path / "maps" / "shop.db"


def save(map_path):
    with CodeMap(map_path) as code_map, code_map.transaction():
        code_map.save_file(FILE, "abc", FACTS)


def test_facts_are_the_same_after_saving(map_path):
    save(map_path)

    with CodeMap(map_path) as code_map:
        assert code_map.files() == [FILE]
        assert code_map.fingerprints() == {"shop/cart.py": "abc"}
        assert tuple(code_map.symbols()) == FACTS.symbols
        assert tuple(code_map.imports()) == FACTS.imports
        assert {str(item.certainty) for item in code_map.imports()} == {
            "certain",
            "unsure",
        }


def test_saving_a_file_again_replaces_its_facts(map_path):
    save(map_path)
    save(map_path)

    with CodeMap(map_path) as code_map:
        assert tuple(code_map.symbols()) == FACTS.symbols
        assert tuple(code_map.imports()) == FACTS.imports


def test_removing_a_file_removes_its_facts(map_path):
    save(map_path)

    with CodeMap(map_path) as code_map:
        with code_map.transaction():
            code_map.remove_files([FILE.path])

        assert code_map.files() == []
        assert code_map.symbols() == []
        assert code_map.imports() == []


def test_a_failed_save_keeps_the_old_map(map_path):
    save(map_path)

    with CodeMap(map_path) as code_map:
        with pytest.raises(RuntimeError), code_map.transaction():
            code_map.remove_files([FILE.path])
            raise RuntimeError("the computer lost power")

        assert code_map.files() == [FILE]
        assert tuple(code_map.symbols()) == FACTS.symbols


def test_remembers_skipped_paths(map_path):
    old = SkippedPath(path="old", reason="build output")
    new = SkippedPath(path=".git", reason="created by a tool")

    with CodeMap(map_path) as code_map:
        with code_map.transaction():
            code_map.replace_skipped([old])
            code_map.replace_skipped([new])

        assert code_map.skipped() == [new]


def test_does_not_touch_the_database_of_another_program(tmp_path):
    path = tmp_path / "photos.db"
    other = sqlite3.connect(path)
    other.execute("CREATE TABLE photos (name TEXT)")
    other.commit()
    other.close()
    before = path.read_bytes()

    with pytest.raises(MapError, match="another program"):
        CodeMap(path)

    assert path.read_bytes() == before


def test_does_not_touch_a_file_that_is_not_a_database(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("my notes " * 200, encoding="utf-8")
    before = path.read_bytes()

    with pytest.raises(MapError, match="not a code map"):
        CodeMap(path)

    assert path.read_bytes() == before


def test_a_folder_is_not_a_map(tmp_path):
    with pytest.raises(MapError, match="Cannot open"):
        CodeMap(tmp_path)


def test_an_older_map_is_emptied_so_it_can_be_filled_again(map_path, monkeypatch):
    save(map_path)
    monkeypatch.setattr(storage, "SCHEMA_VERSION", storage.SCHEMA_VERSION + 1)

    with CodeMap(map_path) as code_map:
        assert code_map.files() == []
    save(map_path)
    with CodeMap(map_path) as code_map:
        assert code_map.files() == [FILE]


def test_two_saves_at_the_same_time_give_a_clear_error(map_path):
    with CodeMap(map_path) as first, CodeMap(map_path) as second:
        second._db.execute("PRAGMA busy_timeout = 0")  # do not wait in this test
        with (
            first.transaction(),
            pytest.raises(MapError, match="locked"),
            second.transaction(),
        ):
            pass


def test_only_storage_uses_the_database():
    code = Path(storage.__file__).parent.rglob("*.py")

    users = {path.name for path in code if "sqlite3" in path.read_text("utf-8")}

    assert users == {"storage.py"}
