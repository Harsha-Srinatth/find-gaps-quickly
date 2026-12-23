"""Checks which file each import is connected to, and how sure we are."""

import pytest

from find_gaps_quickly.languages.python import PythonReader


def link(files):
    """Connect a made-up repository, written as {path: code}."""
    reader = PythonReader()
    facts = [reader.read(path, code.encode()) for path, code in files.items()]
    return reader.link(
        list(files),
        [symbol for fact in facts for symbol in fact.symbols],
        [item for fact in facts for item in fact.imports],
    )


def links_from(path, files):
    return {
        item.target: str(item.certainty)
        for item in link(files).links
        if item.location.path == path
    }


SHOP = {"shop/__init__.py": "", "shop/cart.py": "", "shop/tax.py": ""}


@pytest.mark.parametrize(
    ("code", "target"),
    [
        ("from shop.cart import Cart", "shop/cart.py"),
        ("import shop.cart", "shop/cart.py"),
        ("import shop.cart as c", "shop/cart.py"),
        ("from shop import cart", "shop/cart.py"),
        ("from shop import VERSION", "shop/__init__.py"),
        ("from shop import *", "shop/__init__.py"),
        ("import shop", "shop/__init__.py"),
    ],
)
def test_imports_from_the_main_folder(code, target):
    assert links_from("app.py", {**SHOP, "app.py": code}) == {target: "certain"}


@pytest.mark.parametrize(
    ("code", "target"),
    [
        ("from .cart import Cart", "shop/cart.py"),
        ("from . import cart", "shop/cart.py"),
        ("from . import VERSION", "shop/__init__.py"),
        ("from .web.page import x", "shop/web/page.py"),
    ],
)
def test_relative_imports(code, target):
    files = {**SHOP, "shop/web/page.py": "", "shop/pay.py": code}

    assert links_from("shop/pay.py", files) == {target: "certain"}


def test_relative_import_from_a_folder_above():
    files = {**SHOP, "shop/web/page.py": "from ..cart import Cart\nfrom .. import tax"}

    assert links_from("shop/web/page.py", files) == {
        "shop/cart.py": "certain",
        "shop/tax.py": "certain",
    }


def test_one_import_can_need_several_files():
    files = {**SHOP, "app.py": "from shop import cart, tax, VERSION"}

    assert links_from("app.py", files) == {
        "shop/__init__.py": "certain",
        "shop/cart.py": "certain",
        "shop/tax.py": "certain",
    }


def test_a_link_keeps_the_line_of_the_import():
    [found] = link({**SHOP, "app.py": "import os\n\nimport shop.cart"}).links

    assert str(found.location) == "app.py:3"


def test_code_inside_a_src_folder():
    files = {
        "src/shop/__init__.py": "",
        "src/shop/cart.py": "from shop.tax import rate",
        "src/shop/tax.py": "",
        "tests/test_cart.py": "from shop.cart import Cart",
    }

    assert links_from("tests/test_cart.py", files) == {"src/shop/cart.py": "certain"}
    assert links_from("src/shop/cart.py", files) == {"src/shop/tax.py": "certain"}


def test_folders_without_init_files():
    files = {"routers/users.py": "", "main.py": "from routers import users"}

    assert links_from("main.py", files) == {"routers/users.py": "certain"}


def test_a_package_knows_its_own_start_folder():
    files = {
        "backend/shop/__init__.py": "",
        "backend/shop/cart.py": "from shop.tax import rate",
        "backend/shop/tax.py": "",
        "tools/check.py": "from shop.tax import rate",
    }

    assert links_from("backend/shop/cart.py", files) == {
        "backend/shop/tax.py": "certain"
    }
    # For any other file it depends on how the program is started.
    assert links_from("tools/check.py", files) == {"backend/shop/tax.py": "unsure"}


def test_a_neighbour_may_be_an_installed_package_instead():
    files = {"services/redis.py": "", "services/cache.py": "import redis"}

    assert links_from("services/cache.py", files) == {"services/redis.py": "unsure"}


