"""Checks the API adapter with the real package and a pretend API on this computer.

Nothing is sent to Anthropic, so these tests are free and need no key.
"""

import gc
import importlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from find_gaps_quickly.ai import claude_api
from find_gaps_quickly.ai.base import AIError, UnfinishedError
from find_gaps_quickly.ai.claude_api import MAX_REQUESTS, ClaudeAPI
from find_gaps_quickly.ai.folder_tools import FOLDER_TOOLS

SHAPE = {"type": "object", "properties": {"word": {"type": "string"}}}
MODEL = "claude-opus-5-6"
KEY = "sk-secret-test-key"
MILLION = 1_000_000
THINKING = {"type": "thinking", "thinking": "", "signature": "signed-by-claude"}


def text(words):
    return {"type": "text", "text": words}


def call(number, name, **inputs):
    return {"type": "tool_use", "id": f"call-{number}", "name": name, "input": inputs}


def message(*parts, stop="end_turn", usage=(10, 0, 0, 5), model=MODEL):
    """One answer, as the list of events that the real API sends."""
    new, saved, reused, written = usage
    start = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {
            "input_tokens": new,
            "cache_creation_input_tokens": saved,
            "cache_read_input_tokens": reused,
            "output_tokens": 1,
        },
    }
    events = [{"type": "message_start", "message": start}]
    for index, part in enumerate(parts):
        if part["type"] == "text":
            empty = part | {"text": ""}
            piece = {"type": "text_delta", "text": part["text"]}
        elif part["type"] == "tool_use":
            empty = part | {"input": {}}
            piece = {
                "type": "input_json_delta",
                "partial_json": json.dumps(part["input"]),
            }
        else:
            empty = part | {"signature": ""}
            piece = {"type": "signature_delta", "signature": part["signature"]}
        events += [
            {"type": "content_block_start", "index": index, "content_block": empty},
            {"type": "content_block_delta", "index": index, "delta": piece},
            {"type": "content_block_stop", "index": index},
        ]
    end = {"stop_reason": stop, "stop_sequence": None}
    return [
        *events,
        {"type": "message_delta", "delta": end, "usage": {"output_tokens": written}},
        {"type": "message_stop"},
    ]


def refused(status, kind, words):
    return status, {"type": "error", "error": {"type": kind, "message": words}}


class PretendAPI:
    """Gives the prepared answers, one per request. The last one is repeated."""

    def __init__(self):
        self.answers = []
        self.requests = []
        self.headers = []
        self.pause = 0  # seconds between two events
        self.hung_up = threading.Event()
        self.silent = 0  # seconds before it says anything
        self.wait = "0"  # what a busy API says: try again after these seconds


@pytest.fixture
def api(monkeypatch):
    pretend = PretendAPI()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers["Content-Length"])
            pretend.requests.append(json.loads(self.rfile.read(size)))
            pretend.headers.append((self.path, dict(self.headers)))
            number = min(len(pretend.requests), len(pretend.answers)) - 1
            answer = pretend.answers[number]
            time.sleep(pretend.silent)
            if answer is None:
                return  # hangs up without a word
            if isinstance(answer, tuple):
                status, body = answer
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("retry-after", pretend.wait)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            if isinstance(answer, bytes):
                self.wfile.write(answer)
                return
            try:
                for event in answer:
                    data = json.dumps(event)
                    self.wfile.write(
                        f"event: {event['type']}\ndata: {data}\n\n".encode()
                    )
                    self.wfile.flush()
                    time.sleep(pretend.pause)
            except OSError:
                pretend.hung_up.set()  # we stopped listening

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(claude_api, "_ADDRESS", address)
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    yield pretend
    server.shutdown()
    server.server_close()


@pytest.fixture
def folder(tmp_path):
    project = tmp_path / "project"
    (project / "shop").mkdir(parents=True)
    (project / "shop" / "cart.py").write_text("class Cart:\n    total = 0\n")
    (project / "app.py").write_text("import shop.cart\n")
    (tmp_path / "secret.py").write_text("PASSWORD = 'private'\n")
    return project


def ask(time_limit=30):
    return ClaudeAPI(MODEL).ask("Be short.", "Which colour?", SHAPE, time_limit)


def explore(folder, time_limit=30):
    return ClaudeAPI(MODEL).ask_about_folder(
        "Look around.", "Which class?", SHAPE, time_limit, folder
    )


def test_one_question(api):
    usage = (MILLION, MILLION, MILLION, MILLION)
    api.answers = [message(THINKING, text('{"word": "blue"}'), usage=usage)]

    reply = ask()

    assert reply.data == {"word": "blue"}
    assert reply.cost_usd == pytest.approx(4 + 5 + 0.20 + 20)
    assert (reply.input_tokens, reply.output_tokens) == (3 * MILLION, MILLION)
    assert reply.seconds > 0
    [request] = api.requests
    assert request["model"] == MODEL
    assert request["system"] == "Be short."
    assert request["messages"] == [{"role": "user", "content": "Which colour?"}]
    assert request["output_config"] == {
        "format": {"type": "json_schema", "schema": SHAPE}
    }
    assert "tools" not in request


