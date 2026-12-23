"""Turns scores into text. The calculations are in scoring.py."""

from collections.abc import Mapping, Sequence

from find_gaps_quickly.evaluation.features import (
    Answer,
    BenchmarkError,
    Group,
    Question,
)
from find_gaps_quickly.evaluation.scoring import (
    Prediction,
    average,
    easy_files,
    score,
)


def score_report(
    tool: str,
    group: Group,
    questions: Sequence[Question],
    answers: Mapping[int, Answer],
    predictions: Mapping[int, Prediction],
) -> str:
    """Score one group of questions.

    Final questions only get totals. Seeing which files were missed would
    let us tune the tool to them.
    """
    unknown = predictions.keys() - {question.pull_request for question in questions}
    if unknown:
        raise BenchmarkError(f"There is no question {_numbers(unknown)}")
    asked = [question for question in questions if question.group is group]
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
    scores = [item for pair in pairs if (item := score(*pair))]
    harder = [item for pair in pairs if (item := score(*pair, leave_out=easy))]
    total = average(scores)
    found = sum(len(item.found) for item in scores)
    wrong = sum(len(item.wrong) for item in scores)
    to_find = found + sum(len(item.missed) for item in scores)

    lines = [
        f"Tool        {tool}",
        f"Questions   {total.features} {group}",
        f"Recall      {total.recall:.0%}  ({found} of {to_find} files found)",
        f"Precision   {total.precision:.0%}  "
        f"({found} of {found + wrong} predicted files were right)",
    ]
    if easy and harder:
        rest = average(harder)
        lines += [
            "",
            f"Without files that most features change ({', '.join(easy)}):",
            f"Recall      {rest.recall:.0%}",
            f"Precision   {rest.precision:.0%}",
        ]
    used = [prediction for _, prediction in pairs]
    lines += [
        "",
        f"Time        {_per_question([item.seconds for item in used], '{:.1f} s')}",
        f"Cost        {_per_question([item.cost_usd for item in used], '${:.4f}')}",
    ]
    if group is Group.PRACTICE:
        titles = {question.pull_request: question.title for question in asked}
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


def _per_question(amounts: Sequence[float | None], style: str) -> str:
    """Show an average, or say it is unknown instead of guessing."""
    known = [amount for amount in amounts if amount is not None]
    if len(known) < len(amounts):
        return f"not measured for {len(amounts) - len(known)} of {len(amounts)}"
    return f"{style.format(sum(known) / len(known))} per question"


def _numbers(pull_requests: set[int]) -> str:
    return ", ".join(f"#{number}" for number in sorted(pull_requests))
