"""Checks designs with a pretend AI. No test here uses a real one."""

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from find_gaps_quickly import cli, engine
from find_gaps_quickly.ai.base import AIError, Reply
from find_gaps_quickly.ai.designer import DESIGN_SHAPE, design_feature
from find_gaps_quickly.cli import main
from find_gaps_quickly.design_report import _label as design_label
from find_gaps_quickly.design_report import design_report
from find_gaps_quickly.evaluation.predict import design_tool
from find_gaps_quickly.storage import MapError

GOOD = {
    "summary": "Customers can get their money back.",
    "changes": [
        {"path": "shop/cart.py", "names": ["Cart.total"], "what": "Leave out refunds."}
    ],
    "new_files": [
        {
            "path": "shop/refunds.py",
            "purpose": "Pays money back.",
            "uses": ["shop/payments.py"],
            "used_by": ["app.py"],
        }
    ],
    "risks": [{"text": "Totals can be wrong.", "path": "shop/cart.py", "name": "add"}],
    "questions": ["Who may give a refund?"],
}


class PretendClaude:
    provider = "pretend company"

    def __init__(self, data=GOOD):
        self.name = "some-model"
        self.data = data

    def ask_about_folder(self, instructions, question, shape, time_limit, folder):
        self.question, self.shape, self.folder = question, shape, folder
        self.seen = {
            path.relative_to(folder).as_posix(): path.read_bytes()
            for path in folder.rglob("*")
            if path.is_file()
        }
        data = self.data(folder) if callable(self.data) else self.data
        return Reply(
            data=data, seconds=3, cost_usd=0.25, input_tokens=1, output_tokens=1
        )


@pytest.fixture
def scan(repo, tmp_path):
    def run_scan():
        path = tmp_path / "map.db"
        with engine.open_map_to_update(repo, path) as code_map:
            engine.update_map(repo, code_map)
        return path

    return run_scan


@pytest.fixture
def design(repo, scan):
    """Design a feature with one pretend answer, and return the design and report."""

    def run_design(**changes):
        with engine.open_map_to_read(repo, scan()) as code_map:
            made, reply = design_feature(
                PretendClaude(GOOD | changes), code_map, repo, "Refunds"
            )
            return made, design_report(code_map, "Refunds", made, reply)

    return run_design


def test_the_ai_sees_only_the_mapped_files(repo, scan, write):
    """Passwords are often saved next to the code."""
    write(repo / ".env", "PASSWORD=1")
    write(repo / "settings.json", "{}")
    model = PretendClaude()
    path = scan()
    write(repo / "secret.txt", "later")

    with engine.open_map_to_read(repo, path) as code_map:
        design_feature(model, code_map, repo, "Refunds")

    assert sorted(model.seen) == [
        "app.py",
        "shop/__init__.py",
        "shop/cart.py",
        "shop/payments.py",
    ]
    assert model.seen["shop/cart.py"] == (repo / "shop/cart.py").read_bytes()
    assert not model.folder.exists()  # the copy is deleted afterwards
    assert (model.question, model.shape) == ("Feature:\nRefunds", DESIGN_SHAPE)


def test_the_copy_is_deleted_after_an_error(repo, scan):
    def fail(folder):
        raise AIError("No answer")

    model = PretendClaude(fail)
    with (
        engine.open_map_to_read(repo, scan()) as code_map,
        pytest.raises(AIError, match="No answer"),
    ):
        design_feature(model, code_map, repo, "Refunds")

    assert model.seen
    assert not model.folder.exists()


def test_a_copy_that_cannot_be_deleted_does_not_lose_the_answer(
    repo, scan, monkeypatch, caplog
):
    """On Windows, a program that still uses the folder can block this."""

    def blocked(path, **_):
        raise PermissionError(13, "in use", str(path))

    model = PretendClaude()
    path = scan()
    with (
        monkeypatch.context() as patch,
        engine.open_map_to_read(repo, path) as code_map,
    ):
        patch.setattr("os.rmdir", blocked)
        patch.setattr("os.unlink", blocked)
        made, _ = design_feature(model, code_map, repo, "Refunds")

    assert made.changes
    assert "Please delete it yourself" in caplog.text
    assert str(model.folder) in caplog.text
    shutil.rmtree(model.folder)