def test_claude_looks_around_with_our_tools(api, folder):
    first = [
        THINKING,
        text("I look."),
        call(1, "search", text="CLASS", path=""),
        call(2, "read_file", path="shop/cart.py", first_line=2),
        call(3, "read_file", path="../secret.py", first_line=1),
    ]
    api.answers = [
        message(*first, stop="tool_use", usage=(100, 1000, 0, 50)),
        message(text('{"word": "Cart"}'), usage=(10, 200, 1000, 20)),
    ]

    reply = explore(folder)

    assert reply.data == {"word": "Cart"}
    # Both requests are paid for, each kind of token at its own price.
    dollars = (110 * 4 + 1200 * 5 + 1000 * 0.20 + 70 * 20) / MILLION
    assert reply.cost_usd == pytest.approx(dollars)
    assert (reply.input_tokens, reply.output_tokens) == (2310, 70)

    before, after = api.requests
    assert before["tools"] == FOLDER_TOOLS
    assert before["cache_control"] == {"type": "ephemeral"}
    assert after["messages"][: len(before["messages"])] == before["messages"]
    # Claude's own steps go back unchanged. Otherwise the real API refuses them.
    assert after["messages"][1] == {"role": "assistant", "content": first}
    results = after["messages"][2]["content"]
    assert [(r["tool_use_id"], r["is_error"]) for r in results] == [
        ("call-1", False),
        ("call-2", False),
        ("call-3", True),
    ]
    assert results[0]["content"] == "shop/cart.py:1: class Cart:"
    assert results[1]["content"] == "2:     total = 0"
    assert "private" not in json.dumps(after)


def test_the_number_of_requests_has_a_limit(api, folder):
    """Otherwise one question could cost any amount."""
    again = message(
        call(1, "find_files", text=""), stop="tool_use", usage=(MILLION, 0, 0, 0)
    )
    api.answers = [again]

    model = ClaudeAPI(MODEL)
    with pytest.raises(UnfinishedError, match=f"after {MAX_REQUESTS} requests"):
        model.ask_about_folder("Look.", "Which class?", SHAPE, 30, folder)

    assert len(api.requests) == MAX_REQUESTS
    assert model.spent() == f"This cost about ${4 * MAX_REQUESTS:.2f}."
    said = [
        message["content"][0]["content"]
        for message in api.requests[-1]["messages"]
        if message["role"] == "user" and isinstance(message["content"], list)
    ]
    # It is told to answer while it still can.
    assert said[0] == "app.py\nshop/cart.py"
    assert "Give your answer now" in said[-1]
    assert sum("Give your answer now" in result for result in said) == 3


@pytest.mark.parametrize("kind", ["words", "signs of life"])
def test_stops_when_the_time_is_up(api, kind):
    """Also while Claude is thinking. Then only empty signs of life arrive."""
    first, *rest = message(*[text("slow")] * 30, usage=(MILLION, 0, 0, 0))
    api.answers = [[first, *(rest if kind == "words" else [{"type": "ping"}] * 90)]]
    api.pause = 0.1
    model = ClaudeAPI(MODEL)
    importlib.import_module("anthropic")  # slow, and must not be measured

    start = time.perf_counter()
    with pytest.raises(UnfinishedError, match="after 1 seconds"):
        model.ask("Be short.", "Which colour?", SHAPE, 1)

    assert time.perf_counter() - start < 3
    # What Claude had read by then must be paid for.
    assert model.spent() == (
        "This cost about $4.00. A request was stopped halfway, so it can be more."
    )


def test_a_silent_api_is_not_asked_twice(api):
    """It may be working on the first request, and that costs money."""
    api.answers = [[]]
    api.silent = 3
    model = ClaudeAPI(MODEL)

    with pytest.raises(UnfinishedError):
        model.ask("Be short.", "Which colour?", SHAPE, 1)

    assert len(api.requests) == 1
    assert "We do not know what it cost" in model.spent()


def test_a_request_that_went_silent_is_not_sent_again(api, monkeypatch):
    """There is time left, but we could pay twice for the same request."""
    monkeypatch.setattr(claude_api, "_SILENCE_SECONDS", 0.5)
    api.answers = [[]]
    api.silent = 2
    model = ClaudeAPI(MODEL)

    with pytest.raises(AIError, match="did not answer in time"):
        model.ask("Be short.", "Which colour?", SHAPE, 30)

    assert len(api.requests) == 1
    assert "We do not know what it cost" in model.spent()


