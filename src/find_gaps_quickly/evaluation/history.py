"""Reads old versions of a project from Git. The only file that runs Git."""

import os
import shutil
import subprocess
from pathlib import Path

from find_gaps_quickly.evaluation.features import Answer, BenchmarkError
from find_gaps_quickly.programs import programs_on_path


class History:
    """A copy of a project's history, kept apart from the code we test on."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    @classmethod
    def download(cls, address: str, folder: Path) -> "History":
        """Copy the history once. File contents are fetched later, when needed."""
        if not folder.exists():
            part = _empty_part(folder)
            _git(
                "clone", "--quiet", "--bare", "--single-branch", "--filter=blob:none",
                "--", address, str(part),
            )  # fmt: skip
            part.rename(folder)
        return cls(folder)

    def find_answers(self, pull_requests: list[int]) -> list[Answer]:
        """Find the commit that added each feature, and what it changed."""
        # GitHub ends the title of a merged feature with its number: "... (#123)".
        log = self._run("log", "--first-parent", "--format=%H%x09%P%x09%s")
        commits: dict[int, list[tuple[str, str]]] = {n: [] for n in pull_requests}
        for line in log.splitlines():
            commit, parents, title = line.split("\t", 2)
            for number in pull_requests:
                if title.rstrip().endswith(f"(#{number})"):
                    commits[number].append((commit, parents))

        answers = []
        for number, found in commits.items():
            if len(found) != 1:
                raise BenchmarkError(
                    f"Expected one commit for #{number}, found {len(found)}"
                )
            commit, parents = found[0]
            if not parents:
                raise BenchmarkError(f"There is no code from before #{number}")
            before = parents.split()[0]
            changed, added = self._changes(before, commit)
            answers.append(Answer(number, before, commit, changed, added))
        return answers

    def _changes(
        self, before: str, after: str
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """List files that changed, then files that are new.

        A renamed file counts as one removed file and one new file.
        """
        output = self._run(
            "diff-tree", "-r", "-z", "--no-renames", "--name-status", before, after
        )
        parts = output.split("\0")
        pairs = list(zip(parts[0::2], parts[1::2], strict=False))
        changed = tuple(sorted(path for status, path in pairs if status != "A"))
        added = tuple(sorted(path for status, path in pairs if status == "A"))
        return changed, added

    def save_code(self, commit: str, folder: Path) -> None:
        """Save the project as it was at one commit, without any Git history.

        Line endings stay the same on every computer, so test results do too.
        """
        if folder.exists():
            return
        part = _empty_part(folder)
        part.mkdir(parents=True)
        # Git keeps a list of saved files. Give each folder its own, outside it.
        index = folder.with_name(f"{folder.name}.index")
        index.unlink(missing_ok=True)
        try:
            self._run(
                "-c", "core.autocrlf=false", "-c", "core.eol=lf",
                "-c", "core.longpaths=true",
                f"--work-tree={part}", "read-tree", "--reset", "-u", commit,
                index=index,
            )  # fmt: skip
        finally:
            index.unlink(missing_ok=True)
        part.rename(folder)

    def _run(self, *arguments: str, index: Path | None = None) -> str:
        return _git(f"--git-dir={self._folder}", *arguments, index=index)


def _empty_part(folder: Path) -> Path:
    """Work in a ".part" folder first, so a stopped download never looks complete."""
    part = folder.with_name(f"{folder.name}.part")
    if part.exists():
        shutil.rmtree(part)
    part.parent.mkdir(parents=True, exist_ok=True)
    return part


def _git(*arguments: str, index: Path | None = None) -> str:
    program = next(programs_on_path("git"), None)
    if program is None:
        raise BenchmarkError("Git is not installed")
    # Never stop to ask for a password: these projects are public.
    environment = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    if index is not None:
        environment["GIT_INDEX_FILE"] = str(index)
    result = subprocess.run(
        [program, *arguments],
        capture_output=True,
        encoding="utf-8",
        errors="surrogateescape",
        env=environment,
        check=False,
    )
    if result.returncode != 0:
        raise BenchmarkError(f"Git failed: {result.stderr.strip()}")
    return result.stdout