def test_a_folder_that_became_a_link_is_never_followed(repo, scan, tmp_path):
    """The files outside are even the same, but they are not part of the project."""
    path = scan()
    outside = (repo / "shop").rename(tmp_path / "outside")
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(outside), str(repo / "shop"))
    else:
        (repo / "shop").symlink_to(outside)
    model = PretendClaude()

    with (
        engine.open_map_to_read(repo, path) as code_map,
        pytest.raises(MapError, match="changed after the last scan"),
    ):
        design_feature(model, code_map, repo, "Refunds")

    assert not hasattr(model, "seen")


@pytest.mark.parametrize("change", ["edited", "deleted"])
def test_an_old_map_is_refused_before_anything_is_sent(repo, scan, write, change):
    """The line numbers would be wrong."""
    path = scan()
    if change == "edited":
        write(repo / "shop/cart.py", "x = 1\n")
    else:
        (repo / "shop/cart.py").unlink()
    model = PretendClaude()

    with (
        engine.open_map_to_read(repo, path) as code_map,
        pytest.raises(MapError, match=r"shop/cart.py changed after the last scan"),
    ):
        design_feature(model, code_map, repo, "Refunds")

    assert not hasattr(model, "seen")


def test_names_get_their_real_place(design):
    made, text = design()

    [change] = made.changes
    assert [str(name.location) for name in change.names] == ["shop/cart.py:11"]
    assert "- `shop/cart.py`: Leave out refunds." in text
    assert "`Cart.total` at `shop/cart.py:11`" in text
    # "add" is short for Cart.add, and only one name ends like that.
    assert "Totals can be wrong. (`Cart.add` at `shop/cart.py:8`)" in text
    assert made.doubts == ()
    assert "Could not be confirmed" not in text


@pytest.mark.parametrize("line_end", ["\n", "\r\n", "\r"])
def test_constants_and_fields_are_found_as_text(design, repo, line_end):
    """The map only knows functions and classes, but these are real names too."""
    lines = ["print(LIMIT)", "LIMIT = 3", "class Order:", "    paid: bool", "run(x)"]
    (repo / "order.py").write_bytes(line_end.join(lines).encode())
    names = ["LIMIT", "Order.paid", "x", "LIM", "a b"]
    change = {"path": "order.py", "names": names, "what": "x"}

    made, text = design(changes=[change])

    assert "`LIMIT` at `order.py:2`, found as text" in text
    assert "`Order.paid` at `order.py:4`, found as text" in text
    assert "`x` at `order.py:5`, found as text" in text
    assert made.doubts == (
        "The name LIM is not in order.py.",
        "The name a b is not in order.py.",
    )


@pytest.mark.parametrize("name", ["Payment.refund", "refund", "Order.refund"])
def test_invented_names_are_never_shown_as_found(design, repo, write, name):
    """The word is in the file, but only in a comment or in another class."""
    write(
        repo / "order.py",
        "# refund\nclass Order:\n    x = 1\nclass Other:\n    refund = 1\n"
        if name == "Order.refund"
        else "class Order:\n    x = 1  # refund\n",
    )
    change = {"path": "order.py", "names": [name], "what": "x"}

    made, text = design(changes=[change])

    assert made.doubts == (f"The name {name} is not in order.py.",)
    assert "found as text" not in text


def test_names_in_broken_code_are_unsure(design, repo, write):
    write(repo / "bad.py", "def pay():\n    pass\ndef (:\n")
    change = {"path": "bad.py", "names": ["pay"], "what": "x"}

    assert "`pay` at `bad.py:1`, unsure" in design(changes=[change])[1]


