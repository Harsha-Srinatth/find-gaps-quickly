"""Checks how tools answer the questions."""

import json
import shutil
from pathlib import Path

import pytest

from find_gaps_quickly.ai import agent
from find_gaps_quickly.ai.base import AIError, Reply, UnfinishedError
from find_gaps_quickly.evaluation import __main__ as commands
from find_gaps_quickly.evaluation.__main__ import main
from find_gaps_quickly.evaluation.features import Group
from find_gaps_quickly.evaluation.predict import (
    Found,
    claude_code_tool,
    keyword_tool,
    predict,
)
from find_gaps_quickly.evaluation.scoring import load_predictions


@pytest.fixture
def questions(tmp_path, repo):
    """Two practice questions and one final one, each with its own old code."""
    items = [(1, "practice", "Refund"), (2, "practice", "Cart"), (3, "final", "Secret")]
    data = {
        "repository": "someone/shop",
        "questions": [
            {"pull_request": n, "group": g, "title": t, "description": "pay total"}
            for n, g, t in items
        ],
    }
    for number, _, _ in items:
        shutil.copytree(repo, tmp_path / f"old/someone-shop/before/{number}")
    path = tmp_path / "shop.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.fixture
def run(questions, tmp_path, capsys):
    def run_command(command, *arguments):
        code = main([command, str(questions), *map(str, arguments)])
        output = capsys.readouterr()
        return code, output.out + output.err

    return run_command


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("tool", ["keywords", "links"])
def test_answers_only_practice_questions(run, tmp_path, tool):
    output = tmp_path / "out" / "predictions.json"

    code, _ = run(
        "predict", output, "--folder", tmp_path / "old", "--tool", tool, "--limit", 2
    )

    assert code == 0
    predictions = read(output)["predictions"]
    assert [item["pull_request"] for item in predictions] == [1, 2]
    assert "shop/payments.py" in predictions[0]["files"]
    assert len(predictions[0]["files"]) == 2
    assert predictions[0]["seconds"] > 0
    assert predictions[0]["cost_usd"] == 0


def test_predicting_works_without_an_answers_file(run, tmp_path):
    """The tools can never see the answers, because this step does not open them."""
    assert not (tmp_path / "shop-answers.json").exists()
    assert run("predict", tmp_path / "p.json", "--folder", tmp_path / "old")[0] == 0


def test_a_stopped_test_can_continue(questions, tmp_path):
    output = tmp_path / "p.json"
    asked = []

    def stops_after_one(_, __, feature):
        asked.append(feature)
        if len(asked) == 2:
            raise AIError("You've hit your limit")
        return Found(files=("app.py",), cost_usd=0.1)

    def go(resume):
        predict(
            questions,
            tmp_path / "old",
            Group.PRACTICE,
            "ai",
            stops_after_one,
            output,
            resume,
        )

    with pytest.raises(AIError):
        go(resume=False)
    assert len(read(output)["predictions"]) == 1

    go(resume=True)

    assert asked == ["Refund\npay total", "Cart\npay total", "Cart\npay total"]
    assert len(read(output)["predictions"]) == 2


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--tool", "agent"], "needs --model"),
        (["--limit", "0"], "must be 1 or more"),
        (["--tool", "links", "--share", "-1"], "must be from 0 to 1"),
        (["--tool", "links", "--share", "nan"], "must be from 0 to 1"),
        (["--folder", "nowhere"], "Run prepare first"),
        (["--resume"], "another tool: something else"),
    ],
)
def test_mistakes_are_explained(run, tmp_path, arguments, message):
    output = tmp_path / "p.json"
    output.write_text('{"tool": "something else", "predictions": []}')

    code, text = run("predict", output, *arguments)

    assert code == 1
    assert message in text


