"""Checks the agent with a pretend AI that follows a script. Never uses AI."""

import random

import pytest

from find_gaps_quickly.ai import agent
from find_gaps_quickly.ai.agent import MAX_TURNS, find_affected_files
from find_gaps_quickly.ai.base import AIError, Reply, UnfinishedError
from find_gaps_quickly.engine import update_map
from find_gaps_quickly.storage import CodeMap


class PretendAI:
    """Gives the next answer from a list, and remembers what it was asked."""

    name = provider = "pretend"

    def __init__(self, *answers, cost=0.01, seconds=2):
        self.answers = list(answers)
        self.cost = cost
        self.seconds = seconds
        self.questions = []
        self.time_limits = []

    def ask(self, instructions, question, shape, time_limit):
        self.questions.append(question)
        self.time_limits.append(time_limit)
        return Reply(
            data=self.answers.pop(0),
            seconds=self.seconds,
            cost_usd=self.cost,
            input_tokens=100,
            output_tokens=10,
        )


def use(tool, argument, **more):
    request = {"tool": tool, "argument": argument, **more}
    return {"requests": [request], "files": []}


def answer(*paths):
    files = [{"path": path, "reason": "because", "likely": True} for path in paths]
    return {"requests": [], "files": files}


@pytest.fixture
def ask(repo, tmp_path):
    """Let the agent work on the sample repo."""
    with CodeMap(tmp_path / "map.db") as code_map:
        update_map(repo, code_map)
        yield lambda ai: find_affected_files(ai, code_map, repo, "Refund a payment")


def test_looks_around_then_answers(ask):
    ai = PretendAI(use("search", "cart total"), answer("shop/payments.py"))

    findings = ask(ai)

    assert [file.path for file in findings.files] == ["shop/payments.py"]
    assert findings.turns == 2
    assert (findings.seconds, findings.cost_usd) == (4, 0.02)
    assert (findings.input_tokens, findings.output_tokens) == (200, 20)
    first, second = ai.questions
    assert "Refund a payment" in first
    assert "shop/cart.py  (" not in first
    assert "shop/cart.py  (" in second


def test_files_that_are_not_in_the_map_are_removed_and_reported(ask):
    findings = ask(PretendAI(answer("shop/refunds.py", r".\shop\cart.py")))

    assert [file.path for file in findings.files] == ["shop/cart.py"]
    assert findings.not_in_map == ("shop/refunds.py",)


def test_reads_code_from_the_line_it_asked_for(ask):
    ai = PretendAI(use("read", "shop/cart.py", line=11), answer())

    ask(ai)

    assert "11:     def total(self)" in ai.questions[1]
    assert "\n4: class Cart" not in ai.questions[1]


@pytest.mark.parametrize(
    "path", ["../secret.py", "README.md", "/etc/passwd", "C:/secret.py", ""]
)
def test_cannot_read_files_outside_the_map(ask, tmp_path, path):
    (tmp_path / "secret.py").write_text("password = 1")
    ai = PretendAI(use("read", path), answer())

    ask(ai)

    assert "no such file in the map" in ai.questions[1]
    assert "password = 1" not in ai.questions[1]


def test_a_deleted_file_or_wrong_tool_does_not_stop_it(ask, repo):
    (repo / "app.py").unlink()
    ai = PretendAI(use("read", "app.py"), use("delete", "shop/cart.py"), answer())

    assert ask(ai).turns == 3
    assert "cannot be opened" in ai.questions[1]
    assert "no such tool" in ai.questions[2]
    assert (repo / "shop/cart.py").exists()


def test_no_answer_after_the_last_turn_is_not_an_empty_answer(ask):
    """ "I am not done" must never look like "no files are affected"."""
    ai = PretendAI(*[use("search", "cart")] * (MAX_TURNS + 3))

    with pytest.raises(UnfinishedError, match=f"after {MAX_TURNS} turns"):
        ask(ai)

    assert len(ai.questions) == MAX_TURNS
    assert "give your answer now" in ai.questions[-1]


def test_files_named_on_the_last_turn_still_count(ask):
    last = use("search", "one more") | {"files": answer("app.py")["files"]}
    ai = PretendAI(*[use("search", "cart")] * (MAX_TURNS - 1), last)

    assert [file.path for file in ask(ai).files] == ["app.py"]


