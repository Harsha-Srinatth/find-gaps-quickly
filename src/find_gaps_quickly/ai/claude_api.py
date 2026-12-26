"""Asks Claude through Anthropic's API, with the user's own key.

Here every question costs the user money. So this is only used when they ask for it,
the number of requests has a limit, and the cost is counted for every answer.
"""

import json
import os
import re
import socket
import threading
from contextlib import suppress
from importlib.util import find_spec
from pathlib import Path
from time import perf_counter, sleep
from typing import Any

from find_gaps_quickly.ai.base import AIError, Reply, UnfinishedError
from find_gaps_quickly.ai.folder_tools import FOLDER_TOOLS, FolderTools

KEY_NAME = "ANTHROPIC_API_KEY"
MAX_REQUESTS = 40  # for one question
# After this many requests, the tools stop working. So there are a few chances left
# to answer, and what was already paid for is not lost.
_LOOKING_ROUND = MAX_REQUESTS - 3
_NO_MORE_TOOLS = "You cannot use tools any more. Give your answer now."

# Always this address. Another one in the settings of the computer would get the code.
_ADDRESS = "https://api.anthropic.com"
_ANSWER_TOKENS = 64_000  # the most for one answer, including thinking
# While Claude is thinking, a sign of life comes about every 30 seconds.
_SILENCE_SECONDS = 120
_CONNECT_SECONDS = 10
_TRIES = 3  # for one request, if the API is busy or cannot be reached
_LONGEST_WAIT = 60  # seconds between two tries

# Dollars for a million tokens: new text, saved for later, used again, and written.
# Checked on 26 December 2026: https://platform.claude.com/docs/en/about-claude/pricing
_PRICES = {
    "claude-fable-5-2": (8, 10, 0.20, 40),
    "claude-fable-5-1": (10, 12.50, 0.25, 50),
    "claude-fable-5": (10, 12.50, 1, 50),
    "claude-opus-5-6": (4, 5, 0.20, 20),
    "claude-opus-5-5": (4, 5, 0.20, 20),
    "claude-opus-5": (5, 6.25, 0.50, 25),
    "claude-opus-4-8": (5, 6.25, 0.50, 25),
    "claude-opus-4-7": (5, 6.25, 0.50, 25),
    "claude-opus-4-6": (5, 6.25, 0.50, 25),
    "claude-opus-4-5": (5, 6.25, 0.50, 25),
    "claude-sonnet-5-6": (2, 2.50, 0.10, 10),
    "claude-sonnet-5-5": (2, 2.50, 0.10, 10),
    "claude-sonnet-5": (2, 2.50, 0.20, 10),
    "claude-sonnet-4-6": (3, 3.75, 0.30, 15),
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),
    "claude-haiku-4-5": (1, 1.25, 0.10, 5),
}
# This model costs more when a request is long.
_LONG_REQUEST = {"claude-haiku-5-5": (100_000, (0.50, 0.625, 0.05, 2.50))}

_STOPPED = {
    "max_tokens": "The answer was too long, so it was cut off",
    "model_context_window_exceeded": "Claude read more than this model can remember",
    "refusal": "Claude refused to answer this question",
    "schema_enforcement_failed": "Claude could not answer in the shape we asked for",
}


