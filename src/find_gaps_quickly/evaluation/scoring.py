"""Compares predicted files with the files a feature really changed.

Every tool is scored by this file, so all tools follow the same rules.
"""

from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from find_gaps_quickly.evaluation.features import (
    Answer,
    BenchmarkError,
    read_json,
)
from find_gaps_quickly.paths import is_test


@dataclass(frozen=True)
class Prediction:
    """What one tool answered for one feature. None means "not measured"."""

    pull_request: int
    files: tuple[str, ...]
    seconds: float | None = None
    cost_usd: float | None = None
    # False if the tool ran out of time. Then `files` is empty.
    finished: bool = True
    # How often it used our map, for tools that could choose to.
    map_calls: int | None = None


@dataclass(frozen=True)
class Score:
    """How good one prediction was."""

    pull_request: int
    found: tuple[str, ...]
    missed: tuple[str, ...]
    wrong: tuple[str, ...]

    @property
    def recall(self) -> float:
        """The part of the really changed files that was found, from 0 to 1."""
        return len(self.found) / (len(self.found) + len(self.missed))

    @property
    def precision(self) -> float:
        """The part of the predicted files that was right, from 0 to 1.

        Predicting nothing scores 0, so staying silent never looks good.
        """
        predicted = len(self.found) + len(self.wrong)
        return len(self.found) / predicted if predicted else 0.0


@dataclass(frozen=True)
class Average:
    """The average over features. Each feature counts equally, big or small."""

    features: int
    recall: float
    precision: float


def score(
    answer: Answer, prediction: Prediction, leave_out: Collection[str] = ()
) -> Score | None:
    """Compare one prediction with the answer.

    Some predicted files are neither right nor wrong: tests, files that are not
    Python, and new files the feature really added. `leave_out` files are not
    counted at all. The result is None if that leaves nothing to find.
    """
    real = set(answer.files_to_find) - set(leave_out)
    if not real:
        return None
    not_counted = {*answer.added, *leave_out}
    predicted = {
        path
        for path in map(_same_style, prediction.files)
        if path.endswith(".py") and not is_test(path) and path not in not_counted
    }
    return Score(
        pull_request=answer.pull_request,
        found=tuple(sorted(real & predicted)),
        missed=tuple(sorted(real - predicted)),
        wrong=tuple(sorted(predicted - real)),
    )


def average(scores: Sequence[Score]) -> Average:
    """Combine the scores of several features."""
    if not scores:
        raise BenchmarkError("There are no scores to combine")
    return Average(
        features=len(scores),
        recall=sum(item.recall for item in scores) / len(scores),
        precision=sum(item.precision for item in scores) / len(scores),
    )


def easy_files(answers: Collection[Answer]) -> tuple[str, ...]:
    """Files that at least half of all features changed, such as a version number.

    Guessing them needs no understanding of the feature.
    """
    counts = Counter(path for answer in answers for path in answer.files_to_find)
    return tuple(
        sorted(path for path, count in counts.items() if count * 2 >= len(answers))
    )


def load_predictions(path: Path) -> tuple[str, dict[int, Prediction]]:
    """Read the name of a tool and its predictions, by pull request number."""
    data = read_json(path)
    try:
        tool = data["tool"]
        predictions = [
            Prediction(
                pull_request=item["pull_request"],
                files=_text_list(item["files"]),
                seconds=_amount(item.get("seconds")),
                cost_usd=_amount(item.get("cost_usd")),
                finished=item.get("finished", True) is not False,
                map_calls=item.get("map_calls"),
            )
            for item in data["predictions"]
        ]
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise BenchmarkError(f"{path} has a wrong or missing value: {error}") from error
    by_number = {item.pull_request: item for item in predictions}
    if len(by_number) != len(predictions):
        raise BenchmarkError(f"{path} answers the same pull request twice")
    return str(tool), by_number


def _same_style(path: str) -> str:
    r"""Write a path the way Git does, so ".\shop\cart.py" is "shop/cart.py"."""
    return PurePosixPath(path.replace("\\", "/")).as_posix()


def _text_list(value: Iterable[object]) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise TypeError("files must be a list of paths")
    return tuple(value)


def _amount(value: object) -> float | None:
    if value is None:
        return None
    # In Python, True counts as the number 1, so it needs its own check.
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{value!r} is not a number")
    if not 0 <= value < float("inf"):
        raise ValueError(f"{value} is not a possible time or cost")
    return float(value)
