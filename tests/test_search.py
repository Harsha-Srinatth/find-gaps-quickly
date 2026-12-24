"""Checks the word search and outlines."""

import pytest

from find_gaps_quickly.engine import update_map
from find_gaps_quickly.paths import is_migration
from find_gaps_quickly.search.keywords import rank_files
from find_gaps_quickly.search.outline import NAMES_PER_FILE, outline, pack
from find_gaps_quickly.search.words import question_words, split_words
from find_gaps_quickly.storage import CodeMap


@pytest.fixture
def code_map(tmp_path):
    with CodeMap(tmp_path / "map.db") as opened:
        yield opened


@pytest.fixture
def project(tmp_path, write, code_map):
    """Write files, scan them, and return the map."""

    def make(files):
        for path, text in files.items():
            write(tmp_path / "project" / path, text)
        update_map(tmp_path / "project", code_map)
        return code_map

    return make


def paths(matches):
    return [match.path for match in matches]


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("StockItem", "stock item"),
        ("stock_item.py", "stock item py"),
        ("HTTPServer", "http server"),
        ("getURL2", "get url2"),
        ("IDs", "ids"),
        ("userIDs and URLs", "user ids and urls"),
        ("APIStatus", "api status"),
        ("caf\u00e9-Men\u00fc", "caf\u00e9 men\u00fc"),
        ("***", ""),
    ],
)
def test_names_are_split_into_words(text, words):
    assert split_words(text) == words


def test_question_keeps_only_useful_words_once():
    question = "Allow the user to add a Stock item, and 2 more stock items"

    assert question_words(question) == ("allow", "add", "stock", "item", "items")


def test_people_words_find_code_words(project):
    code_map = project(
        {
            "a.py": "class StockItem: ...",
            "b.py": "stock_items = 1",
            "c.py": "price = 1",
        }
    )

    assert set(paths(rank_files(code_map, "stock item"))) == {"a.py", "b.py"}


def test_plural_short_names_find_the_single_form(project):
    code_map = project({"a.py": "url = 1", "b.py": "price = 1"})

    assert paths(rank_files(code_map, "check the URLs")) == ["a.py"]


def test_a_rare_word_counts_more_than_a_common_one(project):
    files = {f"file_{n}.py": "order = 1" for n in range(8)}
    code_map = project(files | {"rare.py": "refund = 1"})

    [best, *_] = rank_files(code_map, "order refund")

    assert best.path == "rare.py"


def test_a_word_in_the_path_counts_extra(project):
    # Without the extra points, the file that repeats the word would win.
    long_text = "price = 1\n" * 50
    code_map = project(
        {
            "meter/service.py": long_text + "meter = 1",
            "billing.py": "meter = meter + meter",
        }
        | {f"file_{n}.py": "price = 1" for n in range(8)}
    )

    assert paths(rank_files(code_map, "meter")) == ["meter/service.py", "billing.py"]


def test_a_file_gains_from_good_files_in_its_folder(project):
    strong = {f"shop/good_{n}.py": "refund = refund" for n in range(3)}
    weak = "refund = 1\n" + "price = 1\n" * 20
    code_map = project(strong | {"cart/weak.py": weak, "shop/weak.py": weak})

    ranked = paths(rank_files(code_map, "refund"))

    assert ranked[-2:] == ["shop/weak.py", "cart/weak.py"]


def test_a_file_does_not_gain_from_itself_or_from_tests(project):
    code_map = project(
        {
            "a/shop.py": "refund = 1",
            "b/shop.py": "refund = 1",
            "b/test_shop.py": "refund = refund",
        }
    )

    first, second = rank_files(code_map, "refund")

    [(_, words_only), *_] = [
        row for row in code_map.search(["refund"]) if row[0] == "a/shop.py"
    ]
    assert first.score == second.score == words_only


def test_one_good_neighbour_gives_a_third_of_the_full_gain(project):
    code_map = project({"shop/good.py": "refund = refund", "shop/weak.py": "refund"})
    words_only = dict(code_map.search(["refund"]))

    scores = {match.path: match.score for match in rank_files(code_map, "refund")}

    gain = scores["shop/weak.py"] - words_only["shop/weak.py"]
    assert gain == pytest.approx(0.5 * words_only["shop/good.py"] / 3)