class ClaudeAPI:
    provider = "Anthropic, through its API with your own key"

    def __init__(self, model: str) -> None:
        """Raises AIError if the key or the package is missing."""
        check_ready()
        self.name = model
        self._bills: list[_Bill] = []

    def ask(
        self,
        instructions: str,
        question: str,
        shape: dict[str, Any],
        time_limit: float,
    ) -> Reply:
        return self._talk(instructions, question, shape, time_limit)

    def ask_about_folder(
        self,
        instructions: str,
        question: str,
        shape: dict[str, Any],
        time_limit: float,
        folder: Path,
    ) -> Reply:
        """Claude asks for our tools, we run them here, and send back the results."""
        return self._talk(
            instructions, question, shape, time_limit, FolderTools(folder)
        )

    def spent(self) -> str:
        """What all questions so far cost. Say this after a problem, because an
        answer that failed also costs money."""
        dollars = [bill.dollars for bill in self._bills if bill.requests]
        halfway = any(bill.unfinished for bill in self._bills)
        if not dollars and not halfway:
            return "No cost was counted."
        if not dollars:
            return "A request was stopped halfway. We do not know what it cost."
        if None in dollars:
            return "This cost money, but we do not know the price of this model."
        more = " A request was stopped halfway, so it can be more." if halfway else ""
        return f"This cost about ${sum(dollars):.2f}.{more}"

    def _talk(
        self,
        instructions: str,
        question: str,
        shape: dict[str, Any],
        time_limit: float,
        tools: FolderTools | None = None,
    ) -> Reply:
        # Loading this package takes long, so only do it for a question.
        import anthropic

        start = perf_counter()
        stop_at = start + time_limit
        bill = _Bill()
        self._bills.append(bill)
        # An AI can write half an emoji, which cannot be sent back to it.
        question = question.encode(errors="replace").decode()
        # Only add to this list. Claude's own steps must go back unchanged.
        messages: list[Any] = [{"role": "user", "content": question}]
        request = {
            "model": self.name,
            "max_tokens": _ANSWER_TOKENS,
            "system": instructions,
            "messages": messages,
            "output_config": {"format": {"type": "json_schema", "schema": shape}},
        }
        if tools:
            # Every request repeats the whole conversation. This makes the part that
            # was sent before much cheaper.
            request |= {"tools": FOLDER_TOOLS, "cache_control": {"type": "ephemeral"}}
        try:
            with _connect() as client:
                for number in range(1, MAX_REQUESTS + 1):
                    answer = _send(client, request, stop_at, bill)
                    if answer.stop_reason != "tool_use" or not tools:
                        return Reply(
                            data=_read_answer(answer),
                            seconds=perf_counter() - start,
                            cost_usd=bill.dollars,
                            input_tokens=bill.input_tokens,
                            output_tokens=bill.output_tokens,
                        )
                    messages.append({"role": "assistant", "content": answer.content})
                    working = tools if number < _LOOKING_ROUND else None
                    messages.append(
                        {"role": "user", "content": _results(answer, working)}
                    )
        except _TimeUpError as error:
            raise UnfinishedError(
                f"No answer from Claude after {time_limit:.0f} seconds"
            ) from error
        except anthropic.AnthropicError as error:
            raise AIError(_explain(error, self.name)) from error
        raise UnfinishedError(f"Claude had no answer after {MAX_REQUESTS} requests")


class _TimeUpError(Exception):
    """All the time for one question was used."""


class _Bill:
    """Adds up what the requests for one question cost."""

    def __init__(self) -> None:
        self.requests = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.dollars: float | None = 0  # None when we do not know a price
        self.unfinished = False  # then the real cost can be higher

    def add(self, answer: Any) -> None:
        usage = answer.usage
        counts = (
            usage.input_tokens,
            usage.cache_creation_input_tokens or 0,
            usage.cache_read_input_tokens or 0,
            usage.output_tokens,
        )
        self.requests += 1
        self.input_tokens += sum(counts[:3])
        self.output_tokens += counts[3]
        prices = _prices(answer.model, sum(counts[:3]))
        if prices is None or self.dollars is None:
            self.dollars = None
        else:
            cost = sum(n * price for n, price in zip(counts, prices, strict=True))
            self.dollars += cost / 1_000_000


def check_ready() -> None:
    """Say it now if something is missing, before the user has done any work."""
    if find_spec("anthropic") is None:
        raise AIError(
            "To use the API, one more package is needed. In the folder of this tool, "
            "run: uv sync --extra api"
        )
    _key()


