"""The test questions and their answers.

They are kept in two files. A tool under test is only ever given a question,
so it cannot see the answer by accident.
"""

import json
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath


class BenchmarkError(Exception):
    """The test questions, the answers or the old code cannot be used."""


class Group(StrEnum):
    """Practice features are for improving the tool. Final ones only for scoring."""

    PRACTICE = "practice"
    FINAL = "final"


@dataclass(frozen=True)
class Question:
    """One real feature, described without saying which files it changed."""

    pull_request: int
    group: Group
    title: str
    description: str


@dataclass(frozen=True)
class Benchmark:
    """All questions about one repository, such as "inventree/InvenTree"."""

    repository: str
    questions: tuple[Question, ...]


@dataclass(frozen=True)
class Answer:
    """What the feature really changed, as recorded by Git.

    `changed` files existed before the feature. `added` files did not, so no
    tool can find them in the old code.
    """

    pull_request: int
    commit_before: str
    commit: str
    changed: tuple[str, ...]
    added: tuple[str, ...]

    @property
    def files_to_find(self) -> tuple[str, ...]:
        """The existing Python files a tool should predict. Tests do not count."""
        return tuple(
            path for path in self.changed if path.endswith(".py") and not is_test(path)
        )


def is_test(path: str) -> bool:
    """Say if a file only tests other code, judging by its name and folder."""
    file = PurePosixPath(path)
    return (
        not {"test", "tests", "testing"}.isdisjoint(file.parts[:-1])
        or file.stem in {"test", "tests", "conftest"}
        or file.stem.startswith("test_")
        or file.stem.endswith(("_test", "_tests"))
    )


def answers_path(questions_path: Path) -> Path:
    """The answers are saved next to the questions, in a file of their own."""
    return questions_path.with_name(f"{questions_path.stem}-answers.json")


def load_questions(path: Path) -> Benchmark:
    """Read the questions, and refuse a file with mistakes in it."""
    data = read_json(path)
    try:
        questions = tuple(
            Question(
                pull_request=item["pull_request"],
                group=Group(item["group"]),
                title=item["title"],
                description=item["description"],
            )
            for item in data["questions"]
        )
        repository = data["repository"]
    except (KeyError, TypeError, ValueError) as error:
        raise BenchmarkError(f"{path} has a wrong or missing value: {error}") from error

    # The name becomes part of a web address and a folder, so check it.
    if not re.fullmatch(r"[A-Za-z0-9][\w-]*/[A-Za-z0-9][\w.-]*", repository, re.ASCII):
        raise BenchmarkError(f"Not a GitHub repository name: {repository}")
    numbers = [question.pull_request for question in questions]
    if not numbers or not all(type(number) is int for number in numbers):
        raise BenchmarkError(f"{path} needs questions with pull request numbers")
    if len(set(numbers)) != len(numbers):
        raise BenchmarkError(f"{path} has the same pull request twice")
    return Benchmark(repository, questions)


def load_answers(path: Path) -> dict[int, Answer]:
    """Read the answers, by pull request number."""
    data = read_json(path)
    try:
        answers = [
            Answer(
                pull_request=item["pull_request"],
                commit_before=item["commit_before"],
                commit=item["commit"],
                changed=tuple(item["changed"]),
                added=tuple(item["added"]),
            )
            for item in data["answers"]
        ]
    except (KeyError, TypeError) as error:
        raise BenchmarkError(f"{path} has a wrong or missing value: {error}") from error
    return {answer.pull_request: answer for answer in answers}


def save_answers(path: Path, answers: list[Answer]) -> None:
    """Write the answers in a form that is easy to read and compare."""
    data = {
        "about": "Made by a script from Git history. Do not edit by hand, and do "
        "not show this file to a tool that is being tested.",
        "answers": [
            {
                "pull_request": answer.pull_request,
                "commit_before": answer.commit_before,
                "commit": answer.commit,
                "changed": list(answer.changed),
                "added": list(answer.added),
            }
            for answer in answers
        ],
    }
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def read_json(path: Path) -> dict:
    """Read a JSON file, with a clear message if that is not possible."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise BenchmarkError(f"Cannot read {path}: {error}") from error
