"""Checks how answers and problems from Claude Code are read. Never uses AI."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from find_gaps_quickly.ai import claude_code
from find_gaps_quickly.ai.base import AIError, UnfinishedError
from find_gaps_quickly.ai.claude_code import ClaudeCode, find_claude

SHAPE = {"type": "object", "properties": {"word": {"type": "string"}}}
GOOD = {
    "is_error": False,
    "structured_output": {"word": "blue"},
    "total_cost_usd": 0.01,
    "usage": {
        "input_tokens": 10,
        "cache_creation_input_tokens": 200,
        "cache_read_input_tokens": 3000,
        "output_tokens": 5,
    },
}


@pytest.fixture
def claude(monkeypatch):
    """Pretend to be the `claude` program, and remember how it was started."""
    monkeypatch.setattr(claude_code, "find_claude", lambda: "claude")
    started = {}

    def answer_with(output, error=None):
        def run(command, **options):
            started.update(options, command=command)
            started["folder_was_empty"] = not list(Path(options["cwd"]).iterdir())
            if error:
                raise error
            text = output if isinstance(output, str) else json.dumps(output)
            return subprocess.CompletedProcess(
                command, 0, text.encode(), b"some warning"
            )

        monkeypatch.setattr(claude_code.subprocess, "run", run)
        return started

    return answer_with


def ask():
    return ClaudeCode("some-model").ask("Be short.", "Which colour?", SHAPE, 60)


def test_reads_the_answer_and_what_it_cost(claude):
    claude(GOOD)

    reply = ask()

    assert reply.data == {"word": "blue"}
    assert reply.cost_usd == 0.01
    assert (reply.input_tokens, reply.output_tokens) == (3210, 5)
    assert reply.seconds >= 0


@pytest.mark.parametrize(
    "name",
    [
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_PROFILE",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_EFFORT",
        "MAX_THINKING_TOKENS",
    ],
)
def test_settings_from_outside_are_not_passed_on(claude, monkeypatch, name):
    """They could mean a real bill, another receiver, or different scores."""
    started = claude(GOOD)
    monkeypatch.setenv(name, "1")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "where the login is")

    ask()

    assert name not in started["env"]
    assert started["env"]["CLAUDE_CONFIG_DIR"] == "where the login is"
    assert started["env"]["PATH"] == os.environ["PATH"]


def test_claude_gets_only_the_question(claude):
    started = claude(GOOD)

    ask()

    command = started["command"]
    assert command[command.index("--tools") + 1] == ""
    assert command[command.index("--model") + 1] == "some-model"
    assert {"--safe-mode", "--strict-mcp-config"} <= set(command)
    assert started["input"] == b"Which colour?"
    assert started["folder_was_empty"]
    assert started["timeout"] == 60


@pytest.mark.parametrize("usage", [{}, {"usage": None}, {"usage": []}])
def test_unknown_cost_is_not_zero(claude, usage):
    claude({"structured_output": {"word": "blue"}, **usage})

    reply = ask()

    assert (reply.cost_usd, reply.input_tokens, reply.output_tokens) == (None,) * 3


@pytest.mark.parametrize(
    ("output", "message"),
    [
        # The real text when nobody is logged in, seen on 24 December 2026.
        (
            {"is_error": True, "result": "Not logged in \u00b7 Please run /login"},
            "type /login",
        ),
        ({"is_error": True, "result": "You've hit your limit"}, "hit your limit"),
        ({"is_error": False, "result": "blue"}, "not in the shape"),
        ("", "did not answer: some warning"),
        ("[]", "did not answer"),
    ],
)
def test_problems_are_explained(claude, output, message):
    claude(output)

    with pytest.raises(AIError, match=message):
        ask()


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (subprocess.TimeoutExpired("claude", 60), "after 60 seconds"),
        (PermissionError("blocked"), "Cannot start"),
    ],
)
def test_a_program_that_fails_is_explained(claude, error, message):
    claude(GOOD, error)

    with pytest.raises(AIError, match=message) as problem:
        ask()

    # Running out of time is the only one that means "it was working on it".
    timed_out = isinstance(error, subprocess.TimeoutExpired)
    assert isinstance(problem.value, UnfinishedError) == timed_out


def test_every_letter_reaches_a_real_program(monkeypatch):
    """Starts Python instead of Claude, and lets it repeat what it was given."""
    instructions = 'Line 1\nSay "hi" to 100% ^&| \\'
    question = 'caf\u00e9 \u6570 "x"\nline 2\n'
    repeat = (
        "import json, sys; "
        "given = [sys.argv[1:], sys.stdin.buffer.read().decode()]; "
        "print(json.dumps({'structured_output': {'given': given}}))"
    )
    real_run = subprocess.run

    def run_python(command, **options):
        return real_run([sys.executable, "-c", repeat, *command[1:]], **options)

    monkeypatch.setattr(claude_code, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_code.subprocess, "run", run_python)

    reply = ClaudeCode("some-model").ask(instructions, question, SHAPE, 60)

    options, received = reply.data["given"]
    assert received == question
    assert options[options.index("--system-prompt") + 1] == instructions
    assert options[options.index("--tools") + 1] == ""


def test_broken_letters_do_not_stop_a_question(claude):
    """An AI can ask for half of an emoji, and we repeat its request to it."""
    started = claude(GOOD)

    ClaudeCode("some-model").ask("Be short.", "half \ud83d", SHAPE, 60)

    assert started["input"] == b"half ?"


PROGRAM = "claude.exe" if sys.platform == "win32" else "claude"


def test_finds_the_installed_program(install, tmp_path):
    install(f"tools/{PROGRAM}", path=["empty", "tools"])

    assert Path(find_claude()).samefile(tmp_path / "tools" / PROGRAM)


@pytest.mark.parametrize("path", [["tools"], [".", "tools"], ["", "tools"]])
def test_never_runs_a_program_from_the_current_folder(
    install, tmp_path, monkeypatch, path
):
    """Windows looks there first, so a scanned project could run its own program."""
    install(f"project/{PROGRAM}", f"tools/{PROGRAM}", path=path)
    monkeypatch.chdir(tmp_path / "project")

    assert Path(find_claude()).samefile(tmp_path / "tools" / PROGRAM)


def test_missing_program_is_explained(install, tmp_path, monkeypatch):
    install(f"project/{PROGRAM}", path=["tools"])
    monkeypatch.chdir(tmp_path / "project")

    with pytest.raises(AIError, match="not installed"):
        ask()


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has .cmd files")
def test_a_cmd_file_is_refused_because_it_loses_safety_options(install):
    install("tools/claude.cmd", path=["tools"])

    with pytest.raises(AIError, match="claude.exe"):
        ask()


CONNECTED = {
    "type": "system",
    "subtype": "init",
    "mcp_servers": [{"name": "map", "status": "connected"}],
}


def step(kind, **content):
    return {"type": kind, "message": {"content": [content]}}


def call(number):
    return step("assistant", type="tool_use", id=number, name="mcp__map__search")


def result(number, failed=False):
    return step("user", type="tool_result", tool_use_id=number, is_error=failed)


def ask_with_server(claude, tmp_path, *steps, error=None):
    text = "\n".join(json.dumps(item, ensure_ascii=False) for item in steps)
    started = claude(text + "\n", error)
    reply = ClaudeCode("some-model").ask_about_folder(
        "Find.", "Which?", SHAPE, 60, tmp_path, ("python", "-m", "tool", "mcp")
    )
    return started, reply


def test_a_server_can_be_added(claude, tmp_path):
    started, reply = ask_with_server(
        claude, tmp_path, CONNECTED, call("a"), result("a"), {"message": None}, GOOD
    )

    command = started["command"]
    config = json.loads(command[command.index("--mcp-config") + 1])
    assert config == {
        "mcpServers": {"map": {"command": "python", "args": ["-m", "tool", "mcp"]}}
    }
    assert command[command.index("--allowedTools") + 1] == "mcp__map"
    assert {"--restricted", "--strict-mcp-config"} <= set(command)
    # Safe mode would switch the server off. This is what it blocked for us.
    assert "--safe-mode" not in command
    assert "--disable-slash-commands" in command
    assert started["env"]["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"
    assert (reply.data, reply.server_calls) == ({"word": "blue"}, 1)


def test_not_using_the_server_is_allowed_but_reported(claude, tmp_path):
    assert ask_with_server(claude, tmp_path, CONNECTED, GOOD)[1].server_calls == 0


def test_a_server_that_started_slowly_is_fine(claude, tmp_path):
    waiting = CONNECTED | {"mcp_servers": [{"name": "map", "status": "pending"}]}

    _, reply = ask_with_server(
        claude,
        tmp_path,
        waiting,
        call("a"),
        result("a", True),
        call("b"),
        result("b"),
        GOOD,
    )

    assert reply.server_calls == 2


def test_rare_line_signs_inside_an_answer_do_not_break_it(claude, tmp_path):
    answer = GOOD | {"structured_output": {"word": "blue\u2028sky"}}

    _, reply = ask_with_server(claude, tmp_path, CONNECTED, answer)

    assert reply.data == {"word": "blue\u2028sky"}


@pytest.mark.parametrize(
    "steps",
    [
        [],
        [CONNECTED | {"mcp_servers": []}],
        [CONNECTED | {"mcp_servers": [{"name": "map", "status": "failed"}]}],
        [CONNECTED | {"mcp_servers": [{"name": "other", "status": "connected"}]}],
        [CONNECTED, call("a"), result("a", failed=True)],
        [CONNECTED | {"mcp_servers": [{"name": "map", "status": "pending"}]}],
    ],
)
def test_a_server_that_did_not_work_is_an_error(claude, tmp_path, steps):
    """Claude Code would still answer, and we would score the wrong thing."""
    with pytest.raises(AIError, match="could not use the MCP server"):
        ask_with_server(claude, tmp_path, *steps, GOOD)


def test_time_is_only_up_if_the_server_worked(claude, tmp_path):
    """Running out of time counts as finding nothing. A broken server does not."""

    def run_out(output):
        error = subprocess.TimeoutExpired("claude", 60, output=output)
        with pytest.raises(AIError) as raised:
            ask_with_server(claude, tmp_path, error=error)
        return raised.type

    assert run_out(json.dumps(CONNECTED).encode() + b'\n{"cut') is UnfinishedError
    assert run_out(b"") is AIError
    assert run_out(None) is AIError


def test_the_baseline_can_only_read_and_search_in_its_folder(claude, tmp_path):
    started = claude(GOOD)

    ClaudeCode("some-model").ask_about_folder("Find.", "Which?", SHAPE, 60, tmp_path)

    command = started["command"]
    assert command[command.index("--tools") + 1] == "Read,Grep,Glob"
    assert "--restricted" in command
    assert started["cwd"] == tmp_path
