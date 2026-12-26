"""Asks Claude through the `claude -p` command, using the developer's own plan.

This is for developing this tool only. For other people there is claude_api.py,
where each user brings their own API key.
"""

import json
import os
import subprocess
from collections.abc import Sequence
from dataclasses import replace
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
_SERVER = "map"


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
        server: Sequence[str] = (),
    ) -> Reply:
        """Let Claude Code explore a folder by itself.

        This is also the baseline in the accuracy test. It can read and search files in
        this folder only, and cannot change or run anything. `server` is the command
        that starts an MCP server. Then it can use the tools of that server too.
        """
        return self._run(
            instructions,
            question,
            shape,
            time_limit,
            folder,
            tools="Read,Grep,Glob",
            server=server,
        )

    def _run(
        self,
        instructions: str,
        question: str,
        shape: dict[str, Any],
        time_limit: float,
        folder: Path,
        tools: str,
        server: Sequence[str] = (),
    ) -> Reply:
        command = [
            find_claude(), "-p",
            "--model", self.name,
            "--json-schema", json.dumps(shape),
            "--append-system-prompt" if tools else "--system-prompt", instructions,
            "--tools", tools,
            # Keep it inside the folder, without settings, memory or saved chats.
            "--restricted",
            "--strict-mcp-config",
            "--no-session-persistence",
            *(_with_server(server) if server else ["--output-format", "json"]),
            # Safe mode would also switch our own server off.
            "--disable-slash-commands" if server else "--safe-mode",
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
            if server:
                _server_calls(_steps(error.stdout or b""))
            raise UnfinishedError(
                f"No answer from Claude after {time_limit:.0f} seconds"
            ) from error
        except OSError as error:
            raise AIError(f"Cannot start Claude Code: {error}") from error
        seconds = perf_counter() - start
        errors = result.stderr.decode(errors="replace")
        if not server:
            return _read_reply(result.stdout.decode(errors="replace"), errors, seconds)
        steps = _steps(result.stdout)
        reply = _read_reply(json.dumps(steps[-1]) if steps else "", errors, seconds)
        return replace(reply, server_calls=_server_calls(steps))


def _with_server(command: Sequence[str]) -> list[str]:
    """Options that add one MCP server, and allow its tools without asking."""
    server = {"command": command[0], "args": list(command[1:])}
    return [
        "--mcp-config", json.dumps({"mcpServers": {_SERVER: server}}),
        "--allowedTools", f"mcp__{_SERVER}",
        # Shows every step, and we need the first one: is the server connected?
        "--output-format", "stream-json", "--verbose",
    ]  # fmt: skip


def _steps(output: bytes) -> list[dict[str, Any]]:
    """Read what Claude Code did, one step per line. The last one is the answer."""
    steps = []
    # Not splitlines(), which also splits at rare signs inside an answer.
    for line in output.decode(errors="replace").split("\n"):
        try:
            step = json.loads(line)
        except ValueError:
            continue  # an empty line, or one that was cut off when the time was up
        if isinstance(step, dict):
            steps.append(step)
    return steps


def _server_calls(steps: Sequence[dict[str, Any]]) -> int:
    """Count how often our server was used, and make sure that it worked.

    Claude Code also answers without the server. Then we would measure Claude Code
    alone and call it something else, so that is an error here.
    """
    servers = [
        server
        for step in steps
        if step.get("subtype") == "init"
        for server in step.get("mcp_servers") or []
    ]
    parts = [
        part
        for step in steps
        if isinstance(message := step.get("message"), dict)
        and isinstance(content := message.get("content"), list)
        for part in content
        if isinstance(part, dict)
    ]
    calls = {
        part.get("id")
        for part in parts
        if part.get("type") == "tool_use"
        and str(part.get("name")).startswith(f"mcp__{_SERVER}__")
    }
    results = {
        part.get("tool_use_id"): bool(part.get("is_error"))
        for part in parts
        if part.get("type") == "tool_result"
    }
    failed = {call for call in calls if results.get(call)}
    answered = {call for call in calls if results.get(call) is False}
    connected = any(
        server.get("name") == _SERVER and server.get("status") == "connected"
        for server in servers
    )
    # A slow server may connect after the first step. An answer proves that it did.
    if not connected and not answered:
        raise AIError(f"Claude Code could not use the MCP server: {servers}")
    if calls and calls == failed:
        raise AIError("Claude Code could not use the MCP server: every call failed")
    return len(calls)


def _environment() -> dict[str, str]:
    """The same settings every time, no matter where our tool was started.

    An API key would be billed instead of the plan, and another address would get
    the code. Inside Claude Code, settings such as the effort level would be passed
    on, and that would change the scores.
    """
    kept = {
        name: value
        for name, value in os.environ.items()
        if name.upper() in _LOGIN
        or not name.upper().startswith(("ANTHROPIC", "CLAUDE", "MAX_THINKING"))
    }
    # A project can contain instructions for Claude. They could name the answer.
    return kept | {
        "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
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
    raise AIError(
        "Claude Code is not installed, so `claude` was not found. Install it, or add "
        "--api to use your own API key, which costs money"
    )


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