def test_a_request_without_any_reply_is_not_sent_again(api):
    api.answers = [None]
    model = ClaudeAPI(MODEL)

    with pytest.raises(AIError, match="Cannot reach"):
        model.ask("Be short.", "Which colour?", SHAPE, 30)

    assert len(api.requests) == 1
    assert "We do not know what it cost" in model.spent()


def test_the_connection_is_closed_when_the_time_is_up(api):
    """Otherwise Claude goes on writing, and we go on paying."""
    api.answers = [[message(text("x"))[0], *[{"type": "ping"}] * 100]]
    api.pause = 0.1

    with pytest.raises(UnfinishedError):
        ask(time_limit=1)

    assert api.hung_up.wait(3)


def test_ctrl_c_at_the_last_moment_does_not_lose_the_cost(api, monkeypatch):
    api.answers = [message(text("{}"), usage=(MILLION, 0, 0, 0))]
    model = ClaudeAPI(MODEL)
    join = threading.Thread.join

    def join_then_ctrl_c(thread, timeout=None):
        join(thread, 20)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "join", join_then_ctrl_c)
        with pytest.raises(KeyboardInterrupt):
            model.ask("Be short.", "Which colour?", SHAPE, 30)

    assert model.spent() == "This cost about $4.00."


def test_a_busy_api_is_asked_again(api):
    busy = refused(529, "overloaded_error", "busy")
    api.answers = [busy, busy, message(text('{"word": "blue"}'))]

    assert ask().data == {"word": "blue"}
    assert len(api.requests) == 3


@pytest.mark.parametrize(
    ("wait", "time_limit", "problem"),
    [("3", 2, UnfinishedError), ("65", 2000, AIError)],
)
def test_never_waits_too_long_for_a_busy_api(api, wait, time_limit, problem):
    api.answers = [refused(429, "rate_limit_error", "slow down")]
    api.wait = wait

    start = time.perf_counter()
    with pytest.raises(problem):
        ask(time_limit)

    assert time.perf_counter() - start < 3
    assert len(api.requests) == 1


@pytest.mark.parametrize(
    "answer",
    [
        b"",
        b"<html>Log in to the hotel</html>",
        b'data: {"type": "ping"}\n\n',
        b'event: message_start\ndata: {"type": "message_start"}\n\n',
    ],
)
def test_a_good_reply_without_an_answer(api, answer):
    api.answers = [answer]

    with pytest.raises(AIError, match="cannot read"):
        ask()


def test_a_connection_that_closes_too_early(api):
    api.answers = [message(text('{"word": "blue"}'))[:-2]]

    with pytest.raises(AIError, match="closed before the answer was complete"):
        ask()


@pytest.mark.filterwarnings("error")
@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ALL_PROXY", "strange://user:secret@127.0.0.1:1"),
        ("HTTPS_PROXY", "http://user:secret@127.0.0.1:port"),
    ],
)
def test_bad_proxy_settings_are_explained(api, monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(AIError, match="proxy and certificate settings") as problem:
        ask()

    assert "secret" not in str(problem.value)
    assert api.requests == []
    del problem
    gc.collect()  # a client that is only half made would show a long error here


def test_no_request_is_sent_without_time_left(api):
    api.answers = [message(text("{}"))]

    with pytest.raises(UnfinishedError):
        ask(time_limit=0)

    assert api.requests == []


@pytest.mark.parametrize(
    ("stop", "reason"),
    [
        ("max_tokens", "too long"),
        ("refusal", "refused"),
        ("model_context_window_exceeded", "remember"),
        ("schema_enforcement_failed", "shape"),
        ("something_new", "something_new"),
    ],
)
def test_an_early_stop_is_never_read_as_an_answer(api, folder, stop, reason):
    """Not even if the text looks complete, and its tool calls are not run."""
    api.answers = [
        message(text('{"word": "blue"}'), call(1, "find_files", text=""), stop=stop)
    ]

    model = ClaudeAPI(MODEL)
    with pytest.raises(AIError, match=reason):
        model.ask_about_folder("Look.", "Which class?", SHAPE, 30, folder)

    assert model.spent() == "This cost about $0.00."
    assert len(api.requests) == 1


@pytest.mark.parametrize("parts", [[], [text("blue")], [text("[1]")]])
def test_an_answer_in_a_wrong_shape(api, parts):
    api.answers = [message(*parts)]

    with pytest.raises(AIError, match="not in the shape"):
        ask()


@pytest.mark.parametrize(
    ("answer", "reason", "tries"),
    [
        (refused(401, "authentication_error", "bad"), "did not accept the key", 1),
        (refused(404, "not_found_error", "model: x"), "name, such as claude-", 1),
        (refused(429, "rate_limit_error", "slow down"), "reached a limit", 3),
        (refused(400, "invalid_request_error", "No credit."), "request: No credit", 1),
        (refused(529, "overloaded_error", "busy"), "too busy", 3),
    ],
)
def test_problems_are_explained(api, answer, reason, tries):
    api.answers = [answer]
    model = ClaudeAPI(MODEL)

    with pytest.raises(AIError) as problem:
        model.ask("Be short.", "Which colour?", SHAPE, 30)

    assert reason in str(problem.value)
    assert KEY not in str(problem.value)
    assert len(api.requests) == tries
    assert model.spent() == "No cost was counted."


def test_a_problem_halfway_says_what_was_spent(api, folder):
    calls = message(
        call(1, "find_files", text=""), stop="tool_use", usage=(MILLION, 0, 0, 0)
    )
    broken = [
        *message(text("half"), usage=(MILLION, 0, 0, 0))[:3],
        {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}},
    ]
    api.answers = [calls, broken]

    model = ClaudeAPI(MODEL)
    with pytest.raises(AIError, match="too busy"):
        model.ask_about_folder("Look.", "Which class?", SHAPE, 30, folder)

    # The broken answer is not asked for again, because we would pay twice.
    assert len(api.requests) == 2
    assert model.spent() == (
        "This cost about $8.00. A request was stopped halfway, so it can be more."
    )


