"""Checks the facts we read from Python code."""

from pathlib import Path

import pytest

from find_gaps_quickly.languages.base import UnreadableCodeError
from find_gaps_quickly.languages.python import PythonReader

SAMPLE_REPO = Path(__file__).parent / "sample_repo"


def read(code):
    if isinstance(code, str):
        code = code.encode()
    return PythonReader().read("shop/file.py", code)


def symbols(facts):
    return [(item.name, str(item.kind), item.location.line) for item in facts.symbols]


def imports(facts):
    return [(item.module, item.names, item.location.line) for item in facts.imports]


def certainties(facts):
    return {str(item.certainty) for item in (*facts.symbols, *facts.imports)}


def test_reads_the_sample_repo():
    path = "shop/payments.py"

    facts = PythonReader().read(path, (SAMPLE_REPO / path).read_bytes())

    assert symbols(facts) == [("pay", "function", 8)]
    assert imports(facts) == [("datetime", (), 3), (".cart", ("Cart",), 5)]
    assert str(facts.symbols[0].location) == "shop/payments.py:8"
    assert certainties(facts) == {"certain"}
    assert not facts.has_syntax_error


def test_names_show_where_a_definition_lives():
    facts = read(
        "class Cart:\n"
        "    @property\n"
        "    def total(self):\n"
        "        def add(): ...\n"
        "        class Tax: ...\n"
        "    class Item:\n"
        "        async def price(self): ...\n"
        "def pay(): ...\n"
        "if True:\n"
        "    def refund(): ...\n"
    )

    assert symbols(facts) == [
        ("Cart", "class", 1),
        ("Cart.total", "method", 3),  # the line of "def", not of the decorator
        ("Cart.total.add", "function", 4),
        ("Cart.total.Tax", "class", 5),
        ("Cart.Item", "class", 6),
        ("Cart.Item.price", "method", 7),
        ("pay", "function", 8),
        ("refund", "function", 10),
    ]


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("import os", [("os", (), 1)]),
        ("import a.b, c as d", [("a.b", (), 1), ("c", (), 1)]),
        ("from shop.cart import total as t", [("shop.cart", ("total",), 1)]),
        ("from . import cart", [(".", ("cart",), 1)]),
        ("from ..shop.cart import a, b", [("..shop.cart", ("a", "b"), 1)]),
        ("from .... import x", [("....", ("x",), 1)]),
        ("from shop import *", [("shop", ("*",), 1)]),
        ("from shop import (\n  a,  # note\n  b,\n)", [("shop", ("a", "b"), 1)]),
        ("from __future__ import annotations", [("__future__", ("annotations",), 1)]),
        ("def f():\n    import late", [("late", (), 2)]),
        ("try:\n    import fast\nexcept ImportError:\n    pass", [("fast", (), 2)]),
        ("text = 'import os'  # import sys", []),
    ],
)
def test_reads_every_form_of_import(code, expected):
    facts = read(code)

    assert imports(facts) == expected
    assert not facts.has_syntax_error
    assert certainties(facts) <= {"certain"}


@pytest.mark.parametrize(
    "code",
    [
        "importlib.import_module('shop.cart')",
        "import_module('shop.cart')",
        "__import__('shop.cart')",
    ],
)
def test_imports_made_by_a_call_are_unsure(code):
    facts = read(code)

    assert imports(facts) == [("shop.cart", (), 1)]
    assert certainties(facts) == {"unsure"}


@pytest.mark.parametrize(
    "code",
    [
        "import_module(name)",
        "import_module(f'shop.{name}')",
        "import_module(b'shop')",
        "import_module('not a module')",
        "import_module('')",
        "import_module()",
        "import_module({[]: 1})",
        "plugins.import_module('shop.cart')",
    ],
)
def test_does_not_invent_a_module_name(code):
    assert imports(read(code)) == []


def test_a_syntax_error_makes_every_fact_unsure():
    facts = read("import os\ndef good(): ...\ndef broken(:\n")

    assert facts.has_syntax_error
    assert ("good", "function", 2) in symbols(facts)
    assert certainties(facts) == {"unsure"}


@pytest.mark.parametrize(
    "code", ["def ():\n  pass", "class :", "from import x", "import"]
)
def test_broken_code_does_not_crash(code):
    assert read(code).has_syntax_error


@pytest.mark.parametrize("code", ["from shop import", "from shop import ()"])
def test_an_unfinished_import_is_not_recorded(code):
    # Without this, it would look the same as "import shop".
    assert imports(read(code)) == []


@pytest.mark.parametrize("line_ending", ["\n", "\r\n", "\r"])
def test_line_numbers_are_right_for_every_line_ending(line_ending):
    code = line_ending.join(["import os", "", "def pay(): ..."])

    assert symbols(read(code)) == [("pay", "function", 3)]


def test_reads_other_text_encodings():
    old = "# coding: latin-1\ndef caf\xe9(): ...\n".encode("latin-1")
    marked = b"\xef\xbb\xbfdef pay(): ...\n"  # some Windows editors add these bytes

    assert symbols(read(old)) == [("caf\xe9", "function", 2)]
    assert symbols(read(marked)) == [("pay", "function", 1)]


@pytest.mark.parametrize("code", [b"\xff\xfe\x00bad", b"# coding: no-such-encoding\n"])
def test_says_when_a_file_is_not_text(code):
    with pytest.raises(UnreadableCodeError, match="not readable as text"):
        read(code)


def test_empty_file_has_no_facts():
    facts = read("")

    assert (facts.symbols, facts.imports, facts.has_syntax_error) == ((), (), False)
