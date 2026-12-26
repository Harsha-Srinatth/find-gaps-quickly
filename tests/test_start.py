"""Checks the guided start with typed answers and a pretend AI."""

import subprocess
import sys
from pathlib import Path

import pytest

from find_gaps_quickly import cli, start
from find_gaps_quickly.ai.base import AIError, Reply
from find_gaps_quickly.cli import main
from find_gaps_quickly.downloads import Download, DownloadError

DESIGN = {
    "summary": "Customers get money back.",
    "changes": [{"path": "app.py", "names": [], "what": "Add a button."}],
    "new_files": [],
    "risks": [],
    "questions": [],
}


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    folder = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: folder)
    monkeypatch.setattr(start, "find_claude", lambda: "claude")
    return folder


@pytest.fixture
def asked(monkeypatch):
    """What the pretend AI was asked."""
    questions = []

    class PretendClaude:
        provider = "pretend company"

        def __init__(self, model):
            self.name = model

        def ask_about_folder(self, _, question, shape, time_limit, folder):
            questions.append((self.name, question, (folder / "app.py").read_text()))
            return Reply(
                data=DESIGN, seconds=1, cost_usd=None, input_tokens=1, output_tokens=1
            )

    monkeypatch.setattr(cli, "ClaudeCode", PretendClaude)
    return questions


@pytest.fixture
def talk(monkeypatch, capsys):
    """Start with these answers. After the last one, there is nobody to answer."""

    def run(*answers, command=()):
        left = list(answers)

        def answer(question):
            print(question, end="")
            if not left:
                raise EOFError
            typed = left.pop(0)
            if isinstance(typed, BaseException):
                raise typed
            return typed() if callable(typed) else str(typed)

        monkeypatch.setattr("builtins.input", answer)
        code = main(["start", *map(str, command)])
        assert not left, "not every answer was used"
        output = capsys.readouterr()
        return code, output.out, output.err

    return run


def test_a_folder_is_scanned_and_shown_without_ai(repo, talk, asked):
    code, text, problems = talk(f'"{repo}"', "4", "3", "", "refund payments", "Q")

    assert code == 0
    assert "Files       4\n" in text
    assert "shop/cart.py  (used by 2 files)" in text
    assert "1. shop/payments.py" in text
    assert "The same as: find-gaps-quickly show" in text
    assert "Error" not in problems
    assert not asked


def test_a_wrong_project_is_asked_again(repo, talk):
    code, text, problems = talk(
        "", "nowhere", "a\0b", "~no-such-user-x", repo / "app.py", repo, "q"
    )

    assert code == 0
    assert "Type a folder or a link" in problems
    assert "does not exist" in problems
    assert "a file, not a folder" in problems
    assert "What do you want to know?" in text


def test_a_wrong_project_in_the_command_ends_it(talk):
    """A script must see that it failed."""
    code, _, problems = talk(command=["nowhere"])

    assert code == 1
    assert "does not exist" in problems


def test_a_link_is_downloaded(repo, talk, monkeypatch):
    links = []

    def pretend_download(link):
        links.append(link)
        if "missing" in link:
            raise DownloadError("no such project")
        return Download(folder=repo, problem="no connection")

    monkeypatch.setattr(start, "download", pretend_download)

    _, text, problems = talk("github.com/a/missing", " https://github.com/a/b ", "q")

    assert links == ["github.com/a/missing", "https://github.com/a/b"]
    assert "Error: no such project" in problems
    assert "can be an older version, because the update failed: no conn" in problems
    assert f"The project is in {repo}" in text


def test_a_design_is_asked_for_and_saved(repo, talk, asked, tmp_path):
    saved = tmp_path / "refunds"
    code, text, _ = talk("2", "Refunds", "opus", saved, "y", "q", command=[repo])

    assert code == 0
    [(model, question, _)] = asked
    assert (model, question) == ("opus", "Feature:\nRefunds")
    assert "Customers get money back." in text
    assert "Customers get money" in saved.with_suffix(".md").read_text("utf-8")
    assert "design --ai=opus" in text


@pytest.mark.parametrize("answer", ["n", "", "maybe"])
def test_nothing_is_sent_without_a_yes(repo, talk, asked, answer):
    _, text, _ = talk("2", "Refunds", "opus", "", answer, "q", command=[repo])

    assert not asked
    assert "is sent to Anthropic" in text
    assert "Nothing was sent." in text


def test_nothing_is_sent_without_a_model(repo, talk, asked):
    assert "Nothing was sent." in talk("1", "", "q", command=[repo])[1]
    assert not asked


