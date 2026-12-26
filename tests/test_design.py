"""Checks designs with a pretend AI. No test here uses a real one."""

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from find_gaps_quickly import cli, engine
from find_gaps_quickly.ai.base import AIError, Reply
from find_gaps_quickly.ai.designer import (
    DESIGN_SHAPE,
    SUGGEST_SHAPE,
    design_feature,
    suggest_features,
)
from find_gaps_quickly.cli import main
from find_gaps_quickly.design_report import _label as design_label
from find_gaps_quickly.design_report import design_report, suggestions_report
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


def link_folder(link, target):
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Keep test copies out of the real home folder."""
    folder = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: folder)
    return folder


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
    assert (model.question, model.shape) == ("Feature:\nRefunds", DESIGN_SHAPE)


def test_a_file_that_the_scan_skipped_is_not_new(repo, scan):
    """Otherwise, one unreadable file would block the command forever."""
    (repo / "odd.py").write_bytes("x = 1".encode("utf-16"))
    path = scan()
    model = PretendClaude()

    with engine.open_map_to_read(repo, path) as code_map:
        assert [item.path for item in code_map.skipped()] == ["odd.py"]
        design_feature(model, code_map, repo, "Refunds")

    assert "odd.py" not in model.seen


def test_the_copy_is_kept_and_follows_the_project(repo, scan, write, home):
    """A new copy is slow, because Windows checks every new file for viruses."""

    def design_once():
        with engine.open_map_to_read(repo, scan()) as code_map:
            design_feature(model, code_map, repo, "Refunds")

    model = PretendClaude()
    design_once()
    assert model.folder.is_relative_to(home / ".find-gaps-quickly" / "copies")
    same = model.folder / "app.py"
    written = same.stat().st_mtime_ns
    write(model.folder / "shop/planted.py", "x = 1")

    (repo / "shop/payments.py").rename(repo / "shop/money.py")
    write(repo / "shop/cart.py", "class Cart:\n    pass\n")
    design_once()

    assert sorted(model.seen) == [
        "app.py",
        "shop/__init__.py",
        "shop/cart.py",
        "shop/money.py",
    ]
    assert model.seen["shop/cart.py"] == b"class Cart:\n    pass\n"
    assert same.stat().st_mtime_ns == written


@pytest.fixture
def ask(repo, scan):
    """Design a feature with this pretend AI, and return it."""

    def run(model=None):
        model = model or PretendClaude()
        with engine.open_map_to_read(repo, scan()) as code_map:
            model.design, _ = design_feature(model, code_map, repo, "Refunds")
        return model

    return run


def test_an_edit_of_the_same_length_reaches_the_copy(repo, ask, write):
    write(repo / "size.py", "x = 1\n")
    ask()
    write(repo / "size.py", "x = 2\n")

    assert ask().seen["size.py"] == b"x = 2\n"


def test_a_half_written_copy_is_repaired(repo, ask, write):
    copied = ask().folder / "shop/cart.py"
    write(copied, "class Ca")

    assert ask().seen["shop/cart.py"] == (repo / "shop/cart.py").read_bytes()


@pytest.mark.parametrize("place", ["shop", "extra", ""])
def test_a_link_in_the_copy_never_changes_other_files(
    repo, ask, tmp_path, write, place
):
    """It could even lead back to the project, which we promised never to change."""
    outside = tmp_path / "outside"
    write(outside / "cart.py", "mine")
    write(outside / "notes.txt", "mine")
    folder = ask().folder
    (folder / place).exists() and shutil.rmtree(folder / place)
    link_folder(folder / place, outside)

    model = ask()

    assert {path.name: path.read_text() for path in outside.iterdir()} == {
        "cart.py": "mine",
        "notes.txt": "mine",
    }
    assert model.seen["shop/cart.py"] == (repo / "shop/cart.py").read_bytes()
    assert not (folder / "extra").exists()


def test_a_folder_can_become_a_file_and_the_reverse(repo, ask, write):
    write(repo / "one.py/two.py", "x = 1\n")
    write(repo / "three.py", "x = 1\n")
    ask()
    shutil.rmtree(repo / "one.py")
    write(repo / "one.py", "x = 2\n")
    (repo / "three.py").unlink()
    write(repo / "three.py/four.py", "x = 3\n")

    seen = ask().seen

    assert (seen["one.py"], seen["three.py/four.py"]) == (b"x = 2\n", b"x = 3\n")


def test_a_new_folder_name_is_used_in_the_copy(repo, ask):
    """On Windows, Shop and shop are the same folder, but not in the map."""
    ask()
    (repo / "shop").rename(repo / "moving")
    (repo / "moving").rename(repo / "Shop")

    assert "Shop/cart.py" in ask().seen


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such settings")
def test_other_users_cannot_read_the_copy(ask):
    folder = ask().folder
    folder.chmod(0o755)

    assert ask().folder.stat().st_mode & 0o777 == 0o700


def test_a_scan_during_the_answer_changes_nothing(repo, scan, ask, write):
    """The answer is about the older code, so it is checked with the older map."""

    def answer(_):
        write(repo / "late.py", "x = 1\n")
        write(repo / "shop/cart.py", "\n\n\n\n" + cart)
        scan()
        return GOOD | {"summary": "See invented_name."}

    cart = (repo / "shop/cart.py").read_text(encoding="utf-8")
    before = ask().design.changes

    made = ask(PretendClaude(answer)).design

    assert made.changes == before
    assert "invented_name" in made.doubts[0]


def test_two_programs_never_share_a_copy(repo, scan, ask):
    def answer(_):
        with pytest.raises(MapError, match="Another program is asking"):
            ask()
        return GOOD

    ask(PretendClaude(answer))
    ask()  # free again


def test_a_deleted_copy_does_not_lose_the_answer(ask):
    def answer(folder):
        shutil.rmtree(folder)
        return GOOD | {"summary": "See invented_name."}

    assert ask(PretendClaude(answer)).design.summary == "See invented_name."


def test_the_copy_is_never_made_inside_the_project(repo, scan, monkeypatch):
    path = scan()
    monkeypatch.setattr(Path, "home", lambda: repo)
    model = PretendClaude()

    with (
        engine.open_map_to_read(repo, path) as code_map,
        pytest.raises(MapError, match="inside the project"),
    ):
        design_feature(model, code_map, repo, "Refunds")

    assert not (repo / ".find-gaps-quickly").exists()


def test_a_copies_folder_that_leads_into_the_project_is_refused(repo, ask, home):
    inside = repo / "inside"
    inside.mkdir()
    (home / ".find-gaps-quickly").mkdir(parents=True)
    link_folder(home / ".find-gaps-quickly" / "copies", inside)

    with pytest.raises(MapError, match="inside the project"):
        ask()

    assert not list(inside.iterdir())


def test_a_folder_that_became_a_link_is_never_followed(repo, scan, tmp_path):
    """The files outside are even the same, but they are not part of the project."""
    path = scan()
    outside = (repo / "shop").rename(tmp_path / "outside")
    link_folder(repo / "shop", outside)
    model = PretendClaude()

    with (
        engine.open_map_to_read(repo, path) as code_map,
        pytest.raises(MapError, match="changed after the last scan"),
    ):
        design_feature(model, code_map, repo, "Refunds")

    assert not hasattr(model, "seen")


@pytest.mark.parametrize("change", ["edited", "deleted", "added"])
def test_an_old_map_is_refused_before_anything_is_sent(repo, scan, write, change):
    """The line numbers would be wrong."""
    path = scan()
    if change == "edited":
        write(repo / "shop/cart.py", "x = 1\n")
    elif change == "deleted":
        (repo / "shop/cart.py").unlink()
    else:
        (repo / "shop/cart.py").rename(repo / "cart.py")
        write(repo / "shop/cart.py", (repo / "cart.py").read_text(encoding="utf-8"))
    model = PretendClaude()

    with (
        engine.open_map_to_read(repo, path) as code_map,
        pytest.raises(MapError, match=r"cart.py (changed|is new) after the last scan"),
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


def test_fields_are_found_in_every_kind_of_class(design, repo, write):
    code = "@frozen\nclass Order(\n    Base,\n):\n\n    paid: bool\n"
    write(repo / "order.py", code)
    change = {"path": "order.py", "names": ["Order.paid"], "what": "x"}

    assert "`Order.paid` at `order.py:6`, found" in design(changes=[change])[1]


def test_a_constant_is_not_mixed_up_with_an_argument(design, repo, write):
    code = "call(\n    LIMIT=5,\n)\nif LIMIT == 2: pass\nLIMIT == 3\nLIMIT: int = 3\n"
    write(repo / "limits.py", code)
    change = {"path": "limits.py", "names": ["LIMIT"], "what": "x"}

    assert "`LIMIT` at `limits.py:6`, found" in design(changes=[change])[1]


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


def test_invented_names_in_sentences_are_pointed_out(design):
    """They look just as sure as real ones, so say which ones we did not find."""
    made, text = design(
        summary="Cart.total works with shop.cart, GitHub and RefundService.",
        questions=["Is pay_later, _hidden or shop.gone_file used by payments?"],
        risks=[{"text": "refund_rows in refunds.py is new.", "path": "", "name": ""}],
    )

    assert made.doubts == (
        "These names are in the text, but nowhere in the code. They can be new names "
        "or mistakes: RefundService, pay_later, _hidden, shop.gone_file, refund_rows.",
    )
    assert "RefundService, pay" in text.partition("Could not be confirmed")[2]


@pytest.mark.parametrize(
    "name",
    [
        "RefundAPI",
        "HTTPRefund",
        "refund()",
        "refundRow",
        "Refund.pay_back",
        "gone_file",
    ],
)
def test_every_kind_of_invented_name_is_noticed(design, name):
    assert name.removesuffix("()") in design(summary=f"See {name}.")[0].doubts[0]


@pytest.mark.parametrize(
    "text",
    [
        "Many StockItems, one StockItemAPI and pay_now().",
        "PyTorch, OAuth and SaaS (PDFs, APIs) for refund(s), e.g. a well-known one.",
        "The page order_detail.html, orderList.tsx, __init__ and __init__.py.",
        "See https://example.com/read_me/HowTo.",
    ],
)
def test_other_words_are_no_false_alarm(design, repo, write, text):
    write(repo / "stock.py", "StockItem = StockItemAPI = 1\ndef pay_now(): pass\n")

    assert design(summary=text)[0].doubts == ()


NEW = {"path": "shop/quick_refund.py", "purpose": "x", "uses": [], "used_by": []}


def test_new_files_are_known_names(design, suggest):
    assert design(summary="See quick_refund.", new_files=[NEW])[0].doubts == ()

    found, _ = suggest(
        IDEA | {"why": "See quick_refund.", "design": GOOD | {"new_files": [NEW]}}
    )
    assert found.ideas[0].design.doubts == ()


@pytest.mark.parametrize(
    "answer",
    [
        {"summary": "odd_name"},
        {"questions": ["odd_name"]},
        {"changes": [{"path": "app.py", "names": [], "what": "odd_name"}]},
        {"new_files": [NEW | {"purpose": "odd_name"}]},
        {"risks": [{"text": "odd_name", "path": "", "name": ""}]},
    ],
)
def test_names_are_checked_in_every_text_of_a_design(design, answer):
    assert "mistakes: odd_name." in design(**answer)[0].doubts[-1]


@pytest.mark.parametrize("field", ["title", "feature", "why", "without_ai", "shows"])
def test_names_are_checked_in_every_text_of_an_idea(suggest, field):
    idea = IDEA | {field: "odd_name"}
    if field == "shows":
        idea = IDEA | {"evidence": [IDEA["evidence"][0] | {"shows": "odd_name"}]}

    assert "mistakes: odd_name." in suggest(idea)[0].ideas[0].design.doubts[-1]


def test_a_quote_cannot_break_out_of_its_code_marks(suggest, repo, write):
    write(repo / "odd.py", "def pay():\n    x = 'a` ![x](http://bad.example) `b'\n")
    quote = "x = 'a` ![x](http://bad.example) `b'"
    proof = {"path": "odd.py", "name": "pay", "quote": quote, "shows": "Yes."}

    _, text = suggest(IDEA | {"evidence": [proof]})

    assert "bad.example" in text
    assert "bad.example" not in re.sub(r"`[^`\n]*`", "", text)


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
    check(SUGGEST_SHAPE)
    json.dumps(SUGGEST_SHAPE)


def test_the_accuracy_test_scores_the_files_to_change(repo, scan):
    with engine.open_map_to_read(repo, scan()) as code_map:
        found = design_tool(PretendClaude())(code_map, repo, "Refunds")

    assert (found.files, found.cost_usd) == (("shop/cart.py",), 0.25)


# Suggestions

IDEA = {
    "title": "Explain a refund",
    "feature": "Writes a friendly message.",
    "why": "Customers ask about payments.",
    "evidence": [
        {
            "path": "shop/payments.py",
            "name": "pay",
            "quote": "today = datetime.date.today()",
            "shows": "A short text.",
        }
    ],
    "without_ai": "A fixed text is enough for most shops.",
    "design": GOOD,
}


@pytest.fixture
def suggest(repo, scan):
    def run_suggest(*ideas, **other):
        data = {"product": "A small shop.", "ideas": list(ideas)} | other
        with engine.open_map_to_read(repo, scan()) as code_map:
            model = PretendClaude(data)
            found, reply = suggest_features(model, code_map, repo)
            assert model.shape == SUGGEST_SHAPE
            return found, suggestions_report(code_map, found, reply)

    return run_suggest


def test_a_suggestion_has_evidence_and_a_way_without_ai(suggest):
    _, text = suggest(IDEA, IDEA | {"title": "Second"})

    assert "as the AI understands it:** A small shop." in text
    assert "## 1. Explain a refund\n\nWrites a friendly message." in text
    assert (
        "- `pay` at `shop/payments.py:8`: A short text.\n"
        "  - Line 9: `today = datetime.date.today()`\n" in text
    )
    assert "**Without AI:** A fixed text is enough for most shops." in text
    assert "### Files to change (1)" in text
    assert "## 2. Second" in text
    assert text.count("```mermaid") == 4
    assert "Nothing that we could confirm" not in text


@pytest.mark.parametrize(
    ("path", "name", "doubt"),
    [
        ("gone.py", "x", "The evidence names gone.py, which is not in the map."),
        ("app.py", "sell", "The name sell is not in app.py."),
        ("app.py", "", "One piece of evidence names no code: Proof."),
        ("", "", "One piece of evidence names no code: Proof."),
    ],
)
def test_evidence_must_be_code_that_exists(suggest, path, name, doubt):
    bad = {"path": path, "name": name, "quote": "def main():", "shows": "Proof."}

    found, text = suggest(IDEA | {"evidence": [bad]}, IDEA)

    assert found.ideas[0].evidence == ()
    assert "Nothing that we could confirm. Be careful" in text
    assert "Proof." not in text.partition("Could not be confirmed")[0]
    assert found.ideas[0].design.doubts == (doubt,)
    assert found.ideas[1].design.doubts == ()  # each idea has its own doubts


@pytest.mark.parametrize(
    ("quote", "line"),
    [
        ("x = 1", None),  # too short to prove anything
        ("total = price * 2", 6),  # the first one is above the name
        ("total  =  price*2", None),
        ("def pay(price):\n\n    total  = price * 2", 5),
        ("    total = price * 2\n    return totals", None),
        ("return total", 7),
        ("if user.is_admin_disabled:", 8),
        ("if user.is_admin", None),  # says the opposite
        ("is_admin_disabled", None),
        ("return total\nrefunds", None),
        ("y = 200", None),  # 7 letters
        ("charge(price)", None),
        ("", None),
    ],
)
def test_a_quote_must_be_in_the_code(suggest, repo, write, quote, line):
    write(
        repo / "bill.py",
        "x = 1\ntotal = price * 2\n\n\ndef pay(price):\n    total = price * 2\n"
        "    return total\n    if user.is_admin_disabled:\n        y = 200\n",
    )
    proof = {"path": "bill.py", "name": "pay", "quote": quote, "shows": "It doubles."}

    found, text = suggest(IDEA | {"evidence": [proof]})

    [idea] = found.ideas
    assert [item.line for item in idea.evidence] == ([line] if line else [])
    if not line:
        assert "It doubles." not in text.partition("Could not be confirmed")[0]
        assert "a line that is not in bill.py" in idea.design.doubts[0]


def test_every_text_of_a_suggestion_stays_plain_text(suggest):
    bad = "![x](http://bad.example/?q=1)"
    evidence = [
        {"path": "app.py", "name": "main", "quote": "def main():", "shows": bad}
    ]
    texts = dict.fromkeys(("title", "feature", "why", "without_ai"), bad)

    _, text = suggest(IDEA | texts | {"evidence": evidence}, product=bad)

    assert text.count("bad.example") == 6
    assert "bad.example" not in re.sub(r"`[^`\n]*`", "", text)
    assert "This is a proposal by an AI." in text


def test_missing_parts_are_pointed_out(suggest):
    """A paid answer is still shown, but it must not look complete."""
    _, text = suggest(IDEA | {"title": " ", "why": ""})

    assert "The AI gave 1 instead of 3 ideas." in text
    assert text.count("(the AI wrote nothing here)") == 2
    assert "instead of" not in suggest(IDEA, IDEA, IDEA)[1]


@pytest.mark.parametrize(
    ("ideas", "message"),
    [
        ([], "no suggestions"),
        ([IDEA | {"design": None}], "a shape we cannot use"),
        ([IDEA | {"evidence": {}}], "a shape we cannot use"),
        ([{}], "a shape we cannot use"),
    ],
)
def test_unusable_suggestions_are_an_error(suggest, ideas, message):
    with pytest.raises(AIError, match=message):
        suggest(*ideas)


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

    def run(*extra, command=("design", repo, "Refunds")):
        arguments = [*command, "--ai", "m", "--map", path, *extra]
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


def test_the_suggest_command(command, repo, tmp_path, monkeypatch):
    data = {"product": "A small shop.", "ideas": [IDEA]}
    monkeypatch.setattr(PretendClaude.__init__, "__defaults__", (data,))
    file = tmp_path / "ideas.md"

    code, text, warning, _ = command("--save", file, command=("suggest", repo))

    assert code == 0
    assert text.startswith("# Where AI could fit\n")
    assert "can now read every Python file" in warning
    assert file.read_text(encoding="utf-8") == text
    assert command("--save", file, command=("suggest", repo))[0] == 1


def test_the_api_is_only_used_when_asked_for(command, monkeypatch):
    """A key on the computer is not a yes to spending money."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    paid = []

    class PretendAPI(PretendClaude):
        provider = "pretend API"

        def __init__(self, name):
            super().__init__()
            self.name = name
            paid.append(name)

    monkeypatch.setattr(cli, "ClaudeAPI", PretendAPI)

    code, _, warning, asked = command()
    assert (code, paid, len(asked)) == (0, [], 1)
    assert "money" not in warning

    code, text, warning, asked = command("--api")
    assert (code, paid, len(asked)) == (0, ["m"], 1)
    assert "pretend API (m) can now read" in warning
    assert "This costs money, which you pay to Anthropic." in warning
    assert text.startswith("# Design of a new feature")


@pytest.mark.parametrize("problem", [AIError("too busy"), KeyboardInterrupt()])
def test_a_problem_with_the_api_says_what_it_cost(command, monkeypatch, problem):
    class PretendAPI:
        provider = "pretend API"

        def __init__(self, name):
            self.name = name

        def ask_about_folder(self, *_):
            raise problem

        def spent(self):
            return "This cost about $3.00."

    monkeypatch.setattr(cli, "ClaudeAPI", PretendAPI)

    code, _, warning, _ = command("--api")

    assert code != 0
    assert "This cost about $3.00." in warning


def test_a_missing_key_is_said_before_anything_is_read(command, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    code, text, warning, asked = command("--api")

    assert (code, text, asked) == (1, "", [])
    assert "There is no API key" in warning
    assert "can now read" not in warning