def test_what_could_break_comes_from_the_map(design, repo, write):
    write(repo / "tests/test_cart.py", "from shop.cart import Cart\n")

    _, text = design()

    part = text.partition("What could break")[2].partition("Questions")[0]
    assert "Other files that import a changed file (2):" in part
    assert "- `app.py` uses `shop/cart.py`" in part
    assert "- `shop/payments.py` uses `shop/cart.py`" in part
    assert "Tests that import a changed file, so run them (1):" in part
    assert "- `tests/test_cart.py` uses `shop/cart.py`" in part


def test_an_unsure_user_is_marked(design, repo, write):
    write(repo / "tool/cart.py", "")
    write(repo / "tool/run.py", "import cart\n")
    change = {"path": "tool/cart.py", "names": [], "what": "x"}

    text = design(changes=[change], new_files=[])[1]

    assert "- `tool/run.py` uses `tool/cart.py` (unsure)" in text


def test_a_long_list_says_what_it_hides(design, repo, write):
    for number in range(12):
        write(repo / f"use{number:02}.py", "import shop.cart\n")

    assert "- ... and 4 more" in design()[1]


def test_no_users_is_said_carefully(design):
    change = {"path": "app.py", "names": [], "what": "Start it."}

    text = design(changes=[change])[1]

    assert "No other file imports the changed files. The map only knows" in text


def test_the_diagrams_show_real_imports_and_proposed_ones(design):
    _, text = design()
    before, after = (part.partition("```\n")[0] for part in text.split("mermaid\n")[1:])

    # f1 app.py, f2 cart.py, f3 payments.py, f4 refunds.py
    assert 'f1["app.py"]' in before
    assert {"  f1 --> f2", "  f1 --> f3", "  f3 --> f2"} <= set(before.splitlines())
    assert "refunds" not in before
    assert "==>" not in before
    assert 'f4["shop/refunds.py"]' in after
    assert {"  f1 ==> f4", "  f4 ==> f3", "  f1 --> f2"} <= set(after.splitlines())
    assert "  class f2 changed" in after
    assert "  class f4 new" in after
    assert "class f1" not in after


def test_boxes_have_short_names_that_differ(design, repo, write):
    paths = ("a/shop/cart.py", "b/shop/cart.py", "shop/cart.py", "a/b/c/one.py")
    for path in paths:
        write(repo / path)
    changes = [{"path": path, "names": [], "what": "x"} for path in paths]

    text = design(changes=changes, new_files=[])[1]

    for name in ("a/shop/cart.py", "b/shop/cart.py", "shop/cart.py", "c/one.py"):
        assert f'["{name}"]' in text


def test_an_unsure_import_is_dotted(design, repo, write):
    # The name is missing in the file, or the module may come from somewhere else.
    write(repo / "tool/cart.py", "")
    write(repo / "tool/run.py", "import cart\n")
    changes = [
        {"path": path, "names": [], "what": "x"}
        for path in ("tool/cart.py", "tool/run.py")
    ]

    text = design(changes=changes, new_files=[])[1]

    assert "f2 -.-> f1" in text


@pytest.mark.parametrize(
    ("changes", "doubt"),
    [
        (
            {"changes": [{"path": "gone.py", "names": [], "what": "Fix it."}]},
            "change gone.py, which is not in the map: Fix it.",
        ),
        (
            {"changes": [{"path": "app.py", "names": ["nope()"], "what": "x"}]},
            "The name nope is not in app.py",
        ),
        (
            {"risks": [{"text": "x", "path": "../a.py", "name": ""}]},
            "A risk names ../a.py, which is not in the map",
        ),
    ],
)
def test_what_the_map_does_not_know_is_kept_apart(design, changes, doubt):
    made, text = design(**changes)

    assert [doubt in item for item in made.doubts] == [True]
    assert doubt in text.partition("Could not be confirmed")[2]
    assert doubt not in text.partition("Could not be confirmed")[0]


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        ("app.py", "it already exists"),
        ("README.md", "it already exists"),  # not in the map, but on the disk
        ("../out.py", "not a good path"),
        ("C:/x.py", "not a good path"),
        ("", "not a good path"),
        ("a:b.py", "not a good path"),
        ("D:x.py", "not a good path"),
        ("shop/con.py", "not a good path"),
        ("a\0.py", "not a good path"),
        ("a%%{init: {}}%%.py\n", "not a good path"),
    ],
)
def test_new_files_must_be_new_and_inside_the_project(design, path, reason):
    new = {"path": path, "purpose": "x", "uses": [], "used_by": []}

    made, _ = design(new_files=[new])

    assert made.new_files == ()
    assert reason in made.doubts[0]


