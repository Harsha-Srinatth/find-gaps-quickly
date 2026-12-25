"""Asks Claude through the `claude -p` command, using the developer's own plan.

This is for developing this tool only. Before release, each user brings their
own API key, and that will be another file next to this one.
"""

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any

from find_gaps_quickly.ai.base import AIError, Reply, UnfinishedError
from find_gaps_quickly.programs import find_program, programs_on_path

# Where Claude Code keeps the login of the plan. These settings must stay.
_LOGIN = {
    "CLAUDE_CONFIG_DIR",
    "CLAUDE_SECURESTORAGE_CONFIG_DIR",
    "CLAUDE_CODE_OAUTH_TOKEN",
}


class ClaudeCode:
    provider = "Anthropic, through Claude Code"

    def __init__(self, model: str) -> None:
        self.name = model

    def ask(
        self,
        instructions: str,
        question: str,
        shape: dict[str, Any],
        time_limit: float,
    ) -> Reply:
        # An empty folder, so it cannot pick up anything from the current one.
        with TemporaryDirectory() as empty:
            return self._run(
                instructions, question, shape, time_limit, Path(empty), tools=""
            )

    def ask_about_folder(
        self,
        instructions: str,
        question: str,
        shape: dict[str, Any],
        time_limit: float,
        folder: Path,
    ) -> Reply:
        """Let Claude Code explore a folder by itself, without our map.

        This is the baseline in the accuracy test. It can read and search files in
        this folder only, and cannot change or run anything.
        """
        return self._run(
            instructions, question, shape, time_limit, folder, tools="Read,Grep,Glob"
        )

    def _run(
        self,
        instructions: str,
        question: str,
        shape: dict[str, Any],
        time_limit: float,
        folder: Path,
        tools: str,
    ) -> Reply:
        command = [
            find_claude(), "-p",
            "--model", self.name,
            "--output-format", "json",
            "--json-schema", json.dumps(shape),
            "--append-system-prompt" if tools else "--system-prompt", instructions,
            "--tools", tools,
            # Keep it inside the folder, without settings, memory or saved chats.
            "--restricted",
            "--strict-mcp-config",
            "--safe-mode",
            "--no-session-persistence",
        ]  # fmt: skip
        start = perf_counter()
        try:
            result = subprocess.run(
                command,
                # As bytes, because Windows changes the line endings of text.
                # An AI can write half an emoji, which cannot be sent back to it.
                input=question.encode(errors="replace"),
                capture_output=True,
                cwd=folder,
                env=_environment(),
                timeout=time_limit,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise UnfinishedError(
                f"No answer from Claude after {time_limit:.0f} seconds"
            ) from error
        except OSError as error:
            raise AIError(f"Cannot start Claude Code: {error}") from error
        seconds = perf_counter() - start
        return _read_reply(
            result.stdout.decode(errors="replace"),
            result.stderr.decode(errors="replace"),
            seconds,
        )


def _environment() -> dict[str, str]:
    """The same settings every time, no matter where our tool was started.

    An API key would be billed instead of the plan, and another address would get
    the code. Inside Claude Code, settings such as the effort level would be passed
    on, and that would change the scores.
    """
    return {
        name: value
        for name, value in os.environ.items()
        if name.upper() in _LOGIN
        or not name.upper().startswith(("ANTHROPIC", "CLAUDE", "MAX_THINKING"))
    }


def find_claude() -> str:
    """Return the full path of the installed `claude` program."""
    program = find_program("claude")
    if program:
        return program
    # With a .cmd file, the options that keep Claude away from files could be lost.
    for unsafe in programs_on_path("claude"):
        raise AIError(
            f"{unsafe} cannot be used safely. Install the version of Claude Code "
            "that has claude.exe"
        )
    raise AIError("Claude Code is not installed, so `claude` was not found")


def _read_reply(output: str, errors: str, seconds: float) -> Reply:
    try:
        answer = json.loads(output)
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        said = (errors or output).strip() or "it said nothing"
        raise AIError(f"Claude Code did not answer: {said}")
    if answer.get("is_error"):
        problem = str(answer.get("result") or answer.get("subtype"))
        if "/login" in problem:
            problem += ". Open a terminal, run `claude`, then type /login"
        raise AIError(f"Claude Code reported a problem: {problem}")
    data = answer.get("structured_output")
    if not isinstance(data, dict):
        raise AIError("Claude answered, but not in the shape we asked for")
    usage = answer.get("usage")
    if not isinstance(usage, dict):
        usage = {}  # the answer is still good, only its size is unknown
    return Reply(
        data=data,
        seconds=seconds,
        cost_usd=answer.get("total_cost_usd"),
        input_tokens=_all_input(usage),
        output_tokens=usage.get("output_tokens"),
    )


def _all_input(usage: dict[str, Any]) -> int | None:
    """Text that was sent before is counted apart, but it was still sent."""
    names = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    counts = [usage[name] for name in names if usage.get(name) is not None]
    return sum(counts) if counts else None
