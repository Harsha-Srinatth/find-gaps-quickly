"""Turns the code map into text for the terminal.

Nothing here prints. Each function returns the text, so it is easy to test.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence

from find_gaps_quickly.ai.agent import Findings
from find_gaps_quickly.engine import UpdateReport
from find_gaps_quickly.models import Certainty, SymbolKind
from find_gaps_quickly.search.keywords import Match
from find_gaps_quickly.storage import CodeMap

SHORT_LIST = 10
WORDS_SHOWN = 6


def scan_summary(code_map: CodeMap, update: UpdateReport) -> str:
    """What the last scan did, and what the map holds now."""
    work = f"{update.analysed} analysed, {update.unchanged} unchanged"
    if update.removed:
        work += f", {update.removed} removed"
    return safe_text(
        [
            *_totals(code_map),
            f"This scan   {work}",
            f"Saved to    {code_map.path}",
        ]
    )


def overview(code_map: CodeMap, limit: int | None = SHORT_LIST) -> str:
    """The whole repository. `limit` is the length of each list, None for all."""
    users = defaultdict(set)
    for link in code_map.links():
        users[link.target].add(link.location.path)
    most_used = sorted(users.items(), key=lambda item: (-len(item[1]), item[0]))

    unsure = [link for link in code_map.links() if link.certainty is Certainty.UNSURE]
    return safe_text(
        [
            f"Folder      {code_map.about('root')}",
            f"Scanned     {code_map.about('scanned_at')}",
            *_totals(code_map),
            *_section(
                "Most used files",
                [
                    f"{path}  (used by {count(len(files), 'file')})"
                    for path, files in most_used
                ],
                limit,
            ),
            *_section(
                "Unsure links, please check",
                [f"{link.location} -> {link.target}" for link in unsure],
                limit,
            ),
            *_section(
                "Imports with no matching file",
                [
                    f"{item.location} {item.module}  ({item.reason})"
                    for item in code_map.missing_imports()
                ],
                limit,
            ),
            *_section(
                "Files with syntax errors, so their facts are unsure",
                code_map.files_with_syntax_errors(),
                limit,
            ),
            *_section(
                "Skipped",
                [f"{item.path}  ({item.reason})" for item in code_map.skipped()],
                limit,
            ),
        ]
    )


def file_details(code_map: CodeMap, path: str, limit: int | None = SHORT_LIST) -> str:
    """One file: what it contains, what it uses, and what uses it."""
    links = code_map.links()
    lines = [f"File        {path}", f"Scanned     {code_map.about('scanned_at')}"]
    if path in code_map.files_with_syntax_errors():
        lines.append("Warning     syntax error in this file, so its facts are unsure")
    return safe_text(
        [
            *lines,
            *_section(
                "Contains",
                [
                    f"line {item.location.line}: {item.kind} {item.name}"
                    for item in code_map.symbols()
                    if item.location.path == path
                ],
                limit,
            ),
            *_section(
                "Uses",
                [
                    f"line {link.location.line}: {link.target}{_mark(link.certainty)}"
                    for link in links
                    if link.location.path == path
                ],
                limit,
            ),
            *_section(
                "Used by",
                [
                    f"{link.location}{_mark(link.certainty)}"
                    for link in links
                    if link.target == path
                ],
                limit,
            ),
            *_section(
                "Imports with no matching file",
                [
                    f"line {item.location.line}: {item.module}  ({item.reason})"
                    for item in code_map.missing_imports()
                    if item.location.path == path
                ],
                limit,
            ),
        ]
    )


def matches(code_map: CodeMap, found: Sequence[Match], limit: int) -> str:
    """The files that match a feature by words. These are guesses."""
    if not found:
        return "No file matches these words. Try words that the code would use."
    return safe_text(
        [
            f"Scanned     {code_map.about('scanned_at')}",
            "",
            "Files that may be affected. These are guesses from matching words:",
            *(
                f"  {number}. {match.path}  ({', '.join(match.words[:WORDS_SHOWN])})"
                for number, match in enumerate(found[:limit], start=1)
            ),
            *([f"  ... and {len(found) - limit} weaker"] if len(found) > limit else []),
        ]
    )


def ai_findings(code_map: CodeMap, findings: Findings) -> str:
    """The files an AI expects to change, with its reasons. These are guesses."""
    lines = [
        f"Scanned     {code_map.about('scanned_at')}",
        "",
        "Files that may be affected. These are guesses by an AI:",
    ]
    for title, likely in (("Likely", True), ("Possible", False)):
        files = [file for file in findings.files if file.likely is likely]
        for file in files:
            lines += ["", f"{title}: {file.path}", f"  {file.reason}"]
    if not findings.files:
        lines.append("  none")
    if findings.not_in_map:
        names = ", ".join(findings.not_in_map)
        lines += ["", f"The AI also named these, but they are not in the map: {names}"]
    cost = "unknown" if findings.cost_usd is None else f"about ${findings.cost_usd:.4f}"
    lines += [
        "",
        f"Time        {findings.seconds:.0f} s in {count(findings.turns, 'question')}",
        f"Cost        {cost}",
    ]
    return safe_text(lines)


def _totals(code_map: CodeMap) -> list[str]:
    kinds = code_map.count_symbols()
    certainty = code_map.count_links()
    missing = len(code_map.missing_imports())
    broken = len(code_map.files_with_syntax_errors())
    problems = [
        f"{count(missing, 'import')} with no matching file",
        f"{count(broken, 'file')} with syntax errors",
        f"{count(len(code_map.skipped()), 'path')} skipped",
    ]
    return [
        f"Files       {code_map.count_files()}",
        f"Code        {count(kinds[SymbolKind.CLASS], 'class', 'classes')}, "
        f"{count(kinds[SymbolKind.METHOD], 'method')}, "
        f"{count(kinds[SymbolKind.FUNCTION], 'function')}",
        f"Links       {certainty[Certainty.CERTAIN]} certain, "
        f"{certainty[Certainty.UNSURE]} unsure",
        f"To check    {', '.join(problems)}",
    ]


def _section(title: str, items: Sequence[str], limit: int | None) -> list[str]:
    """A titled list that always says how many items it leaves out."""
    if not items:
        return []
    shown = items if limit is None else items[:limit]
    lines = ["", f"{title} ({len(items)})", *(f"  {item}" for item in shown)]
    hidden = len(items) - len(shown)
    if hidden:
        lines.append(f"  ... and {hidden} more. Add --all to see everything.")
    return lines


def count(number: int, one: str, many: str | None = None) -> str:
    return f"{number} {one if number == 1 else many or one + 's'}"


def _mark(certainty: Certainty) -> str:
    return "  (unsure)" if certainty is Certainty.UNSURE else ""


def safe_text(lines: Iterable[str]) -> str:
    """Join lines. A strange file name must not be able to control the terminal."""
    return "\n".join(
        "".join(
            letter if letter.isprintable() else ascii(letter)[1:-1] for letter in line
        )
        for line in lines
    )
