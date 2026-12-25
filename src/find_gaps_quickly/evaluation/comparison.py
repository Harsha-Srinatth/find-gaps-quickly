"""Puts the scores of several tools side by side. Good or bad, it shows them all."""

from collections.abc import Callable, Mapping, Sequence

from find_gaps_quickly.evaluation.features import (
    Answer,
    BenchmarkError,
    Group,
    Question,
)
from find_gaps_quickly.evaluation.score_report import (
    GroupScores,
    effort,
    part_of_group,
    score_group,
)
from find_gaps_quickly.evaluation.scoring import Prediction, Score, average

# What a reader must know before trusting the numbers.
_CONDITIONS = (
    "The time to make the map is not included.",
    "Claude Code alone could read and search files, but not run commands.",
    "Costs are estimates.",
)


def comparison_report(
    group: Group,
    questions: Sequence[Question],
    answers: Mapping[int, Answer],
    tools: Sequence[tuple[str, Mapping[int, Prediction]]],
    first: int | None = None,
) -> str:
    """Compare every tool with the last one, which should be the baseline."""
    names = [name for name, _ in tools]
    if len(set(names)) != len(names):
        raise BenchmarkError("Two files have the same tool name")
    results = [
        (name, score_group(group, questions, answers, predictions, first))
        for name, predictions in tools
    ]
    count = len(results[0][1].scores)
    lines = [f"Questions   {count} {group}{part_of_group(results[0][1])}"]
    for name, result in results:
        total = average(result.scores)
        lines += [
            "",
            name,
            f"  Recall      {total.recall:.0%}",
            f"  Precision   {total.precision:.0%}",
        ]
        if result.easy and result.without_easy:
            rest = average(result.without_easy)
            lines.append(
                f"  Without easy files: recall {rest.recall:.0%}, "
                f"precision {rest.precision:.0%}"
            )
        lines += [f"  {line}" for line in effort(result)]

    if len(results) > 1:
        baseline_name, baseline = results[-1]
        lines += ["", f"Number of questions, compared with {baseline_name}:"]
        for name, result in results[:-1]:
            recall = _better_or_worse(result, baseline, lambda item: item.recall)
            precision = _better_or_worse(result, baseline, lambda item: item.precision)
            lines += [name, f"  recall: {recall}", f"  precision: {precision}"]
    lines += [
        "",
        *_CONDITIONS,
        f"{count} questions show a direction. They do not prove which tool is better.",
    ]
    return "\n".join(lines)


def _better_or_worse(
    result: GroupScores, baseline: GroupScores, measure: Callable[[Score], float]
) -> str:
    """One big win can hide many small losses in an average, so count them."""
    pairs = [
        (measure(ours), measure(theirs))
        for ours, theirs in zip(result.scores, baseline.scores, strict=True)
    ]
    better = sum(ours > theirs for ours, theirs in pairs)
    worse = sum(ours < theirs for ours, theirs in pairs)
    return f"better {better}, worse {worse}, same {len(pairs) - better - worse}"