def test_all_turns_together_have_one_time_limit(ask, monkeypatch):
    monkeypatch.setattr(agent, "TIME_LIMIT_SECONDS", 100)
    ai = PretendAI(use("search", "cart"), use("search", "pay"), answer(), seconds=40)

    ask(ai)

    assert ai.time_limits == [100, 60, 20]


def test_no_time_left_is_not_an_empty_answer(ask, monkeypatch):
    monkeypatch.setattr(agent, "TIME_LIMIT_SECONDS", 100)
    ai = PretendAI(*[use("search", "cart")] * 5, seconds=50)

    with pytest.raises(UnfinishedError, match="100 seconds"):
        ask(ai)

    assert len(ai.questions) == 2


def test_says_when_some_requests_were_not_done(ask):
    many = {"requests": use("search", "cart")["requests"] * 9, "files": []}
    ai = PretendAI(many, answer())

    ask(ai)

    assert ai.questions[1].count("You asked") == 6
    assert "3 of your requests were not done" in ai.questions[1]


@pytest.mark.parametrize("line_end", ["\n", "\r\n", "\r"])
def test_line_numbers_are_the_same_as_in_the_outline(ask, repo, line_end):
    """A form feed is allowed in Python code, and does not start a new line."""
    code = line_end.join(["one = 1", "\x0c", "def moved(): ...", ""])
    (repo / "app.py").write_bytes(code.encode())
    ai = PretendAI(use("read", "app.py"), answer())

    ask(ai)

    assert "3: def moved()" in ai.questions[1]


def test_reading_after_the_end_says_how_long_the_file_is(ask):
    ai = PretendAI(use("read", "app.py", line=9999), answer())

    ask(ai)

    assert "The file has 14 lines." in ai.questions[1]


def test_long_results_are_cut(ask, monkeypatch):
    monkeypatch.setattr(agent, "TOOL_LETTERS", 60)
    ai = PretendAI(use("read", "shop/cart.py"), answer())

    ask(ai)

    assert "cut here" in ai.questions[1]


def test_unknown_cost_stays_unknown(ask):
    assert ask(PretendAI(answer(), cost=None)).cost_usd is None


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"requests": [], "files": ["shop/cart.py"]},
        {"requests": [{"tool": "read"}], "files": []},
        {"requests": "none", "files": []},
    ],
)
def test_an_answer_in_the_wrong_shape_is_an_error(ask, data):
    with pytest.raises(AIError, match="shape"):
        ask(PretendAI(data))


def test_random_and_hostile_requests_are_harmless(repo, tmp_path):
    """A fixed seed, so the same requests are tried every time."""
    choose = random.Random(3)
    (tmp_path / "secret.py").write_text("password = 1")
    (repo / ".env").write_text("password = 2")
    before = {path: path.read_bytes() for path in repo.rglob("*") if path.is_file()}
    arguments = [
        "../secret.py", r"..\secret.py", ".env", "shop/../.env", "", "\0", "CON", "*",
        "shop/cart.py\0", "a" * 5000, '" OR 1=1 --', "NEAR(", "//server/x", "\ud83d",
        "app.py", "shop/cart.py", "shop",
    ]  # fmt: skip
    questions = []

    class CrazyAI:
        name = provider = "crazy"

        def ask(self, instructions, question, shape, time_limit):
            questions.append(question)
            requests = [
                {
                    "tool": choose.choice(["search", "outline", "read", "write", ""]),
                    "argument": choose.choice(arguments),
                    "line": choose.choice([-5, 0, 1, 10**9]),
                }
                for _ in range(choose.randrange(9))
            ]
            files = [
                {"path": choose.choice(arguments), "reason": "x", "likely": True}
                for _ in range(choose.randrange(4))
            ]
            return Reply(
                data={"requests": requests, "files": files},
                seconds=1,
                cost_usd=None,
                input_tokens=None,
                output_tokens=None,
            )

    with CodeMap(tmp_path / "map.db") as code_map:
        update_map(repo, code_map)
        real = {file.path for file in code_map.files()}
        for _ in range(40):
            try:
                findings = find_affected_files(CrazyAI(), code_map, repo, "cart")
            except UnfinishedError:
                continue
            assert {file.path for file in findings.files} <= real

    assert not any("password" in question for question in questions)
    after = {path: path.read_bytes() for path in repo.rglob("*") if path.is_file()}
    assert after == before
