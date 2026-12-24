"""Checks the test questions and the way their answers are found."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from find_gaps_quickly.evaluation.__main__ import main, prepare
from find_gaps_quickly.evaluation.features import (
    Answer,
    BenchmarkError,
    Group,
    answers_path,
    load_answers,
    load_questions,
)
from find_gaps_quickly.evaluation.history import History
from find_gaps_quickly.paths import is_test

QUESTIONS = Path(__file__).parents[1] / "benchmarks" / "inventree.json"


def git_in(project):
    """Run Git in this folder, without using the developer's own settings."""

    def run(*arguments):
        settings = ["user.name=Test", "user.email=test@example.com"]
        settings += ["commit.gpgsign=false", "core.autocrlf=false"]
        options = [part for setting in settings for part in ("-c", setting)]
        return subprocess.run(
            ["git", *options, *arguments],
            cwd=project,
            check=True,
            capture_output=True,
            encoding="utf-8",
        ).stdout.strip()

    return run


@pytest.fixture
def git(tmp_path):
    """Run Git in the small project of this test."""
    return git_in(tmp_path / "project")


@pytest.fixture
def project(finished_project, tmp_path):
    """A copy of the finished project that a test can change safely."""
    return shutil.copytree(finished_project, tmp_path / "project")


@pytest.fixture(scope="module")
def finished_project(tmp_path_factory, write):
    """A project where feature #7 changes, adds, renames and deletes files.

    Starting Git is slow, so this is made once and then copied.
    """
    folder = tmp_path_factory.mktemp("finished")
    git = git_in(folder)
    git("init", "--quiet", "--initial-branch=main")
    git("config", "uploadpack.allowFilter", "true")
    git("config", "uploadpack.allowAnySHA1InWant", "true")
    write(folder / "shop/cart.py", "total = 1\n")
    write(folder / "shop/old.py", "a = 1\nb = 2\nc = 3\n")
    write(folder / "shop/gone.py", "gone = True\n")
    write(folder / "shop/same.py", "same = True\n")
    write(folder / "tests/test_cart.py", "")
    write(folder / "caf\u00e9 menu.md", "old\n")
    # Asks Git to use the line endings of the computer it runs on.
    write(folder / ".gitattributes", "* text=auto\n")
    git("add", "-A")
    git("commit", "--quiet", "-m", "Start (needed for #7)")

    write(folder / "shop/cart.py", "total = 2\n")
    write(folder / "shop/discount.py", "discount = 1\n")
    write(folder / "tests/test_cart.py", "assert True\n")
    write(folder / "caf\u00e9 menu.md", "new\n")
    (folder / "shop/old.py").rename(folder / "shop/new.py")
    (folder / "shop/gone.py").unlink()
    git("add", "-A")
    git("commit", "--quiet", "-m", "Add discounts (#7)")

    write(folder / "shop/same.py", "same = False\n")
    git("commit", "--quiet", "-a", "-m", "Later work, see (#7) (#17)")
    return folder


@pytest.fixture
def questions(tmp_path):
    """Write a small file of questions, with any values replaced."""

    def write_questions(repository="someone/shop", numbers=(7,), **changes):
        item = {"group": "practice", "title": "Discounts", "description": "Add them."}
        data = {
            "repository": repository,
            "questions": [{"pull_request": n, **item, **changes} for n in numbers],
        }
        path = tmp_path / "shop.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    return write_questions


def test_finds_what_a_feature_changed(git, project, tmp_path):
    history = History.download(project.as_uri(), tmp_path / "history.git")

    assert history.find_answers([7]) == [
        Answer(
            pull_request=7,
            commit_before=git("rev-parse", "HEAD~2"),
            commit=git("rev-parse", "HEAD~1"),
            changed=(
                "caf\u00e9 menu.md",
                "shop/cart.py",
                "shop/gone.py",
                "shop/old.py",
                "tests/test_cart.py",
            ),
            added=("shop/discount.py", "shop/new.py"),
        )
    ]


def test_only_existing_python_code_must_be_found(project, tmp_path):
    history = History.download(project.as_uri(), tmp_path / "history.git")

    [answer] = history.find_answers([7])

    assert answer.files_to_find == ("shop/cart.py", "shop/gone.py", "shop/old.py")


def test_merged_branch_counts_as_one_change(git, project, write, tmp_path):
    git("checkout", "--quiet", "-b", "work")
    for text in ("one", "two"):
        write(project / f"shop/{text}.py", text)
        git("add", "-A")
        git("commit", "--quiet", "-m", f"Step {text} (#8)")
    git("checkout", "--quiet", "main")
    git("merge", "--quiet", "--no-ff", "-m", "Add numbers (#8)", "work")
    history = History.download(project.as_uri(), tmp_path / "history.git")

    [answer] = history.find_answers([8])

    assert (answer.changed, answer.added) == ((), ("shop/one.py", "shop/two.py"))


def test_unknown_or_repeated_feature_is_an_error(git, project, write, tmp_path):
    history = History.download(project.as_uri(), tmp_path / "first.git")
    with pytest.raises(BenchmarkError, match="#99, found 0"):
        history.find_answers([99])

    write(project / "again.py")
    git("add", "-A")
    git("commit", "--quiet", "-m", "Add discounts again (#7)")
    history = History.download(project.as_uri(), tmp_path / "second.git")
    with pytest.raises(BenchmarkError, match="#7, found 2"):
        history.find_answers([7])


def test_first_commit_has_no_code_before_it(git, write, tmp_path):
    folder = tmp_path / "project"
    write(folder / "app.py")
    git("init", "--quiet", "--initial-branch=main")
    git("config", "uploadpack.allowFilter", "true")
    git("add", "-A")
    git("commit", "--quiet", "-m", "Start (#1)")
    history = History.download(folder.as_uri(), tmp_path / "history.git")

    with pytest.raises(BenchmarkError, match="no code from before #1"):
        history.find_answers([1])