def test_a_match_says_which_words_were_found_rarest_first(project):
    code_map = project({"a.py": "order = refund = 1", "b.py": "order = 1"})

    assert rank_files(code_map, "order refund parcel")[0].words == ("refund", "order")


def test_tests_and_old_migrations_are_left_out(project):
    code_map = project(
        {
            "shop/models.py": "refund = 1",
            "tests/test_models.py": "refund = 1",
            "shop/migrations/0001_refund.py": "refund = 1",
        }
    )

    assert paths(rank_files(code_map, "refund")) == ["shop/models.py"]
    assert not is_migration("shop/migrations/helpers.py")


@pytest.mark.parametrize("question", ["", "the of and", '" OR *', "NEAR(x) AND NOT -"])
def test_strange_questions_do_not_break_the_search(project, question):
    code_map = project({"a.py": "price = 1"})

    assert rank_files(code_map, question) == []


def test_the_search_follows_changes(project, tmp_path):
    code_map = project({"a.py": "refund = 1", "b.py": "refund = 1"})
    (tmp_path / "project/a.py").unlink()

    project({"b.py": "price = 1"})

    assert rank_files(code_map, "refund") == []
    assert paths(rank_files(code_map, "price")) == ["b.py"]


def test_outline_shows_names_and_connections(repo, code_map):
    update_map(repo, code_map)

    assert outline(code_map, "shop/cart.py", ("total",)) == "\n".join(
        [
            "shop/cart.py",
            "  matching words: total",
            "  line 4: class Cart",
            "  line 5: method Cart.__init__",
            "  line 8: method Cart.add",
            "  line 11: method Cart.total",
            "  used by: app.py, shop/payments.py",
        ]
    )


def test_a_long_outline_keeps_the_names_that_match(project):
    names = "\n".join(f"def step_{n}(): ..." for n in range(30))
    code_map = project({"a.py": f"{names}\ndef send_refund(): ..."})

    text = outline(code_map, "a.py", ("refund",))

    assert "send_refund" in text
    assert f"... and {31 - NAMES_PER_FILE} more names" in text


@pytest.mark.parametrize(
    ("word", "name"),
    [("refunds", "send_refund"), ("allocation", "allocate"), ("ids", "find_id")],
)
def test_another_form_of_the_word_also_keeps_a_name(project, word, name):
    names = "\n".join(f"def step_{n}(): ..." for n in range(30))
    code_map = project({"a.py": f"{names}\ndef {name}(): ..."})

    assert name in outline(code_map, "a.py", (word,))


def test_an_exact_word_comes_before_a_similar_one(project):
    names = "\n".join(f"def address_{n}(): ..." for n in range(30))
    code_map = project({"a.py": f"{names}\ndef add(): ..."})

    assert "function add\n" in outline(code_map, "a.py", ("add",))


def test_one_clear_import_is_enough_to_be_certain(project):
    code_map = project({"a.py": "import b\nimport_module('b')", "b.py": ""})

    assert outline(code_map, "a.py") == "a.py\n  uses: b.py"
    assert outline(code_map, "b.py") == "b.py\n  used by: a.py"


def test_a_full_outline_leaves_nothing_out(project):
    users = {f"user_{n}.py": "import common" for n in range(20)}
    names = "\n".join(f"def step_{n}(): ..." for n in range(30))
    code_map = project(users | {"common.py": names})

    assert "and 14 more" in outline(code_map, "common.py")
    assert "more" not in outline(code_map, "common.py", full=True)


@pytest.mark.parametrize("limit", [0, 10, 30, 60, 90, 100_000])
def test_a_pack_never_goes_over_its_limit(project, limit):
    code_map = project({f"{name}.py": f"def refund_{name}(): ..." for name in "abcd"})
    matches = rank_files(code_map, "refund")

    result = pack(code_map, matches, limit)

    assert len(result.text) <= limit
    assert [*result.included, *result.left_out] == paths(matches)
    assert all(path in result.text for path in result.included)
