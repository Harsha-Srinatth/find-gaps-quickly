"""Checks the scan and show commands the way a user runs them."""

from pathlib import Path

import pytest

from find_gaps_quickly import cli, engine, storage
from find_gaps_quickly.ai.base import Reply
from find_gaps_quickly.cli import main


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Keep test maps out of the real home folder."""
    folder = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: folder)
    return folder


@pytest.fixture
def run(capsys):
    """Run a command and return its exit code, normal text and error text."""

    def run_command(*arguments):
        code = main([str(argument) for argument in arguments])
        output = capsys.readouterr()
        return code, output.out, output.err

    return run_command


def test_scan_then_show(repo, run, home):
    code, text, _ = run("scan", repo)

    assert code == 0
    assert "Files       4\n" in text
    assert "1 class, 3 methods, 2 functions" in text
    assert "3 certain, 0 unsure" in text
    assert "4 analysed, 0 unchanged" in text
    [map_file] = (home / ".find-gaps-quickly" / "maps").iterdir()
    assert str(map_file) in text

    code, text, _ = run("show", repo)

    assert code == 0
    assert "shop/cart.py  (used by 2 files)" in text
    assert "shop/payments.py  (used by 1 file)" in text
    assert "Unsure links" not in text


def test_a_file_that_imports_twice_counts_once(repo, run, write):
    write(repo / "shop/payments.py", "from .cart import Cart\nfrom . import cart")
    run("scan", repo)

    assert "shop/cart.py  (used by 2 files)" in run("show", repo)[1]


def test_second_scan_only_analyses_changes(repo, run, write):
    run("scan", repo)
    write(repo / "app.py", "")

    _, text, _ = run("scan", repo)

    assert "1 analysed, 3 unchanged" in text


def test_scanning_never_changes_the_project(repo, run):
    def snapshot():
        return {
            path: (path.stat().st_mtime_ns, path.is_file() and path.read_bytes())
            for path in repo.rglob("*")
        }

    before = snapshot()
    run("scan", repo)
    run("show", repo)

    assert snapshot() == before


def test_show_one_file(repo, run):
    run("scan", repo)

    code, text, _ = run("show", repo, "--file", "shop/payments.py")

    assert code == 0
    assert "line 8: function pay" in text
    assert "line 5: shop/cart.py" in text
    assert "Used by (1)\n  app.py:4" in text


def test_a_file_can_be_typed_as_a_full_path(repo, run):
    run("scan", repo)

    code, text, _ = run("show", repo, "--file", repo.resolve() / "shop" / "cart.py")

    assert code == 0
    assert "File        shop/cart.py" in text


def test_show_lists_everything_that_needs_checking(repo, run, write):
    write(repo / "json.py")
    write(repo / "old.py", "import json\nfrom shop.gone import x")
    write(repo / "broken.py", "def broken(:")
    write(repo / "build/copy.py")
    run("scan", repo)

    _, text, _ = run("show", repo)

    assert "old.py:1 -> json.py" in text
    assert "old.py:2 shop.gone  (no matching file in the repository)" in text
    assert "syntax errors, so their facts are unsure (1)\n  broken.py" in text
    assert "build  (build output)" in text

    _, text, _ = run("show", repo, "--file", "old.py")
    assert "line 1: json.py  (unsure)" in text
    assert "line 2: shop.gone" in text
    _, text, _ = run("show", repo, "--file", "broken.py")
    assert "syntax error in this file" in text


def test_long_lists_say_what_is_hidden(repo, run, write):
    write(repo / "many.py", "\n".join(f"def f{n}(): ..." for n in range(12)))
    run("scan", repo)

    _, short, _ = run("show", repo, "--file", "many.py")
    _, full, _ = run("show", repo, "--file", "many.py", "--all")

    assert "Contains (12)" in short
    assert "f9" in short
    assert "f10" not in short
    assert "... and 2 more. Add --all" in short
    assert "f11" in full
    assert "more. Add" not in full


def test_map_can_be_saved_somewhere_else(repo, run, tmp_path, home):
    map_file = tmp_path / "my.db"

    assert run("scan", repo, "--map", map_file)[0] == 0
    assert run("show", repo, "--map", map_file)[0] == 0
    assert map_file.is_file()
    assert not home.exists()


def test_projects_with_the_same_name_get_different_maps(tmp_path):
    first = engine.default_map_path(tmp_path / "a" / "shop")
    second = engine.default_map_path(tmp_path / "b" / "shop")

    assert first != second


def test_mistakes_give_a_clear_message(repo, run, tmp_path, write):
    def error(*arguments):
        code, text, message = run(*arguments)
        assert (code, text) == (1, "")
        assert "Traceback" not in message
        return message

    write(tmp_path / "other/app.py")
    write(tmp_path / "notes.txt", "my notes " * 200)
    map_file = tmp_path / "my.db"

    assert "does not exist" in error("scan", tmp_path / "typo")
    assert "not a folder" in error("scan", repo / "app.py")
    assert "no map of" in error("show", repo)
    assert "inside the folder" in error("scan", repo, "--map", repo / "my.db")
    assert "not a code map" in error("scan", repo, "--map", tmp_path / "notes.txt")

    run("scan", repo, "--map", map_file)
    assert "not in the map" in error("show", repo, "--map", map_file, "--file", "x.py")
    assert "another folder" in error("show", tmp_path / "other", "--map", map_file)
    assert "another folder" in error("scan", tmp_path / "other", "--map", map_file)


def test_a_failed_scan_leaves_no_files_behind(repo, run, tmp_path, home):
    run("scan", tmp_path / "typo")
    run("scan", repo, "--map", repo / "my.db")

    assert not home.exists()
    assert not (repo / "my.db").exists()


def test_an_outdated_map_asks_for_a_new_scan(repo, run, tmp_path, monkeypatch):
    map_file = tmp_path / "my.db"
    run("scan", repo, "--map", map_file)
    before = map_file.read_bytes()
    monkeypatch.setattr(storage, "SCHEMA_VERSION", storage.SCHEMA_VERSION + 1)

    code, _, message = run("show", repo, "--map", map_file)

    assert code == 1
    assert "another version" in message
    assert map_file.read_bytes() == before  # only a scan may change it
    assert "find-gaps-quickly scan" in message
    assert run("scan", repo, "--map", map_file)[0] == 0
    assert run("show", repo, "--map", map_file)[0] == 0


def test_stopping_a_scan_keeps_the_old_map(repo, run, write, monkeypatch):
    run("scan", repo)
    write(repo / "new.py")

    def stop(_):
        raise KeyboardInterrupt

    monkeypatch.setattr(engine, "_connect_files", stop)
    code, _, message = run("scan", repo)

    assert code == 130
    assert "Nothing from this scan was saved" in message
    assert "Files       4\n" in run("show", repo)[1]


def test_text_from_a_project_cannot_control_the_terminal():
    from find_gaps_quickly.report import safe_text

    assert safe_text(["bad\x1b[2Jname.py", "caf\xe9.py"]) == (
        "bad\\x1b[2Jname.py\ncaf\xe9.py"
    )


def test_an_empty_folder_works(run, tmp_path):
    (tmp_path / "empty").mkdir()

    assert run("scan", tmp_path / "empty")[0] == 0
    assert "Files       0\n" in run("show", tmp_path / "empty")[1]


def test_find_lists_guesses_with_their_words(repo, run):
    run("scan", repo)

    code, text, _ = run("find", repo, "Show the total before you pay", "--limit", 1)

    assert code == 0
    assert "These are guesses from matching words" in text
    assert "1. shop/payments.py  (" in text
    assert "weaker" in text


def test_find_explains_when_nothing_matches(repo, run):
    run("scan", repo)

    assert "No file matches" in run("find", repo, "zebra")[1]


def test_find_with_ai_says_that_code_is_sent(repo, run, monkeypatch):
    class PretendClaude:
        provider = "pretend company"

        def __init__(self, model):
            self.name = model

        def ask(self, *_):
            files = [
                {"path": "shop/payments.py", "reason": "pay() changes", "likely": True},
                {"path": "app.py", "reason": "maybe the menu", "likely": False},
                {"path": "gone.py", "reason": "invented", "likely": True},
            ]
            return Reply(
                data={"requests": [], "files": files},
                seconds=3,
                cost_usd=None,
                input_tokens=1,
                output_tokens=1,
            )

    monkeypatch.setattr(cli, "ClaudeCode", PretendClaude)
    run("scan", repo)

    code, text, warning = run("find", repo, "refund", "--ai", "some-model")

    assert code == 0
    assert "parts of the code to pretend company (some-model)" in warning
    assert "Likely: shop/payments.py\n  pay() changes" in text
    assert "Possible: app.py" in text
    assert "not in the map: gone.py" in text
    assert "Scanned " in text
    assert "Cost        unknown" in text


def test_find_with_the_api_needs_a_model(repo, run):
    run("scan", repo)

    code, text, warning = run("find", repo, "refund", "--api")

    assert (code, text) == (1, "")
    assert "--api also needs --ai" in warning
