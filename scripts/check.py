"""Runs every check that must pass before a commit, all at the same time.

uv run python scripts/check.py
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent

# Starting other programs is slow, so the tests that do it run next to the others.
GIT_TESTS = ["tests/test_evaluation.py", "tests/test_downloads.py"]
SERVER_TESTS = "tests/test_mcp_server.py"
API_TESTS = "tests/test_claude_api.py"  # loading the package is slow
SLOW_TESTS = [*GIT_TESTS, SERVER_TESTS, API_TESTS]

CHECKS = {
    "tests": ["pytest", "-q", *(f"--ignore={x}" for x in SLOW_TESTS)],
    "tests with Git": ["pytest", "-q", *GIT_TESTS],
    "tests of the server": ["pytest", "-q", SERVER_TESTS],
    "tests of the API": ["pytest", "-q", API_TESTS],
    "mistakes": ["ruff", "check", "."],
    "formatting": ["ruff", "format", "--check", "."],
    "exact versions": ["uv", "lock", "--check"],
}


def main() -> int:
    running = {
        name: subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
        )
        for name, command in CHECKS.items()
    }
    failed = False
    for name, process in running.items():
        output, _ = process.communicate()
        passed = process.returncode == 0
        failed = failed or not passed
        print(f"{'pass' if passed else 'FAIL'}  {name}")
        if not passed:
            print(output)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