def test_new_files_can_only_connect_to_files_that_exist(design):
    new = {"purpose": "x", "used_by": []}

    made, _ = design(
        new_files=[
            new | {"path": "a.py", "uses": ["b.py", "gone.py", "a.py"]},
            new | {"path": "b.py", "uses": ["app.py"]},
        ]
    )

    assert [file.uses for file in made.new_files] == [("b.py",), ("app.py",)]
    assert made.doubts == ("The AI connects a.py to gone.py, which is not in the map.",)


def test_the_same_file_twice_is_one_change(design):
    change = {"path": "shop/cart.py", "names": ["Cart.add"], "what": "First."}
    other = {"path": ".\\shop\\cart.py", "names": ["Cart.add", "Cart"], "what": "Next."}

    [made] = design(changes=[change, other])[0].changes

    assert made.what == "First. Next."
    assert [name.text for name in made.names] == ["Cart.add", "Cart"]


def test_full_paths_into_the_copy_are_understood(repo, scan):
    """The AI works in the copy, so it sees those paths."""

    def answer(folder):
        path = str(folder / "shop" / "cart.py")
        return GOOD | {"changes": [{"path": path, "names": [], "what": "x"}]}

    with engine.open_map_to_read(repo, scan()) as code_map:
        made, _ = design_feature(PretendClaude(answer), code_map, repo, "Refunds")

    assert [change.path for change in made.changes] == ["shop/cart.py"]


def test_text_from_the_ai_cannot_become_a_picture_or_a_link(design):
    """A picture from the internet could tell someone what is in your code."""
    bad = '![x](http://bad.example/?q=1) <img src="http://bad.example">\n\n# `Hi` *you*'

    _, text = design(
        summary=bad,
        questions=[bad, "Is shop/__init__.py used by pay_now?"],
        risks=[{"text": bad, "path": "", "name": ""}],
    )

    # Viewers show code marks as plain text, so only look at what is outside them.
    outside = re.sub(r"(?<!\\)`[^`\n]*`", "", text)
    assert "bad.example" in text
    assert "bad.example" not in outside
    assert "![" not in outside
    assert " <img" not in outside
    assert "\n# `Hi" not in text
    assert r"\`Hi\` \*you\*" in text
    assert r"Is shop/\_\_init\_\_.py used by pay_now?" in text


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("See https://bad.example/?q=1 now", "See `https://bad.example/?q=1` now"),
        ("(www.bad.example)", "`(www.bad.example)`"),
        ("# Approved", r"\# Approved"),
        ("> quote", r"\> quote"),
        ("- item", r"\- item"),
        ("1. item", r"1\. item"),
        ("Pay 1.5 - or C#", "Pay 1.5 - or C#"),
    ],
)
def test_text_stays_plain_text(design, text, shown):
    """Some viewers make a link of every web address, even without Markdown."""
    _, report = design(summary=text, questions=[text])

    assert f"## Summary\n\n{shown}\n" in report
    assert f"\n- {shown}\n" in report


def test_names_cannot_break_out_of_a_diagram():
    """Linux allows almost every sign in a file name."""
    name = 'a"]\n```\nclick f1 "http:x" #1;<b>%%{init:{}}%%.py'

    label = design_label(name)

    assert re.fullmatch(r"([\w ./-]|#\d+;)*", label)
    assert design_label("shop/new_cart-2.py") == "shop/new_cart-2.py"


