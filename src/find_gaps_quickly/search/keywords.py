"""Ranks files by how well their words match a feature description.

SQLite does the ranking with BM25, a standard formula: a word counts more when
few files have it, and when it appears often in a short file.
"""

from dataclasses import dataclass

from find_gaps_quickly.paths import is_migration, is_test
from find_gaps_quickly.search.words import question_words
from find_gaps_quickly.storage import CodeMap


@dataclass(frozen=True, slots=True, kw_only=True)
class Match:
    """One file that may be affected. This is always a guess, never a fact."""

    path: str
    score: float  # higher is better, only useful to compare files in one search
    words: tuple[str, ...]  # words from the question found in it, rarest first


def rank_files(code_map: CodeMap, question: str) -> list[Match]:
    """List every matching file, best first.

    Tests and old database steps are left out. They repeat the words of the
    code they belong to, so they would push that code down the list.
    """
    words = question_words(question)
    ranked = [
        (path, score)
        for path, score in code_map.search(words)
        if not is_test(path) and not is_migration(path)
    ]
    files_with = {word: code_map.files_with_word(word) for word in words}
    rarest_first = sorted(words, key=lambda word: len(files_with[word]))
    return [
        Match(
            path=path,
            score=score,
            words=tuple(word for word in rarest_first if path in files_with[word]),
        )
        for path, score in ranked
    ]
