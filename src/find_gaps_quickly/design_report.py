"""Turns a checked design into Markdown, with a diagram from before and after.

Markdown is plain text with simple marks. The diagrams use Mermaid, a small language
that GitHub and many editors draw as a picture. We draw them from the map, not from
what the AI says, so the arrows between existing files are real imports.
"""

import re
from collections import defaultdict
from collections.abc import Iterable, Sequence

from find_gaps_quickly.ai.base import Reply
from find_gaps_quickly.ai.designer import IDEAS, Design, Idea, Name, Place, Suggestions
from find_gaps_quickly.models import Certainty
from find_gaps_quickly.paths import is_test
from find_gaps_quickly.report import safe_text
from find_gaps_quickly.storage import CodeMap

FILES_SHOWN = 10
_WARNING = (
    "This is a proposal by an AI. File names, line numbers and arrows between "
    "existing files were checked in the code. Everything else is a guess, so read it "
    "before you use it."
)


def design_report(code_map: CodeMap, feature: str, design: Design, reply: Reply) -> str:
    """The whole design of one feature, as a Markdown document."""
    return safe_text(
        [
            "# Design of a new feature",
            "",
            f"**Feature:** {_plain(feature)}",
            "",
            _WARNING,
            "",
            *design_sections(code_map, design, level=2),
            *footer(code_map, reply),
        ]
    )


def suggestions_report(code_map: CodeMap, found: Suggestions, reply: Reply) -> str:
    """AI features that could suit the project, as a Markdown document."""
    lines = [
        "# Where AI could fit",
        "",
        _WARNING,
        "",
        f"**The product, as the AI understands it:** {_plain(found.product)}",
        "",
        "If this is wrong, do not trust the ideas either.",
        "",
    ]
    if len(found.ideas) != IDEAS:
        lines += [f"The AI gave {len(found.ideas)} instead of {IDEAS} ideas.", ""]
    for number, idea in enumerate(found.ideas, start=1):
        lines += _idea_sections(code_map, idea, number)
    return safe_text([*lines, *footer(code_map, reply)])


def _idea_sections(code_map: CodeMap, idea: Idea, number: int) -> list[str]:
    return [
        f"## {number}. {_plain(idea.title)}",
        "",
        _plain(idea.feature),
        "",
        f"**Why it fits:** {_plain(idea.why)}",
        "",
        "**What shows this in the code:**",
        "",
        *_evidence(idea),
        "",
        f"**Without AI:** {_plain(idea.without_ai)}",
        "",
        *design_sections(code_map, idea.design, level=3),
    ]


def _evidence(idea: Idea) -> list[str]:
    lines = []
    for item in idea.evidence:
        lines += [
            f"- {_place(item.place)}: {_plain(item.shows)}",
            f"  - Line {item.line}: {_code(item.quote)}",
        ]
    return lines or ["- Nothing that we could confirm. Be careful with this idea."]


def design_sections(code_map: CodeMap, design: Design, level: int) -> list[str]:
    """The parts of one design. `level` is the size of the headings."""
    mark = "#" * level
    changed = [change.path for change in design.changes]
    lines = [f"{mark} Summary", "", _plain(design.summary), ""]
    lines += _diagrams(code_map, design, mark)

    lines += [f"{mark} Files to change ({len(changed)})", ""]
    for change in design.changes:
        lines.append(f"- {_code(change.path)}: {_plain(change.what)}")
        lines += [f"  - {_name(name)}" for name in change.names]
    lines += [] if changed else ["None that we could confirm."]

    lines += ["", f"{mark} New files ({len(design.new_files)})", ""]
    lines += [
        f"- {_code(file.path)}: {_plain(file.purpose)}" for file in design.new_files
    ] or ["None."]

    lines += ["", f"{mark} What could break", ""]
    lines += _users(code_map, changed)
    lines += ["", "Risks that the AI sees:", ""]
    lines += [
        f"- {_plain(risk.text)}{_about(risk.place)}" for risk in design.risks
    ] or ["None named. That does not mean there are none."]

    lines += ["", f"{mark} Questions to answer first", ""]
    lines += [f"- {_plain(question)}" for question in design.questions] or ["None."]
    if design.doubts:
        lines += ["", f"{mark} Could not be confirmed", ""]
        lines += [f"- {_plain(doubt)}" for doubt in design.doubts]
    return [*lines, ""]


def footer(code_map: CodeMap, reply: Reply) -> list[str]:
    cost = "unknown" if reply.cost_usd is None else f"about ${reply.cost_usd:.2f}"
    return [
        "---",
        "",
        f"Code scanned {code_map.about('scanned_at')}. "
        f"The AI needed {reply.seconds:.0f} s. Estimated cost: {cost}.",
    ]