def test_the_model_is_asked_once(repo, talk, asked):
    talk("2", "One", "opus", "", "y", "2", "Two", "", "y", "q", command=[repo])
    talk("2", "Three", "", "y", "q", command=[repo, "--ai", "haiku"])

    assert [model for model, *_ in asked] == ["opus", "opus", "haiku"]


def test_the_ai_sees_edits_made_during_the_conversation(repo, talk, asked, write):
    def edit_and_agree():
        write(repo / "app.py", "x = 2\n")
        return "y"

    talk("2", "Refunds", "opus", "", edit_and_agree, "q", command=[repo])

    assert asked[0][2] == "x = 2\n"


def test_a_bad_file_name_is_asked_again_before_sending(repo, talk, asked, tmp_path):
    _, _, problems = talk(
        "2", "Refunds", "opus", ".", "~no-such-user-x/a", repo / "x.md",
        tmp_path / "ok.md", "y", "q",
        command=[repo],
    )  # fmt: skip

    assert "inside the project" in problems
    assert (tmp_path / "ok.md").exists()
    assert len(asked) == 1


def test_an_error_does_not_end_the_conversation(repo, talk, monkeypatch):
    def fail():
        raise AIError("Claude Code is not installed")

    monkeypatch.setattr(start, "find_claude", fail)

    code, text, problems = talk("1", "5", "4", "q", command=[repo])

    assert code == 0
    assert "Error: Claude Code is not installed" in problems
    assert "Type 1, 2, 3, 4 or q." in text
    assert "Most used files" in text


def test_a_feature_can_start_with_a_dash(repo, talk, asked):
    _, text, _ = talk("3", "-payment", "2", "-5% price", "m", "", "y", "q",
                      command=[repo])  # fmt: skip

    assert "shop/payments.py" in text
    assert asked[0][1] == "Feature:\n-5% price"


def test_a_project_without_python_ends_early(tmp_path, talk):
    folder = tmp_path / "empty"
    folder.mkdir()

    code, text, _ = talk(command=[folder])

    assert code == 0
    assert "There are no Python files" in text
    assert "What do you want to know?" not in text


def test_the_end_of_the_answers_is_not_an_error(repo, talk):
    assert talk(command=[repo])[0] == 0
    assert talk("2", command=[repo])[0] == 0


def test_unreadable_letters_are_asked_again(repo, talk):
    unreadable = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad")

    code, text, problems = talk(unreadable, "4", "q", command=[repo])

    assert code == 0
    assert "Type it again" in problems
    assert "Most used files" in text


def test_a_password_is_never_shown(talk):
    _, text, problems = talk("me:secret@github.com/owner/shop")

    assert "public GitHub project" in problems
    assert "secret" not in text + problems


def test_ctrl_c_stops(repo, talk):
    code, _, problems = talk(KeyboardInterrupt(), command=[repo])

    assert (code, problems.splitlines()[-1]) == (130, "Stopped.")


def test_the_shown_command_can_be_used_again(repo, talk):
    """Spaces and quotes must not split the feature into several words."""
    text = talk("3", "refund a payment", "q", command=[repo])[1]
    [shown] = [line for line in text.splitlines() if line.startswith("The same as")]

    command = shown.partition("find-gaps-quickly ")[2]
    result = subprocess.run(
        f'"{sys.executable}" -c "import sys; print(sys.argv[1:])" {command}',
        shell=True, capture_output=True, text=True, check=True,
    )  # fmt: skip

    assert result.stdout.strip() == str(["find", str(repo), "refund a payment"])


def test_with_the_api_the_user_agrees_to_pay(repo, talk, asked, monkeypatch):
    monkeypatch.setattr(cli, "ClaudeAPI", cli.ClaudeCode)
    monkeypatch.setattr(start, "check_ready", lambda: None)

    def no_claude_code():
        raise AssertionError("the API does not need Claude Code")

    monkeypatch.setattr(start, "find_claude", no_claude_code)

    code, text, _ = talk(
        "2", "Refunds", "claude-x", "", "y", "q", command=[repo, "--api"]
    )

    assert code == 0
    assert "For example claude-opus-5-6" in text
    assert "It costs money on your API account" in text
    assert "limits of your Claude plan" not in text
    assert "design --ai=claude-x --api" in text
    assert asked[0][0] == "claude-x"


def test_with_the_api_a_missing_key_is_said_first(repo, talk, asked, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    code, _, errors = talk("2", "q", command=[repo, "--api"])

    assert code == 0
    assert "There is no API key" in errors
    assert asked == []
