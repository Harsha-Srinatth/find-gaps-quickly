"""Checks the read-only tools that an AI can use in one folder."""

import subprocess
import sys

import pytest

from find_gaps_quickly.ai import folder_tools
from find_gaps_quickly.ai.folder_tools import FolderTools


@pytest.fixture
def folder(tmp_path):
    project = tmp_path / "project"
    (project / "shop").mkdir(parents=True)
    (project / "shop" / "cart.py").write_bytes(
        b"class Cart:\r\n    total = 0\r\n\x0c\r\ndef pay():\r\n    pass\r\n"
    )
    (project / "app.py").write_bytes(b"from shop import cart\n")
    (tmp_path / "secret.py").write_text("PASSWORD = 'private'\n")
    return project


@pytest.mark.parametrize(
    ("name", "inputs", "result"),
    [
        ("find_files", {"text": ""}, "app.py\nshop/cart.py"),
        ("find_files", {"text": ".\\SHOP\\"}, "shop/cart.py"),
        ("find_files", {"text": "nowhere"}, "nothing"),
        (
            "search",
            {"text": "CART", "path": ""},
            "app.py:1: from shop import cart\nshop/cart.py:1: class Cart:",
        ),
        ("search", {"text": "cart", "path": "shop/"}, "shop/cart.py:1: class Cart:"),
        # The form feed in line 3 must not move the numbers.
        ("search", {"text": "def pay()", "path": ""}, "shop/cart.py:4: def pay():"),
        ("search", {"text": "c.*t", "path": ""}, "nothing"),
        (
            "read_file",
            {"path": "./shop/cart.py", "first_line": 4},
            "4: def pay():\n5:     pass",
        ),
        ("read_file", {"path": "app.py", "first_line": 0}, "1: from shop import cart"),
        ("read_file", {"path": "app.py", "first_line": 9}, "The file has 1 lines."),
    ],
)
def test_good_requests(folder, name, inputs, result):
    assert FolderTools(folder).run(name, inputs) == (result, True)


@pytest.mark.parametrize(
    ("name", "inputs"),
    [
        ("read_file", {"path": "../secret.py", "first_line": 1}),
        ("read_file", {"path": "shop/../../secret.py", "first_line": 1}),
        ("read_file", {"path": "FULL PATH", "first_line": 1}),
        ("read_file", {"path": "app.py"}),
        ("read_file", {"path": "app.py", "first_line": "1"}),
        ("search", {"text": " ", "path": ""}),
        ("run_program", {"text": "x"}),
        ("find_files", None),
    ],
)
def test_bad_requests_are_explained(folder, name, inputs):
    if inputs and inputs.get("path") == "FULL PATH":
        inputs = inputs | {"path": str(folder.parent / "secret.py")}

    text, worked = FolderTools(folder).run(name, inputs)

    assert not worked
    assert text.startswith("There is no such")
    assert "private" not in text


def test_links_are_not_followed(folder):
    try:
        (folder / "link.py").symlink_to(folder.parent / "secret.py")
        (folder / "outside").symlink_to(folder.parent, target_is_directory=True)
    except OSError:
        pytest.skip("this computer does not allow links")
    tools = FolderTools(folder)

    assert tools.run("find_files", {"text": ""}) == ("app.py\nshop/cart.py", True)
    assert tools.run("search", {"text": "PASSWORD", "path": ""})[0] == "nothing"


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has junctions")
def test_windows_junctions_are_not_followed(folder):
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(folder / "outside"), str(folder.parent)],
        check=True,
        capture_output=True,
    )

    tools = FolderTools(folder)

    assert tools.run("find_files", {"text": ""}) == ("app.py\nshop/cart.py", True)


def test_a_long_file_is_read_in_parts(folder, monkeypatch):
    monkeypatch.setattr(folder_tools, "RESULT_LETTERS", 20)
    lines = [f"line {number}" for number in range(1, 6)]
    (folder / "app.py").write_text("\n".join([*lines, "x" * 50, "end"]))
    tools = FolderTools(folder)

    seen, start = [], 1
    while True:
        text, _ = tools.run("read_file", {"path": "app.py", "first_line": start})
        *shown, last = text.split("\n")
        if "Go on with" not in last:
            seen.append(last)
            break
        seen += shown
        start = int(last.split()[-1])

    assert seen == [
        *(f"{number}: line {number}" for number in range(1, 6)),
        f"6: {'x' * 17}",
        "7: end",
    ]


def test_many_results_say_how_many_are_left_out(folder, monkeypatch):
    (folder / "many.py").write_text("again\n" * 500)
    tools = FolderTools(folder)

    text, _ = tools.run("search", {"text": "again", "path": ""})

    assert len(text.split("\n")) == 201
    assert text.endswith("... and 300 more. Use a longer text to see fewer.")
    monkeypatch.setattr(folder_tools, "RESULT_LETTERS", 40)
    text, _ = tools.run("search", {"text": "again", "path": ""})
    assert text == "many.py:1: again\nmany.py:2: again\n... and 498 more. " + (
        "Use a longer text to see fewer."
    )
