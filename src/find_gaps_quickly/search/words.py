"""Splits code and questions into words that can be compared.

Code says "StockItem" and "stock_item", people say "stock item". After
splitting, all three are the same words.
"""

import re

# Words that say nothing about which file is meant.
COMMON_WORDS = frozenset(
    """
    a about above after all already also an and any are as at be been before being
    below but by can could do does each every example for from has have how if in
    instead into is it its let made make many may more most must new no not now of
    off on one only or other our out over own same should so some such than that
    the their them then there these they this those through to too under up use
    used user users uses using was way we were what when where whether which while
    who will with without would you your
    """.split()  # noqa: SIM905 - a list of 130 strings is harder to read
)

# The places inside a name where a new word starts: Stock|Item, HTTP|Server.
# The "s" in IDs or URLs only makes it plural, so it does not start a word.
_JOINED = re.compile(
    r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])(?![A-Z]s(?![a-z]))"
)


def split_words(text: str) -> str:
    """Return the words in `text`, in small letters, with spaces between them."""
    return " ".join(re.findall(r"[^\W_]+", _JOINED.sub(" ", text))).lower()


def question_words(question: str) -> tuple[str, ...]:
    """The useful words of a question. Each word appears once."""
    words = dict.fromkeys(split_words(question).split())
    return tuple(
        word for word in words if word not in COMMON_WORDS and not _is_noise(word)
    )


def _is_noise(word: str) -> bool:
    return len(word) == 1 or word.isdigit()