@pytest.mark.parametrize(
    "changes",
    [
        {"summary": None},
        {"changes": None},
        {"changes": ["app.py"]},
        {"changes": [{"path": "app.py", "what": "x"}]},
        {"changes": [{"path": "app.py", "names": "main", "what": "x"}]},
        {"changes": [{"path": "app.py", "names": [1], "what": "x"}]},
        {"new_files": [{"path": "a.py"}]},
        {"risks": [{"text": "x", "path": None, "name": ""}]},
        {"questions": "why"},
        {"changes": ""},
        {"changes": {}},
        {"new_files": {}},
        {"risks": {}},
    ],
)
def test_a_wrong_shape_is_an_error(design, changes):
    with pytest.raises(AIError, match="a shape we cannot use"):
        design(**changes)


def test_an_empty_design_says_so(design):
    empty = {"changes": [], "new_files": [], "risks": [], "questions": []}

    _, text = design(**empty)

    assert "None that we could confirm." in text
    assert "None named. That does not mean there are none." in text
    assert "mermaid" not in text


def test_the_shape_follows_the_rules_for_providers():
    """Providers want every field to be required, and no other fields."""

    def check(shape):
        if shape["type"] == "object":
            assert shape["required"] == list(shape["properties"])
            assert shape["additionalProperties"] is False
            for inner in shape["properties"].values():
                check(inner)
        elif shape["type"] == "array":
            check(shape["items"])

    check(DESIGN_SHAPE)
    json.dumps(DESIGN_SHAPE)


def test_the_accuracy_test_scores_the_files_to_change(repo, scan):
    with engine.open_map_to_read(repo, scan()) as code_map:
        found = design_tool(PretendClaude())(code_map, repo, "Refunds")

    assert (found.files, found.cost_usd) == (("shop/cart.py",), 0.25)


# The command


@pytest.fixture
def command(repo, scan, capsys, monkeypatch):
    asked = []

    class Claude(PretendClaude):
        def __init__(self, name):
            super().__init__()
            self.name = name
            asked.append(self)

    monkeypatch.setattr(cli, "ClaudeCode", Claude)
    path = scan()

    def run(*extra):
        arguments = ["design", repo, "Refunds", "--ai", "m", "--map", path, *extra]
        code = main([str(argument) for argument in arguments])
        output = capsys.readouterr()
        return code, output.out, output.err, asked

    return run


def test_the_command_prints_and_saves_the_design(command, tmp_path):
    file = tmp_path / "refunds.md"

    code, text, warning, _ = command("--save", file)

    assert code == 0
    assert text.startswith("# Design of a new feature\n\n**Feature:** Refunds\n")
    assert "The AI needed 3 s. Estimated cost: about $0.25." in text
    assert "pretend company (m) can now read every Python file" in warning
    assert file.read_text(encoding="utf-8") == text


def test_a_bad_place_to_save_is_found_before_asking(command, repo, tmp_path):
    (tmp_path / "old.md").write_text("mine")

    for file, reason in (
        (repo / "design.md", "never changed"),
        (tmp_path / "old.md", "already exists"),
        (tmp_path / "no" / "x.md", "does not exist"),
    ):
        code, _, message, asked = command("--save", file)
        assert (code, asked) == (1, [])
        assert reason in message

    assert (tmp_path / "old.md").read_text() == "mine"
    assert not (repo / "design.md").exists()


def test_a_paid_answer_is_not_lost_when_saving_fails(command, tmp_path, monkeypatch):
    real_open = Path.open

    def fail(path, *arguments, **options):
        if path.name == "x.md":
            raise PermissionError("no")
        return real_open(path, *arguments, **options)

    monkeypatch.setattr(Path, "open", fail)

    code, text, message, _ = command("--save", tmp_path / "x.md")

    assert code == 0
    assert text.startswith("# Design")
    assert "Could not save" in message
