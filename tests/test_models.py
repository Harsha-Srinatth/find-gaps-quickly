"""Checks that facts keep their place in the code and reject bad data."""

from dataclasses import FrozenInstanceError

import pytest

from find_gaps_quickly.models import (
    Certainty,
    Import,
    Location,
    SourceFile,
    Symbol,
    SymbolKind,
)

PLACE = Location(path="shop/cart.py", line=3)


def test_location_reads_like_an_editor_link():
    assert str(PLACE) == "shop/cart.py:3"


def test_symbol_keeps_its_place_and_certainty():
    symbol = Symbol(
        name="Cart.total",
        kind=SymbolKind.METHOD,
        location=PLACE,
        certainty=Certainty.CERTAIN,
    )

    assert symbol.location.line == 3
    assert symbol.certainty == "certain"


@pytest.mark.parametrize(
    "create_without_certainty",
    [
        lambda: Symbol(name="total", kind=SymbolKind.FUNCTION, location=PLACE),
        lambda: Import(module="shop.cart", names=("total",), location=PLACE),
    ],
)
def test_every_fact_must_say_if_it_is_certain(create_without_certainty):
    with pytest.raises(TypeError, match="certainty"):
        create_without_certainty()


def test_facts_cannot_be_changed_later():
    with pytest.raises(FrozenInstanceError):
        PLACE.line = 10


def test_equal_facts_count_once():
    same = Location(path="shop/cart.py", line=3)

    assert len({PLACE, same}) == 1


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        ".",
        "./cart.py",
        "shop//cart.py",
        "shop\\cart.py",
        "../secret.py",
        "shop/../../secret.py",
        "/home/me/cart.py",
        "C:/code/cart.py",
        "not-text-\udcff.py",
    ],
)
def test_paths_must_be_inside_the_repository(bad_path):
    with pytest.raises(ValueError, match="inside the repository"):
        SourceFile(path=bad_path, language="python")
    with pytest.raises(ValueError, match="inside the repository"):
        Location(path=bad_path, line=1)


@pytest.mark.parametrize("bad_line", [0, -1])
def test_line_numbers_start_at_one(bad_line):
    with pytest.raises(ValueError, match="start at 1"):
        Location(path="shop/cart.py", line=bad_line)
