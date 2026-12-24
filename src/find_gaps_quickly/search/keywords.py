"""Ranks files by how well their words match a feature description.

A file gets points in three steps:

1. Its words. SQLite uses BM25, a standard formula: a word counts more when few
   files have it, and when it appears often in a short file.
2. Its path. A word in a folder or file name says what the file is about, but
   BM25 hardly notices it in a long file, so it gets points of its own.
3. Its folder. One feature often changes several files in the same folder, so a
   file gains from good files next to it.

Steps 2 and 3 stay because they raised the practice scores. See docs/plan.md.
"""

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from find_gaps_quickly.paths import is_migration, is_test
from find_gaps_quickly.search.words import question_words
from find_gaps_quickly.storage import CodeMap

# A file gains this share of the average score of the best files next to it.
FOLDER_SHARE = 0.5
NEIGHBOURS = 3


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
    path_points = _path_points(code_map, words)
    scores = {
        path: score + path_points.get(path, 0)
        for path, score in code_map.search(words)
        if not is_test(path) and not is_migration(path)
    }
    folder_points = _folder_points(scores)
    ranked = sorted(
        ((path, score + folder_points[path]) for path, score in scores.items()),
        key=lambda item: (-item[1], item[0]),
    )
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


def _path_points(code_map: CodeMap, words: Sequence[str]) -> Mapping[str, float]:
    """Points for each word in a file's path. Rare words in paths give more.

    This is the part of BM25 that measures how rare a word is. How long the file
    is does not matter here.
    """
    count = code_map.count_files()
    points: defaultdict[str, float] = defaultdict(float)
    for word in words:
        found = code_map.paths_with_word(word)
        rarity = math.log(1 + (count - len(found) + 0.5) / (len(found) + 0.5))
        for path in found:
            points[path] += rarity
    return points


def _folder_points(scores: Mapping[str, float]) -> dict[str, float]:
    """Points for each file from the best other files in the same folder."""
    folders: defaultdict[str, list[str]] = defaultdict(list)
    for path in scores:
        folders[str(PurePosixPath(path).parent)].append(path)

    points = {}
    for paths in folders.values():
        # One more than needed, because a file does not count as its own neighbour.
        best = sorted(paths, key=lambda path: (-scores[path], path))[: NEIGHBOURS + 1]
        for path in paths:
            others = [scores[other] for other in best if other != path][:NEIGHBOURS]
            # Always divide by all three, so one good neighbour is not enough.
            points[path] = FOLDER_SHARE * sum(others) / NEIGHBOURS
    return points