def test_two_possible_files_are_both_unsure():
    files = {"utils.py": "", "scripts/utils.py": "", "scripts/run.py": "import utils"}

    assert links_from("scripts/run.py", files) == {
        "scripts/utils.py": "unsure",
        "utils.py": "unsure",
    }


def test_a_helper_in_a_folder_above_is_unsure():
    files = {"tests/helpers.py": "", "tests/unit/test_a.py": "import helpers"}

    assert links_from("tests/unit/test_a.py", files) == {"tests/helpers.py": "unsure"}


def test_an_unrelated_file_with_the_same_name_is_not_linked():
    files = {"examples/click.py": "", "app/cli.py": "import click"}

    assert links_from("app/cli.py", files) == {}


def test_files_in_a_package_need_the_package_name():
    files = {**SHOP, "shop/pay.py": "import cart"}

    assert links_from("shop/pay.py", files) == {}


def test_a_far_away_file_does_not_replace_a_python_module():
    files = {"tests/random.py": "", "tests/unit/test_a.py": "import random"}

    assert links_from("tests/unit/test_a.py", files) == {}


def test_a_name_that_python_also_has_is_unsure():
    files = {"json.py": "", "tools/random.py": "", "app.py": "import json, random"}

    assert links_from("app.py", files) == {"json.py": "unsure"}


def test_a_package_wins_over_a_file_with_the_same_name():
    files = {**SHOP, "shop.py": "", "app.py": "import shop"}

    assert links_from("app.py", files) == {"shop/__init__.py": "certain"}


def test_a_file_wins_over_a_plain_folder_with_the_same_name():
    files = {"shop.py": "", "shop/cart.py": "", "app.py": "from shop import cart"}

    assert links_from("app.py", files) == {"shop.py": "certain"}


@pytest.mark.parametrize("init", ["def cart(): ...", "from .cart import cart"])
def test_a_name_that_is_both_a_file_and_something_else_is_unsure(init):
    files = {**SHOP, "shop/__init__.py": init, "app.py": "from shop import cart"}

    assert links_from("app.py", files) == {
        "shop/__init__.py": "unsure",
        "shop/cart.py": "unsure",
    }


def test_a_package_that_imports_its_own_file_leaves_no_doubt():
    init = "from . import cart"
    files = {**SHOP, "shop/__init__.py": init, "app.py": "from shop import cart"}

    assert links_from("app.py", files) == {"shop/cart.py": "certain"}


def test_a_stray_init_file_in_the_main_folder_changes_nothing():
    files = {**SHOP, "__init__.py": "", "app.py": "from shop.cart import Cart"}

    assert links_from("app.py", files) == {"shop/cart.py": "certain"}


def test_a_stray_init_file_in_src_makes_links_unsure():
    files = {"src/__init__.py": "", "src/cart.py": "", "src/app.py": "import cart"}

    assert links_from("src/app.py", files) == {"src/cart.py": "unsure"}


@pytest.mark.parametrize(
    "code",
    [
        "import_module('shop.cart')",
        "import shop.cart\ndef broken(:",
        "from shop import cart\ndef broken(:",
    ],
)
def test_an_unsure_import_gives_an_unsure_link(code):
    assert links_from("app.py", {**SHOP, "app.py": code}) == {"shop/cart.py": "unsure"}


def test_a_file_is_not_linked_to_itself():
    files = {"shop/__init__.py": "from . import VERSION\nimport shop"}

    assert link(files).links == ()


@pytest.mark.parametrize(
    "code", ["import os", "import requests", "from numpy.random import rand"]
)
def test_outside_packages_are_not_links_and_not_missing(code):
    result = link({**SHOP, "app.py": code})

    assert (result.links, result.missing) == ((), ())


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        ("from shop.gone import x", "no matching file in the repository"),
        ("from .gone import x", "no matching file in the repository"),
        ("from .. import x", "goes above the repository folder"),
    ],
)
def test_missing_files_are_reported(code, reason):
    result = link({**SHOP, "app.py": code})

    assert result.links == ()
    [missing] = result.missing
    assert missing.reason == reason
    assert str(missing.location) == "app.py:1"
