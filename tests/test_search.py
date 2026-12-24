"""Checks the word search and link following."""

import pytest

from find_gaps_quickly.engine import update_map
from find_gaps_quickly.paths import is_migration
from find_gaps_quickly.search.keywords import Match, rank_files
from find_gaps_quickly.search.links import follow_links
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


def match(path, score):
    return Match(path=path, score=score, words=())


def test_a_connected_file_moves_up(project):
    code_map = project({"a.py": "import b", "b.py": "", "c.py": ""})

    # b gets half of 10, because a is its only neighbour.
    ranked = follow_links(code_map, [match("a.py", 10), match("c.py", 4)], share=0.5)

    assert [(item.path, item.score) for item in ranked] == [
        ("a.py", 10),
        ("b.py", 5),
        ("c.py", 4),
    ]


def test_a_file_that_everything_uses_gets_little(project):
    users = {f"user_{n}.py": "import common" for n in range(10)}
    code_map = project(users | {"common.py": ""})

    ranked = follow_links(code_map, [match("user_0.py", 10)], share=0.5)

    assert ranked[-1] == match("common.py", 0.5)


def test_links_from_tests_do_not_count(project):
    code_map = project({"a.py": "", "test_a.py": "import a\nimport b", "b.py": ""})

    assert paths(follow_links(code_map, [match("a.py", 1)], share=0.5)) == ["a.py"]
