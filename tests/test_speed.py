"""Checks the speed measurement, not the speed itself. That differs per computer."""

import pytest

from find_gaps_quickly.evaluation.__main__ import main
from find_gaps_quickly.evaluation.features import BenchmarkError
from find_gaps_quickly.evaluation.speed import measure_scan


def files_in(folder):
    return {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}


def test_measures_both_kinds_of_scan_without_touching_the_project(repo, capsys):
    before = files_in(repo)

    assert main(["speed", str(repo), "--runs", "2"]) == 0

    output = capsys.readouterr().out
    assert "Files        4" in output
    assert "First scan" in output
    assert "No changes" in output
    assert "2 of each" in output
    assert files_in(repo) == before


def test_needs_at_least_one_run(repo):
    with pytest.raises(BenchmarkError, match="at least one"):
        measure_scan(repo, runs=0)


def test_a_folder_that_holds_the_temporary_map_is_explained(repo, monkeypatch, capsys):
    monkeypatch.setattr("tempfile.tempdir", str(repo))

    assert main(["speed", str(repo)]) == 1
    assert "cannot be saved inside" in capsys.readouterr().err