def test_old_code_is_exact_and_has_no_history(git, project, tmp_path):
    history = History.download(project.as_uri(), tmp_path / "history.git")
    folder = tmp_path / "before" / "7"

    history.save_code(git("rev-parse", "HEAD~2"), folder)

    files = {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file()
    }
    assert files == {
        ".gitattributes": b"* text=auto\n",
        "shop/cart.py": b"total = 1\n",
        "shop/old.py": b"a = 1\nb = 2\nc = 3\n",
        "shop/gone.py": b"gone = True\n",
        "shop/same.py": b"same = True\n",
        "tests/test_cart.py": b"",
        "caf\u00e9 menu.md": b"old\n",
    }
    assert [p.name for p in folder.parent.iterdir()] == ["7"]


def test_stopped_download_is_started_again(git, project, write, tmp_path):
    history = History.download(project.as_uri(), tmp_path / "history.git")
    folder = tmp_path / "before" / "7"
    write(tmp_path / "before" / "7.part" / "half.py")

    history.save_code(git("rev-parse", "HEAD~2"), folder)

    assert (folder / "shop/cart.py").exists()
    assert not (folder / "half.py").exists()


def test_prepare_saves_answers_and_checks_them_next_time(project, questions, tmp_path):
    path = questions()
    address = project.as_uri()

    assert "Files to find  3" in prepare(path, tmp_path / "work", address)
    assert (tmp_path / "work/someone-shop/before/7/shop/gone.py").exists()
    saved = answers_path(path).read_text(encoding="utf-8")
    prepare(path, tmp_path / "work", address)
    assert answers_path(path).read_text(encoding="utf-8") == saved

    changed = saved.replace("shop/cart.py", "shop/wrong.py")
    answers_path(path).write_text(changed, encoding="utf-8")
    with pytest.raises(BenchmarkError, match="does not match"):
        prepare(path, tmp_path / "work", address)


@pytest.mark.parametrize(
    "changes",
    [
        {"repository": "../shop"},
        {"repository": "someone/shop/more"},
        {"repository": "--upload-pack=x/shop"},
        {"numbers": ()},
        {"numbers": (7, 7)},
        {"numbers": ("7",)},
        {"group": "other"},
    ],
)
def test_questions_with_mistakes_are_refused(questions, changes):
    with pytest.raises(BenchmarkError):
        load_questions(questions(**changes))


def test_command_reports_a_missing_file(tmp_path, capsys):
    assert main(["prepare", str(tmp_path / "missing.json")]) == 1
    assert "Error: Cannot read" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("shop/tests/helpers.py", True),
        ("shop/test_cart.py", True),
        ("shop/cart_test.py", True),
        ("shop/tests.py", True),
        ("conftest.py", True),
        ("shop/cart.py", False),
        ("shop/contest.py", False),
        ("shop/latest.py", False),
        ("shop/testimonials.py", False),
    ],
)
def test_recognises_test_files(path, expected):
    assert is_test(path) is expected


@pytest.mark.parametrize("name", ["inventree", "polar"])
def test_each_project_has_ten_questions_in_each_group(name):
    path = QUESTIONS.with_name(f"{name}.json")
    groups = [question.group for question in load_questions(path).questions]

    assert groups.count(Group.PRACTICE) == groups.count(Group.FINAL) == 10


@pytest.mark.parametrize("name", ["inventree", "polar"])
def test_questions_do_not_give_away_the_answers(name):
    """Failures show only question numbers, because the answers stay secret."""
    path = QUESTIONS.with_name(f"{name}.json")
    questions = load_questions(path).questions
    answers = load_answers(answers_path(path))
    numbers = {question.pull_request for question in questions}
    without_answer = sorted(numbers ^ answers.keys())
    assert without_answer == []

    empty, given_away = [], []
    for question in questions:
        text = f"{question.title} {question.description}"
        answer = answers[question.pull_request]
        if not answer.files_to_find:
            empty.append(question.pull_request)
        if any(Path(file).name in text for file in answer.changed + answer.added):
            given_away.append(question.pull_request)

    assert (empty, given_away) == ([], [])


GIT = "git.exe" if sys.platform == "win32" else "git"


def test_never_runs_git_from_the_current_folder(install, tmp_path, monkeypatch):
    """A project could contain its own git.exe, and Windows would start that one."""
    install(f"project/{GIT}", f"tools/{GIT}", path=[".", "tools"])
    monkeypatch.chdir(tmp_path / "project")
    started = []

    def run(command, **_):
        started.append(command[0])
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("find_gaps_quickly.evaluation.history.subprocess.run", run)

    History.download("somewhere", tmp_path / "project").find_answers([])

    assert [Path(program) for program in started] == [tmp_path / "tools" / GIT]


def test_missing_git_is_explained(install, tmp_path, monkeypatch):
    install(f"project/{GIT}", path=["tools"])
    monkeypatch.chdir(tmp_path / "project")

    with pytest.raises(BenchmarkError, match="Git is not installed"):
        History(tmp_path).find_answers([])


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows runs .cmd files")
def test_skips_a_git_script(install, tmp_path, monkeypatch):
    """Windows can change our options on the way to a .cmd file."""
    install("wrapper/git.cmd", "tools/git.exe", path=["wrapper", "tools"])
    started = []

    def run(command, **_):
        started.append(command[0])
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("find_gaps_quickly.evaluation.history.subprocess.run", run)

    History(tmp_path).find_answers([])

    assert [Path(program) for program in started] == [tmp_path / "tools" / "git.exe"]
