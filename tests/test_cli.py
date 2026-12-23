"""Checks that the command starts and explains itself."""

import pytest

from find_gaps_quickly.cli import main


def test_help_explains_the_tool(capsys):
    # argparse stops the program after printing help, so we expect SystemExit.
    with pytest.raises(SystemExit) as stopped:
        main(["--help"])

    assert stopped.value.code == 0
    assert "usage: find-gaps-quickly" in capsys.readouterr().out


def test_version_matches_pyproject(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["--version"])

    assert stopped.value.code == 0
    assert capsys.readouterr().out.strip() == "find-gaps-quickly 0.1.0"


def test_no_options_shows_help(capsys):
    assert main([]) == 0
    assert "usage: find-gaps-quickly" in capsys.readouterr().out


def test_unknown_option_is_an_error(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["--not-a-real-option"])

    assert stopped.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err