def test_the_cost_of_all_questions_is_counted_together(api):
    """Our own agent asks several questions for one answer."""
    good = message(text("{}"), usage=(MILLION, 0, 0, 0))
    api.answers = [good, good, refused(400, "invalid_request_error", "No credit")]
    model = ClaudeAPI(MODEL)

    costs = [model.ask("Be short.", "Which?", SHAPE, 30).cost_usd for _ in range(2)]
    with pytest.raises(AIError):
        model.ask("Be short.", "Which?", SHAPE, 30)

    assert costs == [4, 4]
    assert model.spent() == "This cost about $8.00."


def test_no_connection(api, monkeypatch):
    monkeypatch.setattr(claude_api, "sleep", lambda _: None)
    monkeypatch.setattr(claude_api, "_ADDRESS", "http://127.0.0.1:9")

    with pytest.raises(AIError, match="Cannot reach|in time"):
        ask()


def test_other_settings_of_the_computer_are_not_used(api, monkeypatch):
    """They could send the code to another address, or use another account."""
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "token-of-my-company")
    monkeypatch.setenv(
        "ANTHROPIC_CUSTOM_HEADERS", "authorization: Bearer my-company\nx-api-key: other"
    )
    api.answers = [message(text("{}"))]

    ask()

    [(path, headers)] = api.headers
    headers = {name.lower(): value for name, value in headers.items()}
    assert path == "/v1/messages"
    assert headers["authorization"] == f"Bearer {KEY}"
    assert "x-api-key" not in headers


def test_the_real_address_is_anthropic():
    assert claude_api._ADDRESS == "https://api.anthropic.com"


@pytest.mark.parametrize("key", [None, "", "  "])
def test_a_missing_key(monkeypatch, key):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    if key is not None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", key)

    with pytest.raises(AIError, match="There is no API key"):
        ClaudeAPI(MODEL)


@pytest.mark.parametrize("key", ["sk-one two", "sk-ключ", "sk-one\nsk-two"])
def test_a_broken_key_is_refused_but_not_shown(monkeypatch, key):
    monkeypatch.setenv("ANTHROPIC_API_KEY", key)

    with pytest.raises(AIError) as problem:
        ClaudeAPI(MODEL)

    assert "strange letter" in str(problem.value)
    assert "sk-" not in str(problem.value)


def test_a_missing_package(monkeypatch):
    monkeypatch.setattr(claude_api, "find_spec", lambda _: None)

    with pytest.raises(AIError, match="uv sync --extra api"):
        ClaudeAPI(MODEL)


@pytest.mark.parametrize(
    ("model", "new", "dollars"),
    [
        ("claude-haiku-4-5-20251001", MILLION, 1),
        ("claude-haiku-5-5", 100_000, 0.01),
        ("claude-haiku-5-5", 200_000, 0.10),  # a long request costs more
        ("claude-of-the-future", MILLION, None),
    ],
)
def test_the_price_depends_on_the_model(api, model, new, dollars):
    api.answers = [message(text("{}"), model=model, usage=(new, 0, 0, 0))]

    claude = ClaudeAPI(MODEL)

    cost = claude.ask("Be short.", "Which colour?", SHAPE, 30).cost_usd

    if dollars is None:
        assert cost is None
        assert "do not know the price" in claude.spent()
    else:
        assert cost == pytest.approx(dollars)


def test_half_an_emoji_can_be_sent(api):
    api.answers = [message(text("{}"))]

    ClaudeAPI(MODEL).ask("Be short.", "half \ud83d", SHAPE, 30)

    assert api.requests[0]["messages"][0]["content"] == "half ?"