def _users(code_map: CodeMap, changed: Sequence[str]) -> list[str]:
    """Files that import a changed file. These are facts from the map."""
    users: dict[str, dict[str, Certainty]] = defaultdict(dict)
    for path in changed:
        for link in code_map.links(target=path):
            if link.location.path not in changed:
                _keep_surest(users[link.location.path], path, link.certainty)
    # Files that use most of the changed files are the best ones to check first.
    ordered = sorted(users, key=lambda path: (-len(users[path]), path))
    tests = [path for path in ordered if is_test(path)]
    others = [path for path in ordered if not is_test(path)]
    lines = []
    for title, paths in (
        ("Other files that import a changed file", others),
        ("Tests that import a changed file, so run them", tests),
    ):
        if not paths:
            continue
        lines += [*([""] if lines else []), f"{title} ({len(paths)}):", ""]
        lines += [
            f"- {_code(path)} uses {_used(users[path])}" for path in paths[:FILES_SHOWN]
        ]
        if len(paths) > FILES_SHOWN:
            lines.append(f"- ... and {len(paths) - FILES_SHOWN} more")
    return lines or [
        "No other file imports the changed files. The map only knows imports, so "
        "other connections are possible."
    ]


def _used(files: dict[str, Certainty]) -> str:
    return ", ".join(
        _code(path) + (" (unsure)" if certainty is Certainty.UNSURE else "")
        for path, certainty in sorted(files.items())
    )


def _keep_surest[Key](
    known: dict[Key, Certainty], key: Key, certainty: Certainty
) -> None:
    """A file can import another one twice. One certain import is enough."""
    if known.get(key) is not Certainty.CERTAIN:
        known[key] = certainty


def _diagrams(code_map: CodeMap, design: Design, mark: str) -> list[str]:
    changed = {change.path for change in design.changes}
    new = {file.path for file in design.new_files}
    proposed = {
        *((file.path, other) for file in design.new_files for other in file.uses),
        *((other, file.path) for file in design.new_files for other in file.used_by),
    }
    old = changed | ({path for pair in proposed for path in pair} - new)
    imports: dict[tuple[str, str], Certainty] = {}
    for source in sorted(old):
        for link in code_map.links(source=source):
            if link.target in old - {source}:
                _keep_surest(imports, (source, link.target), link.certainty)
    if not old | new:
        return []
    numbers = {path: f"f{n}" for n, path in enumerate(sorted(old | new), start=1)}
    arrows = [
        f"  {numbers[source]} "
        f"{'-->' if certainty is Certainty.CERTAIN else '-.->'} {numbers[target]}"
        for (source, target), certainty in imports.items()
    ]
    before = ["```mermaid", "flowchart LR", *_boxes(numbers, old), *arrows, "```"]
    after = [
        "```mermaid",
        "flowchart LR",
        *_boxes(numbers, old | new),
        *arrows,
        *(f"  {numbers[a]} ==> {numbers[b]}" for a, b in sorted(proposed)),
        "  classDef changed fill:#fff3bf,stroke:#e67700,color:#000",
        "  classDef new fill:#d3f9d8,stroke:#2b8a3e,color:#000",
        *(f"  class {numbers[path]} changed" for path in sorted(changed)),
        *(f"  class {numbers[path]} new" for path in sorted(new)),
        "```",
    ]
    return [
        f"{mark} Before",
        "",
        *(before if old else ["No existing file is part of this design."]),
        "",
        f"{mark} After",
        "",
        *after,
        "",
        'An arrow means "imports". Yellow files change and green files are new. '
        "Thick arrows are proposed, and dotted arrows are unsure.",
        "",
    ]


def _boxes(numbers: dict[str, str], paths: Iterable[str]) -> list[str]:
    """One box per file, with the shortest name that fits only this file."""
    lines = []
    for path in sorted(paths):
        parts = path.split("/")
        for length in range(min(2, len(parts)), len(parts) + 1):
            name = "/".join(parts[-length:])
            if sum(f"/{other}".endswith(f"/{name}") for other in numbers) == 1:
                break
        lines.append(f'  {numbers[path]}["{_label(name)}"]')
    return lines


def _about(place: Place | None) -> str:
    return f" ({_place(place)})" if place else ""


def _place(place: Place) -> str:
    return _name(place.name) if place.name else _code(place.path)


def _name(name: Name) -> str:
    note = f", {name.note}" if name.note else ""
    return f"{_code(name.text)} at {_code(str(name.location))}{note}"


def _plain(text: str) -> str:
    """Text by an AI or a user must stay text.

    Code can contain hidden instructions for the AI. A picture or link in its answer
    could then send private data to someone when the document is opened.
    """
    if not text.strip():
        return "(the AI wrote nothing here)"
    words = [
        # Many viewers turn every web address into a link, but not in code marks.
        _code(word) if re.search(r"://|www\.", word, re.IGNORECASE) else _escaped(word)
        for word in text.split()
    ]
    # At the start of a line, these would make a heading, a quote or a list.
    return re.sub(r"^(\d*)([#>+=|.)-])", r"\1\\\2", " ".join(words))


def _escaped(word: str) -> str:
    word = re.sub(r"([\\\[\]<`*~])", r"\\\1", word)
    # Without this, __init__ would become a bold "init".
    return re.sub(r"(?<![^\W_])_|_(?![^\W_])", r"\_", word)


def _code(text: str) -> str:
    return f"`{' '.join(text.split()).replace('`', chr(39))}`"


def _label(text: str) -> str:
    """Write every special sign as a number, which Mermaid shows as the sign.

    Otherwise a strange file name could end the label, or change the settings of the
    diagram, and even load a picture from the internet.
    """
    return re.sub(
        r"[^\w ./-]", lambda sign: f"#{ord(sign[0])};", " ".join(text.split())
    )
