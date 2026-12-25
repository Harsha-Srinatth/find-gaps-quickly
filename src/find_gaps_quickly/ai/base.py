"""The rules every AI provider follows.

The rest of the tool only knows about these shapes, so changing the provider
means adding one file here.
"""

from dataclasses import dataclass
from typing import Any, Protocol


class AIError(Exception):
    """The AI gave no usable answer. The message is written for the user."""


class UnfinishedError(AIError):
    """The AI was working on it, but used all its time or turns."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Reply:
    """One answer, and what it cost. None means the provider did not say."""

    data: dict[str, Any]  # in the shape that was asked for
    seconds: float
    cost_usd: float | None  # an estimate by the provider, not a bill
    input_tokens: int | None
    output_tokens: int | None
    server_calls: int | None = None  # how often it used the server we added


class Model(Protocol):
    """One AI model from one provider."""

    name: str
    # Shown to the user before any code is sent, such as "Anthropic".
    provider: str

    def ask(
        self,
        instructions: str,
        question: str,
        shape: dict[str, Any],
        time_limit: float,
    ) -> Reply:
        """Send one question, and return an answer in `shape` (a JSON Schema).

        `time_limit` is in seconds. After that, give up instead of waiting.
        Every call stands alone: the model remembers nothing from earlier calls.
        Raises UnfinishedError if the time is up, and AIError for other problems.
        """
        ...