def _key() -> str:
    """Read the key. Never show it, not even a wrong one."""
    key = os.environ.get(KEY_NAME, "").strip()
    if not key:
        raise AIError(
            "There is no API key. Create one on https://platform.claude.com and save "
            f"it as {KEY_NAME} in the environment variables of your computer. Never "
            "put it in a file of a project"
        )
    if not re.fullmatch(r"[!-~]+", key):
        raise AIError(
            f"{KEY_NAME} has a space or a strange letter in it. Copy it again"
        )
    return key


def _connect() -> Any:
    """Prepare the connection. Nothing is sent yet."""
    import anthropic
    import httpx2

    # The package would add these to every request, even another login.
    os.environ.pop("ANTHROPIC_CUSTOM_HEADERS", None)
    try:
        # Made here, because the package shows a long error if it fails inside.
        connection = anthropic.DefaultHttpxClient()
        return anthropic.Anthropic(
            api_key=_key(),
            base_url=_ADDRESS,
            http_client=connection,
            max_retries=0,  # it does not know our time limit, so we do it in _send
            open_telemetry=False,  # never copy a question into a log of another tool
        )
    except (ImportError, OSError, ValueError, httpx2.InvalidURL) as error:
        # Without the reason, because it can contain the password of a proxy.
        raise AIError(
            "Cannot prepare the connection. Check the proxy and certificate settings "
            "of your computer: HTTPS_PROXY, ALL_PROXY, NO_PROXY and SSL_CERT_FILE"
        ) from error


def _send(client: Any, request: dict[str, Any], stop_at: float, bill: _Bill) -> Any:
    """Send one request. If the API is busy, wait a little and try again."""
    import anthropic

    busy = (
        anthropic.RateLimitError,
        anthropic.InternalServerError,
        anthropic.APIConnectionError,
    )
    for tries_left in reversed(range(_TRIES)):
        try:
            return _wait_for_answer(client, request, stop_at, bill)
        except busy as error:
            wait = _seconds_to_wait(error)
            # Never pay twice for the same request.
            if bill.unfinished or not tries_left or wait > _LONGEST_WAIT:
                raise
            if perf_counter() + wait >= stop_at:
                raise _TimeUpError from error
            sleep(wait)


def _seconds_to_wait(error: Any) -> float:
    """The API can say how long to wait."""
    response = getattr(error, "response", None)
    try:
        return max(float(response.headers["retry-after"]), 0)
    except (AttributeError, KeyError, ValueError):
        return 2


def _wait_for_answer(
    client: Any, request: dict[str, Any], stop_at: float, bill: _Bill
) -> Any:
    """Wait for the complete answer, but never longer than `stop_at`.

    While Claude is thinking, the package tells us nothing, sometimes for minutes. So
    it runs in a second thread, and this one watches the clock.
    """
    import anthropic

    if perf_counter() >= stop_at:
        raise _TimeUpError
    stopped = threading.Event()
    streams: list[Any] = []
    answers: list[Any] = []
    problems: list[Exception] = []

    def listen() -> None:
        try:
            limits = anthropic.Timeout(_SILENCE_SECONDS, connect=_CONNECT_SECONDS)
            with client.messages.stream(**request, timeout=limits) as stream:
                streams.append(stream)
                for _ in stream:
                    if stopped.is_set():
                        return
                answers.append(stream.get_final_message())
        except Exception as error:  # given to the first thread, never hidden
            problems.append(error)

    thread = threading.Thread(target=listen, daemon=True)
    thread.start()
    try:
        # In small steps, because Windows cannot stop one long wait with Ctrl+C.
        while thread.is_alive() and perf_counter() < stop_at:
            thread.join(0.2)
    finally:
        in_time = not thread.is_alive()
        # Count it here, so that Ctrl+C at this moment does not lose the cost.
        if in_time and answers and answers[0].stop_reason:
            bill.add(answers[0])
        else:
            stopped.set()
            _count_unfinished(streams, problems, bill)
            if not in_time and streams:
                _hang_up(streams[0])
    if not in_time:
        raise _TimeUpError
    if problems:
        if isinstance(problems[0], anthropic.AnthropicError):
            raise problems[0]
        # An empty answer, or one from something else, such as a hotel's login page.
        raise AIError("Got an answer that we cannot read") from problems[0]
    if not answers[0].stop_reason:
        raise AIError("The connection was closed before the answer was complete")
    return answers[0]


