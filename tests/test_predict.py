"""Checks how tools answer the questions, and how they are compared."""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from find_gaps_quickly.ai import agent
from find_gaps_quickly.ai.base import AIError, Reply, UnfinishedError
from find_gaps_quickly.evaluation import __main__ as commands
from find_gaps_quickly.evaluation.__main__ import main
from find_gaps_quickly.evaluation.features import Group
from find_gaps_quickly.evaluation.predict import (
    Found,
    claude_code_map_tool,
    explorer_tool,
    keyword_tool,
    predict,
)
from find_gaps_quickly.evaluation.scoring import load_predictions
from find_gaps_quickly.storage import CodeMap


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


def test_answers_only_practice_questions(run, tmp_path):
    output = tmp_path / "out" / "predictions.json"

    code, _ = run("predict", output, "--folder", tmp_path / "old", "--limit", 2)

    assert code == 0
    predictions = read(output)["predictions"]
    assert [item["pull_request"] for item in predictions] == [1, 2]
    assert "shop/payments.py" in predictions[0]["files"]
    assert len(predictions[0]["files"]) == 2
    assert predictions[0]["seconds"] > 0
    assert predictions[0]["cost_usd"] == 0


def test_a_small_test_can_grow_without_asking_again(run, tmp_path):
    output = tmp_path / "predictions.json"
    old = ("--folder", tmp_path / "old")

    run("predict", output, *old, "--first", 1)
    first = read(output)["predictions"]
    run("predict", output, *old, "--resume")

    assert [item["pull_request"] for item in first] == [1]
    assert [item["pull_request"] for item in read(output)["predictions"]] == [1, 2]
    assert read(output)["predictions"][0] == first[0]


def test_a_smaller_test_never_deletes_earlier_answers(run, tmp_path):
    output = tmp_path / "predictions.json"
    old = ("--folder", tmp_path / "old")
    run("predict", output, *old)
    before = read(output)

    code, _ = run("predict", output, *old, "--first", 1, "--resume")

    assert code == 1
    assert read(output) == before


@pytest.mark.parametrize("command", ["predict", "score", "compare"])
@pytest.mark.parametrize(
    ("arguments", "message"),
    [(["--first", "0"], "must be 1 or more"), (["--first", "1", "--final"], "--final")],
)
def test_first_is_checked(run, tmp_path, command, arguments, message):
    """A score for one final question would say too much about its answer."""
    code, text = run(command, tmp_path / "file.json", *arguments)

    assert code == 1
    assert message in text
    assert not (tmp_path / "file.json").exists()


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
        (["--resume"], "another tool: something else"),
    ],
)
def test_mistakes_are_explained(run, tmp_path, arguments, message):
    output = tmp_path / "p.json"
    output.write_text('{"tool": "something else", "predictions": []}')

    code, text = run("predict", output, *arguments)

    assert code == 1
    assert message in text


def test_missing_old_code_is_explained(run, tmp_path):
    code, text = run("predict", tmp_path / "p.json", "--folder", tmp_path / "nowhere")

    assert code == 1
    assert "Run prepare first" in text
    assert not (tmp_path / "p.json").exists()


def test_the_baseline_gets_the_folder_and_the_same_question(tmp_path):
    class PretendClaude:
        def ask_about_folder(self, instructions, question, _, limit, folder, server=()):
            self.got = (question, limit, folder)
            self.extra = (instructions, server)
            return Reply(
                data={"files": ["app.py"]},
                seconds=1,
                cost_usd=0.2,
                input_tokens=1,
                output_tokens=1,
            )

    claude = PretendClaude()

    found = explorer_tool(claude)(None, tmp_path, "Refund\npay total")

    assert found == Found(files=("app.py",), cost_usd=0.2)
    # Our agent has the same time for all of its turns together.
    assert claude.got == (
        "Feature:\nRefund\npay total",
        agent.TIME_LIMIT_SECONDS,
        tmp_path,
    )
    alone, no_server = claude.extra
    assert no_server == ()

    with CodeMap(tmp_path / "map.db") as code_map:
        claude_code_map_tool(claude)(code_map, tmp_path, "Refund")

    # The map is the only difference, or we would measure something else too.
    instructions, server = claude.extra
    assert instructions.startswith(alone)
    assert server[-4:] == ("mcp", str(tmp_path), "--map", str(tmp_path / "map.db"))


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

    found = explorer_tool(PretendClaude())(None, tmp_path, "Refund")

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


