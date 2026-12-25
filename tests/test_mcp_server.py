"""Checks the MCP server the way an AI app uses it. Never uses AI."""

import asyncio
import json
import sqlite3
import subprocess
import sys

import pytest
from mcp import Client, StdioServerParameters

from find_gaps_quickly import cli, mcp_server
from find_gaps_quickly.engine import open_map_to_update, update_map
from find_gaps_quickly.evaluation.predict import server_command
from find_gaps_quickly.mcp_server import build_server
from find_gaps_quickly.storage import MapError


@pytest.fixture
def scan(repo, tmp_path):
    def run():
        with open_map_to_update(repo, tmp_path / "map.db") as code_map:
            update_map(repo, code_map)
        return tmp_path / "map.db"

    return run


@pytest.fixture
def ask(repo, scan):
    """Call one tool, and return what the AI would see."""
    server = build_server(repo, scan())

    def call(tool, **arguments):
        async def talk():
            async with Client(server) as client:
                return await client.call_tool(tool, arguments)

        result = asyncio.run(talk())
        [content] = result.content
        return content.text, bool(result.is_error)

    return call


def test_offers_three_tools_that_only_read(repo, scan):
    async def talk():
        async with Client(build_server(repo, scan())) as client:
            return (await client.list_tools()).tools

    tools = asyncio.run(talk())

    assert [tool.name for tool in tools] == ["search", "outline", "connections"]
    assert all(tool.annotations.read_only_hint for tool in tools)
    assert all(tool.description for tool in tools)


def test_search_describes_the_best_files_and_names_weaker_ones(ask, monkeypatch):
    everything, _ = ask("search", feature="total of the cart")
    monkeypatch.setattr(mcp_server, "OUTLINE_LETTERS", 200)
    monkeypatch.setattr(mcp_server, "MORE_FILES", 1)
    short, failed = ask("search", feature="total of the cart")

    assert everything.startswith("shop/cart.py\n  matching words:")
    assert "Weaker" not in everything
    assert not failed
    assert short.startswith("shop/cart.py\n")
    assert "Weaker matches, best first:\n" in short


def test_search_without_a_match_says_so(ask):
    assert ask("search", feature="zebra") == (
        "No file matches these words. Try other words.",
        False,
    )


def test_outline_has_names_but_not_connections(ask):
    text, _ = ask("outline", path="shop/cart.py")

    assert "line 4: class Cart" in text
    assert "used by" not in text


def test_connections_say_where_and_how_sure(ask):
    text, _ = ask("connections", path="shop/cart.py")

    assert text.startswith("shop/cart.py\n  uses:\n")
    assert "  used by:\n" in text
    assert "import on line" in text


@pytest.mark.parametrize("tool", ["outline", "connections"])
def test_paths_can_be_written_in_different_ways(ask, repo, tool):
    expected = ask(tool, path="shop/cart.py")

    for path in ("./shop/cart.py", "shop\\cart.py", str(repo / "shop" / "cart.py")):
        assert ask(tool, path=path) == expected


@pytest.mark.parametrize("path", ["nope.py", "../secret.py", "", "\0", "C:/x.py", "/"])
def test_files_outside_the_map_are_refused(ask, path):
    text, failed = ask("outline", path=path)

    # The server works, so this is an answer and not an error.
    assert not failed
    assert "is not in the map" in text


def test_a_new_scan_is_used_without_a_restart(ask, repo, scan):
    (repo / "zebra.py").write_text("def zebra(): ...", encoding="utf-8")
    assert "zebra.py" not in ask("search", feature="zebra")[0]

    scan()

    assert ask("search", feature="zebra")[0].startswith("zebra.py")


def test_a_lost_map_is_explained_to_the_ai(ask, tmp_path):
    (tmp_path / "map.db").unlink()

    text, failed = ask("search", feature="cart")

    assert failed
    assert "find-gaps-quickly scan" in text


def test_a_project_without_a_map_is_refused_at_the_start(repo, tmp_path):
    with pytest.raises(MapError, match="scan"):
        build_server(repo, tmp_path / "none.db")


def test_many_questions_at_once(repo, scan):
    server = build_server(repo, scan())

    async def talk():
        async with Client(server) as client:
            return await asyncio.gather(
                *(client.call_tool("search", {"feature": "cart"}) for _ in range(20))
            )

    answers = {result.content[0].text for result in asyncio.run(talk())}
    assert len(answers) == 1


def test_works_as_a_separate_program(repo, scan):
    """The real thing: start the command, talk to it, and stop it."""
    program = StdioServerParameters(
        command=sys.executable,
        args=["-m", "find_gaps_quickly", "mcp", str(repo), "--map", str(scan())],
    )

    async def talk():
        async with Client(program) as client:
            return await client.call_tool("search", {"feature": "cart total"})

    assert "shop/cart.py" in asyncio.run(talk()).content[0].text


def test_prints_nothing_but_answers(repo, scan):
    """One stray line on standard output would break the connection."""
    command = [sys.executable, "-m", "find_gaps_quickly", "mcp", str(repo)]
    result = subprocess.run(
        [*command, "--map", str(scan())],
        input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}) + "\n",
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )

    [line] = result.stdout.splitlines()
    assert json.loads(line)["id"] == 1
    assert result.returncode == 0


@pytest.mark.parametrize("python_path", ["", "."])
def test_never_runs_code_from_the_project(repo, scan, monkeypatch, python_path):
    """Python looks for modules in the current folder first, unless told not to."""
    (repo / "tree_sitter.py").write_text("open('ran.txt', 'w')", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", python_path)

    subprocess.run(
        server_command(repo, scan()),
        cwd=repo,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=60,
        check=True,
    )

    assert not (repo / "ran.txt").exists()


def test_a_running_scan_is_explained(ask, tmp_path, monkeypatch):
    monkeypatch.setattr("find_gaps_quickly.storage.BUSY_SECONDS", 0.1)
    scan = sqlite3.connect(tmp_path / "map.db", isolation_level=None)
    scan.execute("BEGIN EXCLUSIVE")

    text, failed = ask("search", feature="cart")
    scan.execute("ROLLBACK")
    scan.close()

    assert failed
    assert "Try again" in text
    assert "find-gaps-quickly scan" not in text  # one is running already
    assert ask("search", feature="cart")[1] is False


def test_missing_package_is_explained(repo, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "mcp.server", None)
    monkeypatch.delitem(sys.modules, "find_gaps_quickly.mcp_server")

    code = cli.main(["mcp", str(repo)])

    assert code == 1
    assert "uv sync --extra mcp" in capsys.readouterr().err