def _hang_up(stream: Any) -> None:
    """End the connection, so that Claude does not go on writing."""
    with suppress(Exception):
        # On Linux, close() alone waits until the second thread stops reading.
        connection = stream.response.extensions["network_stream"]
        connection.get_extra_info("socket").shutdown(socket.SHUT_RDWR)
    with suppress(Exception):
        stream.close()


def _count_unfinished(
    streams: list[Any], problems: list[Exception], bill: _Bill
) -> None:
    """Count what we know. The start of an answer says how much was read."""
    import anthropic
    import httpx2

    if streams:
        bill.unfinished = True
        # The package has an assert here, for when nothing has arrived yet.
        with suppress(AssertionError):
            bill.add(streams[0].current_message_snapshot)
    elif not problems or (
        isinstance(problems[0], anthropic.APIConnectionError)
        and not isinstance(
            problems[0].__cause__, httpx2.ConnectError | httpx2.ConnectTimeout
        )
    ):
        bill.unfinished = True  # it was sent, and we do not know what happened


def _results(answer: Any, tools: FolderTools | None) -> list[dict[str, Any]]:
    """Run every tool that Claude asked for. Each request needs a result."""
    results = []
    for part in answer.content:
        if part.type == "tool_use":
            text, worked = (
                tools.run(part.name, part.input) if tools else (_NO_MORE_TOOLS, False)
            )
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": part.id,
                    "content": text,
                    "is_error": not worked,
                }
            )
    return results


def _read_answer(answer: Any) -> dict[str, Any]:
    if answer.stop_reason != "end_turn":
        reason = str(answer.stop_reason)
        raise AIError(_STOPPED.get(reason, f"Claude stopped early: {reason}"))
    texts = [part.text for part in answer.content if part.type == "text"]
    try:
        data = json.loads(texts[-1]) if texts else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise AIError("Claude answered, but not in the shape we asked for")
    return data


def _prices(model: str, input_tokens: int) -> tuple[float, ...] | None:
    model = re.sub(r"-\d{8}$", "", model)  # some names end with a date
    if model in _LONG_REQUEST and input_tokens > _LONG_REQUEST[model][0]:
        return _LONG_REQUEST[model][1]
    return _PRICES.get(model)


def _explain(error: Exception, model: str) -> str:
    """Say what the user can do about it."""
    import anthropic

    match error:
        case anthropic.AuthenticationError():
            return f"Anthropic did not accept the key in {KEY_NAME}"
        case anthropic.NotFoundError():
            return (
                f"The API does not know the model {model}. It needs the full name, "
                "such as claude-opus-5-6"
            )
        case anthropic.RateLimitError():
            return "Your account reached a limit of the API. Try again later"
        # In the middle of an answer, a problem has a type but no useful number.
        case anthropic.APIStatusError() if error.status_code >= 500 or error.type in (
            "overloaded_error",
            "api_error",
        ):
            return "Anthropic's API has a problem or is too busy. Try again later"
        case anthropic.APIStatusError():
            said = error.api_message or f"error {error.status_code}"
            return f"Anthropic refused the request: {said.rstrip('.')}"
        case anthropic.APITimeoutError():
            return "Anthropic's API did not answer in time"
        case anthropic.APIConnectionError():
            return "Cannot reach Anthropic's API. Check your internet connection"
    return f"The API could not be used: {error}"