@pytest.mark.parametrize(
    "text", ['{"tool": "our agent, m", "predictions": []}', "my own notes"]
)
def test_another_file_is_never_replaced(run, tmp_path, text):
    """Forgetting --tool must not destroy answers of another tool."""
    output = tmp_path / "p.json"
    output.write_text(text)

    code, _ = run("predict", output, "--folder", tmp_path / "old")

    assert code == 1
    assert output.read_text() == text


def test_a_free_tool_can_run_again_with_the_same_settings(run, tmp_path):
    output = tmp_path / "p.json"

    for _ in range(2):
        assert run("predict", output, "--folder", tmp_path / "old")[0] == 0


def test_tools_get_a_full_folder_path(questions, tmp_path, monkeypatch):
    """Claude Code can answer with full paths, so we must know the full folder."""
    monkeypatch.chdir(tmp_path)
    folders = []

    def remember(_, folder, __):
        folders.append(folder)
        return Found(files=(), cost_usd=0)

    predict(questions, Path("old"), Group.PRACTICE, "x", remember, tmp_path / "p.json")

    assert all(folder.is_absolute() for folder in folders) and len(folders) == 2


def test_broken_letters_from_an_ai_can_be_saved(questions, tmp_path):
    output = tmp_path / "p.json"
    broken = Found(files=("\ud83d.py", "caf\u00e9.py"), cost_usd=0)

    predict(questions, tmp_path / "old", Group.PRACTICE, "x", lambda *_: broken, output)

    assert load_predictions(output)[1][1].files == broken.files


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


@pytest.fixture
def save(tmp_path, run):
    """Write the answers, and save predictions for questions 1 and 2."""
    changed = {1: ["a.py", "b.py"], 2: ["c.py"], 3: ["d.py"]}
    answers = [
        {
            "pull_request": number,
            "commit_before": "a",
            "commit": "b",
            "changed": files,
            "added": [],
        }
        for number, files in changed.items()
    ]
    (tmp_path / "shop-answers.json").write_text(json.dumps({"answers": answers}))

    def save_predictions(name, first, second, **more):
        predictions = [
            {"pull_request": number, "files": files, "seconds": 2, "cost_usd": 0.5}
            for number, files in ((1, first), (2, second))
        ]
        predictions[1] |= more
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps({"tool": name, "predictions": predictions}))
        return path

    return save_predictions


def test_comparison_worked_out_by_hand(run, save):
    ours = save("ours", ["a.py", "b.py"], ["x.py"])
    baseline = save("baseline", ["a.py"], ["c.py"])

    code, text = run("compare", ours, baseline)

    assert code == 0
    # Ours: recall (2/2 + 0/1) / 2. Baseline: recall (1/2 + 1/1) / 2.
    assert "ours\n  Recall      50%\n  Precision   50%" in text
    assert "baseline\n  Recall      75%\n  Precision   100%" in text
    assert "ours\n  recall: better 1, worse 1, same 0" in text
    assert "precision: better 0, worse 1, same 1" in text
    assert "2.00 s per question" in text
    assert "They do not prove" in text


def test_only_the_first_questions_can_be_compared(run, save):
    ours = save("ours", ["a.py", "b.py"], ["x.py"])

    for command in ("compare", "score"):
        text = run(command, ours, "--first", 1)[1]
        assert "Recall      100%" in text
        assert "1 practice (first 1 of 2)" in text
        assert "x.py" not in text


