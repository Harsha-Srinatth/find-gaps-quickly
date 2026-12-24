"""Checks the scores against examples worked out by hand."""

import json

import pytest

from find_gaps_quickly.evaluation.__main__ import main
from find_gaps_quickly.evaluation.features import Answer, BenchmarkError
from find_gaps_quickly.evaluation.scoring import (
    Average,
    Prediction,
    average,
    easy_files,
    load_predictions,
    score,
)


def answer(*changed, added=(), number=1):
    return Answer(number, "before", "after", changed, added)


def predict(*files, number=1):
    return Prediction(number, files)


FOUR_FILES = answer("a.py", "b.py", "c.py", "d.py")


def test_example_worked_out_by_hand():
    result = score(FOUR_FILES, predict("a.py", "b.py", "c.py", "x.py", "y.py"))

    assert result.found == ("a.py", "b.py", "c.py")
    assert result.missed == ("d.py",)
    assert result.wrong == ("x.py", "y.py")
    assert result.recall == 3 / 4
    assert result.precision == 3 / 5


@pytest.mark.parametrize(
    ("files", "recall", "precision"),
    [
        (("a.py", "b.py", "c.py", "d.py"), 1, 1),
        (("x.py",), 0, 0),
        ((), 0, 0),
        (("a.py",), 0.25, 1),
        (("a.py", "a.py", "a.py"), 0.25, 1),
        ((r".\a.py", "./b.py"), 0.5, 1),
        (("A.py",), 0, 0),
    ],
)
def test_simple_cases(files, recall, precision):
    result = score(FOUR_FILES, predict(*files))

    assert (result.recall, result.precision) == (recall, precision)


def test_windows_folders_are_understood():
    result = score(answer("shop/cart.py"), predict(r"shop\cart.py"))

    assert result.found == ("shop/cart.py",)


def test_some_files_are_neither_right_nor_wrong():
    real = answer("a.py", "test_a.py", "page.tsx", added=("new.py",))

    result = score(
        real, predict("a.py", "test_a.py", "test_b.py", "page.tsx", "x.md", "new.py")
    )

    assert (result.found, result.missed, result.wrong) == (("a.py",), (), ())


def test_left_out_files_do_not_count_for_or_against():
    real = answer("a.py", "version.py")

    assert score(real, predict("version.py"), ["version.py"]).precision == 0
    assert score(real, predict("a.py"), ["version.py"]).recall == 1
    assert score(answer("version.py"), predict("a.py"), ["version.py"]) is None


def test_each_feature_counts_equally():
    # By hand: recall (3/4 + 1/2) / 2 = 0.625, precision (3/5 + 1/1) / 2 = 0.8.
    # Adding up all files first would give 4/6 for both, which is not what we want.
    big = score(FOUR_FILES, predict("a.py", "b.py", "c.py", "x.py", "y.py"))
    small = score(answer("a.py", "b.py"), predict("a.py"))

    assert average([big, small]) == Average(2, pytest.approx(0.625), pytest.approx(0.8))
    with pytest.raises(BenchmarkError):
        average([])


def test_easy_files_were_changed_by_at_least_half_of_the_features():
    answers = [
        answer("version.py", "half.py", "a.py"),
        answer("version.py", "half.py", "b.py"),
        answer("version.py", "c.py"),
        answer("d.py"),
    ]

    assert easy_files(answers) == ("half.py", "version.py")


@pytest.fixture
def exam(tmp_path):
    """Two practice questions and one final one, saved with their answers."""
    groups = {1: "practice", 2: "practice", 3: "final"}
    changed = {
        1: ["a.py", "b.py", "c.py", "version.py"],
        2: ["d.py", "version.py"],
        3: ["secret.py", "other.py"],
    }
    questions = [
        {"pull_request": n, "group": g, "title": f"Title {n}", "description": "x"}
        for n, g in groups.items()
    ]
    answers = [
        {"pull_request": n, "commit_before": "", "commit": "", "changed": c}
        | {"added": []}
        for n, c in changed.items()
    ]
    path = tmp_path / "exam.json"
    path.write_text(json.dumps({"repository": "a/b", "questions": questions}))
    (tmp_path / "exam-answers.json").write_text(json.dumps({"answers": answers}))
    return path


@pytest.fixture
def predictions(tmp_path):
    def write_predictions(files, **values):
        items = [{"pull_request": n, "files": f, **values} for n, f in files.items()]
        path = tmp_path / "predictions.json"
        path.write_text(json.dumps({"tool": "guess", "predictions": items}))
        return path

    return write_predictions


def test_command_shows_scores_worked_out_by_hand(exam, predictions, capsys):
    # Question 1: 2 of 4 found, 2 of 4 right. Question 2: 2 of 2 found, 2 of 2 right.
    # Average 75% and 75%. In total, 4 of 6 files found and 4 of 6 right.
    # Without version.py: recall 1/3 and 1/1, precision 1/3 and 1/1, average 67%.
    guess = {1: ["a.py", "version.py", "x.py", "y.py"], 2: ["d.py", "version.py"]}

    path = predictions(guess, seconds=2, cost_usd=0.5)
    assert main(["score", str(exam), str(path)]) == 0

    text = capsys.readouterr().out
    assert "Questions   2 practice" in text
    assert "Recall      75%  (4 of 6 files found)" in text
    assert "Precision   75%  (4 of 6 predicted files were right)" in text
    assert "change (version.py):\nRecall      67%\nPrecision   67%" in text
    assert "Time        2.00 s per question" in text
    assert "Cost        $0.5000 per question" in text
    assert "#1 Title 1\n  recall 50%, precision 50%\n  found   a.py" in text
    assert "missed  b.py" in text


def test_final_questions_only_show_totals(exam, predictions, capsys):
    path = predictions({3: ["secret.py"]})

    assert main(["score", str(exam), str(path), "--final"]) == 0

    text = capsys.readouterr().out
    assert "Recall      50%  (1 of 2 files found)" in text
    for hidden in ("secret.py", "other.py", "Title 3"):
        assert hidden not in text


def test_unknown_time_and_cost_are_not_shown_as_zero(exam, predictions, capsys):
    main(["score", str(exam), str(predictions({1: [], 2: []}))])

    text = capsys.readouterr().out
    assert "Time        not measured for 2 of 2" in text
    assert "Cost        not measured for 2 of 2" in text


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({1: ["a.py"]}, "No prediction for #2"),
        ({1: [], 2: [], 9: []}, "There is no question #9"),
        ({1: "a.py", 2: []}, "must be a list of paths"),
        ({1: [5], 2: []}, "must be a list of paths"),
    ],
)
def test_incomplete_predictions_are_refused(exam, predictions, capsys, files, message):
    assert main(["score", str(exam), str(predictions(files))]) == 1
    assert message in capsys.readouterr().err


@pytest.mark.parametrize("amount", [-1, True, "2", float("inf"), float("nan")])
def test_impossible_time_or_cost_is_refused(predictions, amount):
    with pytest.raises(BenchmarkError):
        load_predictions(predictions({1: []}, seconds=amount))


def test_answering_twice_is_refused(tmp_path):
    item = {"pull_request": 1, "files": []}
    path = tmp_path / "twice.json"
    path.write_text(json.dumps({"tool": "x", "predictions": [item, item]}))

    with pytest.raises(BenchmarkError, match="twice"):
        load_predictions(path)
