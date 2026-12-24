"""Moves files up the list when they are connected to files that match well."""

from collections import defaultdict
from collections.abc import Sequence

from find_gaps_quickly.paths import is_migration, is_test
from find_gaps_quickly.search.keywords import Match
from find_gaps_quickly.storage import CodeMap

# Only the best matches share their score. The rest are too uncertain.
START_FILES = 10


def follow_links(
    code_map: CodeMap, matches: Sequence[Match], share: float
) -> list[Match]:
    """Give each neighbour of a good match a part of that match's score.

    The part is divided by how many neighbours the receiving file has. Without
    this, a file that everything imports would always come out on top.
    """
    neighbours = defaultdict(set)
    for link in code_map.links():
        source, target = link.location.path, link.target
        if not any(is_test(path) or is_migration(path) for path in (source, target)):
            neighbours[source].add(target)
            neighbours[target].add(source)

    extra: dict[str, float] = defaultdict(float)
    for match in matches[:START_FILES]:
        for path in neighbours[match.path]:
            extra[path] += share * match.score / len(neighbours[path])

    known = {match.path: match for match in matches}
    result = [
        Match(
            path=path,
            score=(known[path].score if path in known else 0) + extra.get(path, 0),
            words=known[path].words if path in known else (),
        )
        for path in known.keys() | extra.keys()
    ]
    return sorted(result, key=lambda match: (-match.score, match.path))