def test_the_baseline_gets_the_folder_and_the_same_question(tmp_path):
    class PretendClaude:
        def ask_about_folder(self, instructions, question, shape, time_limit, folder):
            self.got = (question, time_limit, folder)
            return Reply(
                data={"files": ["app.py"]},
                seconds=1,
                cost_usd=0.2,
                input_tokens=1,
                output_tokens=1,
            )

    claude = PretendClaude()

    found = claude_code_tool(claude)(None, tmp_path, "Refund\npay total")

    assert found == Found(files=("app.py",), cost_usd=0.2)
    # Our agent has the same time for all of its turns together.
    assert claude.got == (
        "Feature:\nRefund\npay total",
        agent.TIME_LIMIT_SECONDS,
        tmp_path,
    )


def test_full_paths_from_the_baseline_are_not_counted_as_wrong(tmp_path):
    """How a path is written must not decide which tool wins."""
    outside = str(tmp_path.parent / "other.py")

    class PretendClaude:
        def ask_about_folder(self, *_):
            files = [str(tmp_path / "shop" / "cart.py"), "./app.py", outside]
            return Reply(
                data={"files": files},
                seconds=1,
                cost_usd=None,
                input_tokens=1,
                output_tokens=1,
            )

    found = claude_code_tool(PretendClaude())(None, tmp_path, "Refund")

    assert found.files == ("shop/cart.py", "./app.py", outside)


def test_running_out_of_time_counts_as_no_files_and_is_reported(questions, tmp_path):
    output = tmp_path / "p.json"

    def slow_on_refunds(_, __, feature):
        if feature.startswith("Refund"):
            raise UnfinishedError("no time left")
        return Found(files=("app.py",), cost_usd=0.1)

    text = predict(
        questions, tmp_path / "old", Group.PRACTICE, "ai", slow_on_refunds, output
    )

    assert "Did not finish #1. This counts as finding no files." in text
    first, second = read(output)["predictions"]
    assert (first["files"], first["finished"], first["cost_usd"]) == ([], False, None)
    assert (second["files"], second["finished"]) == (["app.py"], True)
    _, saved = load_predictions(output)
    assert (saved[1].finished, saved[2].finished) == (False, True)


def test_paid_answers_are_not_overwritten(run, tmp_path):
    output = tmp_path / "p.json"
    output.write_text('{"tool": "our agent, m", "predictions": []}')
    before = output.read_bytes()

    code, text = run("predict", output, "--tool", "agent", "--model", "m")

    assert code == 1
    assert "--resume" in text
    assert output.read_bytes() == before


def test_resume_does_not_mix_practice_and_final(run, tmp_path):
    output = tmp_path / "p.json"
    run("predict", output, "--folder", tmp_path / "old")
    before = output.read_bytes()

    code, text = run("predict", output, "--resume", "--final")

    assert code == 1
    assert "other questions" in text
    assert output.read_bytes() == before


def test_a_failed_save_keeps_the_earlier_answers(questions, tmp_path, monkeypatch):
    output = tmp_path / "p.json"
    output.write_text("earlier answers")
    monkeypatch.setattr(Path, "write_text", _half_written)

    with pytest.raises(OSError, match="disk is full"):
        predict(
            questions,
            tmp_path / "old",
            Group.PRACTICE,
            "words",
            keyword_tool(1),
            output,
        )

    assert output.read_bytes() == b"earlier answers"


def _half_written(path, *_, **__):
    path.write_bytes(b"{")
    raise OSError("the disk is full")


def test_agent_command_uses_the_chosen_model(run, tmp_path, monkeypatch):
    class PretendClaude:
        provider = "pretend"

        def __init__(self, model):
            self.name = model

        def ask(self, *_):
            files = [{"path": "app.py", "reason": self.name, "likely": True}]
            return Reply(
                data={"requests": [], "files": files},
                seconds=1,
                cost_usd=None,
                input_tokens=1,
                output_tokens=1,
            )

    monkeypatch.setattr(commands, "ClaudeCode", PretendClaude)
    output = tmp_path / "p.json"

    code, text = run(
        "predict",
        output,
        "--folder",
        tmp_path / "old",
        "--tool",
        "agent",
        "--model",
        "m",
    )

    assert code == 0
    assert "Sending the old code to pretend" in text
    assert read(output)["tool"] == "our agent, m"
    assert read(output)["predictions"][0]["files"] == ["app.py"]
