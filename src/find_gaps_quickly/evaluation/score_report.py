"""Turns scores into text. The calculations are in scoring.py."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from find_gaps_quickly.evaluation.features import (
    Answer,
    BenchmarkError,
    Group,
    Question,
)
from find_gaps_quickly.evaluation.scoring import (
    Prediction,
    Score,
    average,
    easy_files,
    score,
)


@dataclass(frozen=True)
class GroupScores:
    """All scores of one tool for one group of questions."""

    asked: tuple[Question, ...]
    group_size: int  # more than `asked` when only the first questions are used
    used: tuple[Prediction, ...]
    scores: tuple[Score, ...]
    easy: tuple[str, ...]
    without_easy: tuple[Score, ...]


def score_group(
    group: Group,
    questions: Sequence[Question],
    answers: Mapping[int, Answer],
    predictions: Mapping[int, Prediction],
    first: int | None = None,
) -> GroupScores:
    """Score one group, and refuse predictions that do not fit the questions.

    `first` uses only the first questions of the group, for a small test.
    """
    unknown = predictions.keys() - {question.pull_request for question in questions}
    if unknown:
        raise BenchmarkError(f"There is no question {_numbers(unknown)}")
    in_group = [question for question in questions if question.group is group]
    asked = in_group[:first]
    missing = {question.pull_request for question in asked} - predictions.keys()
    if missing:
        raise BenchmarkError(
            f"No prediction for {_numbers(missing)}. "
            "If the tool found nothing, give it an empty list of files."
        )
    pairs = [
        (answers[question.pull_request], predictions[question.pull_request])
        for question in asked
    ]
    easy = easy_files(answers.values())
    return GroupScores(
        asked=tuple(asked),
        group_size=len(in_group),
        used=tuple(prediction for _, prediction in pairs),
        scores=tuple(item for pair in pairs if (item := score(*pair))),
        easy=easy,
        without_easy=tuple(
            item for pair in pairs if (item := score(*pair, leave_out=easy))
        ),
    )


def score_report(
    tool: str,
    group: Group,
    questions: Sequence[Question],
    answers: Mapping[int, Answer],
    predictions: Mapping[int, Prediction],
    first: int | None = None,
) -> str:
    """Show the scores of one tool.

    Final questions only get totals. Seeing which files were missed would
    let us tune the tool to them.
    """
    result = score_group(group, questions, answers, predictions, first)
    scores = result.scores
    total = average(scores)
    found = sum(len(item.found) for item in scores)
    wrong = sum(len(item.wrong) for item in scores)
    to_find = found + sum(len(item.missed) for item in scores)

    lines = [
        f"Tool        {tool}",
        f"Questions   {total.features} {group}{part_of_group(result)}",
        f"Recall      {total.recall:.0%}  ({found} of {to_find} files found)",
        f"Precision   {total.precision:.0%}  "
        f"({found} of {found + wrong} predicted files were right)",
    ]
    if result.easy and result.without_easy:
        rest = average(result.without_easy)
        lines += [
            "",
            f"Without files that most features change ({', '.join(result.easy)}):",
            f"Recall      {rest.recall:.0%}",
            f"Precision   {rest.precision:.0%}",
        ]
    lines += ["", *effort(result)]
    if group is Group.PRACTICE:
        titles = {question.pull_request: question.title for question in result.asked}
        for item in scores:
            lines += [
                "",
                f"#{item.pull_request} {titles[item.pull_request]}",
                f"  recall {item.recall:.0%}, precision {item.precision:.0%}",
                *(f"  found   {path}" for path in item.found),
                *(f"  missed  {path}" for path in item.missed),
                f"  wrong   {len(item.wrong)} files",
            ]
    return "\n".join(lines)


def part_of_group(result: GroupScores) -> str:
    """Say so when a score is only about some of the questions."""
    if len(result.asked) == result.group_size:
        return ""
    return f" (first {len(result.asked)} of {result.group_size})"


def effort(result: GroupScores) -> list[str]:
    """What the answers took, and how many questions the tool did not finish."""
    seconds = _per_question([item.seconds for item in result.used], "{:.2f} s")
    cost = _per_question([item.cost_usd for item in result.used], "${:.4f}")
    lines = [f"Time        {seconds}", f"Cost        {cost}"]
    map_calls = [item.map_calls for item in result.used if item.map_calls is not None]
    if map_calls:
        used = sum(calls > 0 for calls in map_calls)
        lines.append(f"Map used    in {used} of {len(map_calls)} answers")
    unfinished = sum(not item.finished for item in result.used)
    if unfinished:
        lines.append(
            f"Unfinished  {unfinished} of {len(result.used)}, "
            "counted as finding no files"
        )
    return lines


def _per_question(amounts: Sequence[float | None], style: str) -> str:
    """Show an average, or say it is unknown instead of guessing."""
    known = [amount for amount in amounts if amount is not None]
    if len(known) < len(amounts):
        return f"not measured for {len(amounts) - len(known)} of {len(amounts)}"
    return f"{style.format(sum(known) / len(known))} per question"


def _numbers(pull_requests: set[int]) -> str:
    return ", ".join(f"#{number}" for number in sorted(pull_requests))