def test_a_tool_that_lists_everything_does_not_look_like_the_winner(run, save):
    everything = [f"{name}.py" for name in "abcdefghij"]
    ours = save("ours", everything, everything)
    baseline = save("baseline", ["a.py"], ["c.py"])

    _, text = run("compare", ours, baseline)

    assert "recall: better 1, worse 0, same 1" in text
    assert "precision: better 0, worse 2, same 0" in text


def test_a_very_fast_tool_does_not_take_zero_seconds(run, save):
    fast = save("fast", ["a.py"], ["c.py"], seconds=0.0)
    text = run("compare", fast)[1]
    assert "1.00 s per question" in text

    path = save("faster", ["a.py"], ["c.py"])
    data = read(path)
    for item in data["predictions"]:
        item["seconds"] = 0.012
    path.write_text(json.dumps(data))

    assert "0.01 s per question" in run("compare", path)[1]
    assert "0.01 s per question" in run("score", path)[1]


def test_the_report_says_what_was_not_equal(run, save):
    ours = save("ours", ["a.py"], [], finished=False, cost_usd=None)

    for command in ("compare", "score"):
        text = run(command, ours)[1]
        assert "1 of 2, counted as finding no files" in text
        assert "not measured for 1 of 2" in text

    text = run("compare", ours)[1]
    assert "The time to make the map is not included" in text
    assert "could read and search files, but not run commands" in text


def test_the_report_says_how_often_the_map_was_used(run, save):
    ours = save("ours", ["a.py"], ["c.py"])
    assert "Map used" not in run("score", ours)[1]
    data = read(ours)
    data["predictions"][0]["map_calls"] = 3
    data["predictions"][1]["map_calls"] = 0
    ours.write_text(json.dumps(data))

    for command in ("compare", "score"):
        assert "Map used    in 1 of 2 answers" in run(command, ours)[1]


def test_two_files_of_the_same_tool_are_refused(run, save):
    ours = save("ours", ["a.py"], [])

    code, text = run("compare", ours, ours)

    assert code == 1
    assert "same tool name" in text


def test_final_answers_stay_hidden_in_a_comparison(run, save, tmp_path):
    path = save("ours", ["a.py"], [])
    data = read(path)
    data["predictions"].append({"pull_request": 3, "files": ["wrong.py"]})
    path.write_text(json.dumps(data))

    code, text = run("compare", path, "--final")

    assert code == 0
    assert "1 final" in text
    assert "d.py" not in text


@pytest.mark.parametrize(
    ("tool", "extra", "reason"),
    [
        ("claude-code", ["--api"], "cannot be used with --api"),
        ("keywords", ["--api"], "cannot be used with --api"),
        ("api-tools", [], "needs --api, and costs money"),
    ],
)
def test_the_api_is_only_for_some_tools(run, tmp_path, tool, extra, reason):
    code, text = run(
        "predict", tmp_path / "p.json", "--tool", tool, "--model", "m", *extra
    )

    assert code == 1
    assert reason in text


@pytest.mark.parametrize(
    ("tool", "name"),
    [
        ("agent", "our agent, m, API"),
        ("design", "our design command, m, API"),
        ("api-tools", "Claude with tool calls, m, API"),
    ],
)
def test_the_name_says_that_the_api_was_used(tool, name):
    """So the scores of both ways are never mixed up."""
    options = SimpleNamespace(tool=tool, model="m", api=True)

    assert commands._choose_tool(options, None)[0] == name


def test_the_cost_of_a_paid_test_is_always_said(questions, tmp_path, run, monkeypatch):
    """Also for questions without an answer, because they cost money too."""

    class PretendAPI:
        provider = "pretend API"

        def __init__(self, _):
            pass

        def ask_about_folder(self, *_):
            raise UnfinishedError("no time left")

        def spent(self):
            return "This cost about $3.00."

    monkeypatch.setattr(commands, "ClaudeAPI", PretendAPI)

    code, text = run(
        "predict",
        tmp_path / "p.json",
        *("--folder", tmp_path / "old", "--tool", "api-tools"),
        *("--model", "m", "--api"),
    )

    assert code == 0
    assert "Did not finish" in text
    assert "This cost about $3.00." in text
