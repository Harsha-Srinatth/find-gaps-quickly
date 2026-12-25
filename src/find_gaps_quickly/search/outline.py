"""Describes files in a few lines each, instead of sending whole files to an AI.

An outline has the names in a file and its connections, with line numbers.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from os.path import commonprefix

from find_gaps_quickly.models import Certainty, Symbol
from find_gaps_quickly.search.keywords import Match
from find_gaps_quickly.search.words import split_words
from find_gaps_quickly.storage import CodeMap

NAMES_PER_FILE = 12
LINKS_PER_FILE = 6


@dataclass(frozen=True, slots=True, kw_only=True)
class ContextPack:
    """Text that fits a size limit, and what had to be left out."""

    text: str
    included: tuple[str, ...]
    left_out: tuple[str, ...]


def pack(code_map: CodeMap, matches: Sequence[Match], max_letters: int) -> ContextPack:
    """Outline the best matches first, and stop before the text gets too long.

    The limit is in letters, because each AI counts its own tokens differently.
    For English and code, one token is very roughly 4 letters.
    """
    parts: list[str] = []
    size = 0
    for match in matches:
        part = outline(code_map, match.path, match.words)
        # Every outline after the first needs an empty line before it.
        needed = len(part) + (2 if parts else 0)
        if size + needed > max_letters:
            break
        parts.append(part)
        size += needed
    paths = [match.path for match in matches]
    return ContextPack(
        text="\n\n".join(parts),
        included=tuple(paths[: len(parts)]),
        left_out=tuple(paths[len(parts) :]),
    )


def outline(
    code_map: CodeMap,
    path: str,
    words: Sequence[str] = (),
    full: bool = False,
    connections: bool = True,
) -> str:
    """Describe one file. A short outline keeps the names that match `words`."""
    lines = [path]
    if words:
        lines.append(f"  matching words: {', '.join(words)}")

    symbols = code_map.symbols(path)
    best = sorted(symbols, key=lambda symbol: _distance(symbol, words))
    kept = best if full else best[:NAMES_PER_FILE]
    lines += [
        f"  line {item.location.line}: {item.kind} {item.name}"
        for item in sorted(kept, key=lambda item: item.location.line)
    ]
    if len(symbols) > len(kept):
        lines.append(f"  ... and {len(symbols) - len(kept)} more names")

    if not connections:
        return "\n".join(lines)
    uses = [(link.target, link.certainty) for link in code_map.links(source=path)]
    users = [
        (link.location.path, link.certainty) for link in code_map.links(target=path)
    ]
    lines += _linked("uses", uses, full) + _linked("used by", users, full)
    return "\n".join(lines)


def _distance(symbol: Symbol, words: Sequence[str]) -> int:
    """0 if a word is in the name, 1 if a similar word is, 2 if neither."""
    parts = split_words(symbol.name).split()
    if not set(words).isdisjoint(parts):
        return 0
    if any(_similar(part, word) for part in parts for word in words):
        return 1
    return 2


def _similar(one: str, other: str) -> bool:
    """Say if two words look like forms of the same word: refund and refunds.

    This is a rough guess. It only decides which names are shown first.
    """
    same = len(commonprefix([one, other]))
    shorter = min(len(one), len(other))
    return same == shorter >= 2 or same >= max(4, shorter - 2)


def _linked(title: str, links: list[tuple[str, Certainty]], full: bool) -> list[str]:
    """List each file once. One certain link is enough to be certain."""
    if not links:
        return []
    files = sorted({path for path, _ in links})
    certain = {path for path, certainty in links if certainty is Certainty.CERTAIN}
    kept = files if full else files[:LINKS_PER_FILE]
    shown = [path if path in certain else f"{path} (unsure)" for path in kept]
    hidden = len(files) - len(kept)
    more = f", and {hidden} more" if hidden else ""
    return [f"  {title}: {', '.join(shown)}{more}"]
