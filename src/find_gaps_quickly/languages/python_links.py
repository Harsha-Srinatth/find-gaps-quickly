"""Connects Python imports to the files they point to.

Python looks for a module in several start folders, and which ones depends on
how the program is started. We cannot see that from the code, so we use the
usual start folders and mark a link as unsure when the answer is not clear.
"""

import sys
from collections import defaultdict
from collections.abc import Iterable, Sequence
from pathlib import PurePosixPath

from find_gaps_quickly.languages.base import LinkResult
from find_gaps_quickly.models import (
    Certainty,
    Import,
    Link,
    MissingImport,
    Symbol,
)

# A folder as its parts: "src/shop" is ("src", "shop"), the repository is ().
Folder = tuple[str, ...]

# Python nearly always looks here: the repository folder, and "src" inside it.
USUAL_START_FOLDERS: tuple[Folder, ...] = ((), ("src",))


def find_links(
    paths: Sequence[str], symbols: Sequence[Symbol], imports: Sequence[Import]
) -> LinkResult:
    """Find the files behind each import, and the imports with no file."""
    finder = _FileFinder(paths, symbols, imports)
    links: dict[tuple[str, int, str], Link] = {}
    missing = []
    for item in imports:
        targets, problem = finder.find(item)
        if problem:
            missing.append(
                MissingImport(
                    location=item.location, module=item.module, reason=problem
                )
            )
        for target, certainty in targets.items():
            if target == item.location.path:
                continue  # a file does not depend on itself
            key = (item.location.path, item.location.line, target)
            links[key] = Link(
                location=item.location, target=target, certainty=certainty
            )
    return LinkResult(
        links=tuple(link for _, link in sorted(links.items())),
        missing=tuple(missing),
    )


class _FileFinder:
    """Knows every Python file, so it can look up what an import points to."""

    def __init__(
        self,
        paths: Iterable[str],
        symbols: Iterable[Symbol],
        imports: Iterable[Import],
    ) -> None:
        self._files = set(paths)
        self._folders: set[Folder] = set()
        for path in self._files:
            self._folders.update(_parents(path))
        self._packages = {
            folder
            for folder in self._folders
            if _path(folder, "__init__.py") in self._files
        }
        self._start_folders = self._find_start_folders()
        self._names_in_packages = _names_in_packages(symbols, imports)

    def _find_start_folders(self) -> dict[str, set[Folder]]:
        """For each first name, such as "shop", list the folders that hold it.

        A package is not a start folder: with shop/__init__.py, Python knows
        shop/cart.py as "shop.cart" and not as "cart". We still look in the
        usual folders, because some projects have an unneeded __init__.py there.
        """
        result = defaultdict(set)
        for path in self._files:
            for folder in _parents(path):
                if folder in self._packages and folder not in USUAL_START_FOLDERS:
                    continue
                name = PurePosixPath(path).parts[len(folder)]
                result[name.removesuffix(".py")].add(folder)
        return result

    def find(self, item: Import) -> tuple[dict[str, Certainty], str | None]:
        """Return the files an import needs, or the reason none was found."""
        if item.module.startswith("."):
            return self._find_relative(item)
        return self._find_absolute(item)

    def _find_relative(self, item: Import) -> tuple[dict[str, Certainty], str | None]:
        """Relative imports start from the file itself, so there is one answer."""
        name = item.module.lstrip(".")
        folders_up = len(item.module) - len(name) - 1
        folder = _folder_of(item.location.path)
        if folders_up > len(folder):
            return {}, "goes above the repository folder"
        start = folder[: len(folder) - folders_up]
        targets = self._look_in(start, _split(name), item)
        return targets, None if targets else "no matching file in the repository"

    def _find_absolute(self, item: Import) -> tuple[dict[str, Certainty], str | None]:
        parts = _split(item.module)
        first = parts[0]
        importer = _folder_of(item.location.path)

        clear = {(), *(set(USUAL_START_FOLDERS) - self._packages)}
        if importer in self._packages:
            clear.add(self._start_folder_of_package(importer))
        # A program started from its own folder can also import its neighbours.
        likely = clear | set(USUAL_START_FOLDERS) | {importer}

        starts = self._start_folders.get(first, set())
        found = {
            start: targets
            for start in starts & likely
            if (targets := self._look_in(start, parts, item))
        }
        is_clear = len(found) == 1 and found.keys() <= clear and not _is_built_in(first)
        if not found and not _is_built_in(first):
            found = {
                start: targets
                for start in starts - likely
                if self._could_be_a_start(start, first, importer)
                and (targets := self._look_in(start, parts, item))
            }

        result: dict[str, Certainty] = {}
        for targets in found.values():
            result.update(targets)
        if result:
            if not is_clear:
                result = dict.fromkeys(result, Certainty.UNSURE)
            return result, None

        belongs_here = any(self._file(start, [first]) for start in starts & clear)
        if belongs_here and not _is_built_in(first):
            return {}, "no matching file in the repository"
        return {}, None  # a package from outside the repository

    def _start_folder_of_package(self, folder: Folder) -> Folder:
        while folder in self._packages and folder:
            folder = folder[:-1]
        return folder

    def _could_be_a_start(self, start: Folder, first: str, importer: Folder) -> bool:
        """Avoid linking "import click" to an unrelated examples/click.py."""
        is_package = (*start, first) in self._packages
        is_above_importer = importer[: len(start)] == start
        return is_package or is_above_importer

    def _look_in(
        self, start: Folder, parts: Sequence[str], item: Import
    ) -> dict[str, Certainty]:
        """Look for a module, and the names imported from it, in one start folder."""
        module_file = self._file(start, parts)
        folder = (*start, *parts)
        # With both shop.py and a plain folder shop, Python uses shop.py.
        is_folder = folder in self._folders and (
            module_file is None or _path(folder, "__init__.py") == module_file
        )
        targets: dict[str, Certainty] = {}
        for name in item.names or ("",):
            # In "from shop import cart", cart can be the file shop/cart.py.
            submodule = self._file(folder, [name]) if is_folder and name else None
            if submodule is None:
                if module_file:
                    targets.setdefault(module_file, item.certainty)
            elif name in self._names_in_packages.get(folder, ()):
                # shop/__init__.py also has something called cart.
                targets[submodule] = Certainty.UNSURE
                if module_file:
                    targets[module_file] = Certainty.UNSURE
            else:
                targets.setdefault(submodule, item.certainty)
        return targets

    def _file(self, start: Folder, parts: Sequence[str]) -> str | None:
        """Python prefers the package shop/__init__.py over the file shop.py."""
        folder = (*start, *parts)
        options = [_path(folder, "__init__.py")]
        if parts:
            options.append(_path(folder[:-1], f"{parts[-1]}.py"))
        return next((path for path in options if path in self._files), None)


def _names_in_packages(
    symbols: Iterable[Symbol], imports: Iterable[Import]
) -> dict[Folder, set[str]]:
    """The names each __init__.py defines, or imports from another module."""
    result = defaultdict(set)
    for symbol in symbols:
        if symbol.location.path.endswith("__init__.py") and "." not in symbol.name:
            result[_folder_of(symbol.location.path)].add(symbol.name)
    for item in imports:
        # "from . import cart" gives the file itself, so there is no doubt.
        if item.location.path.endswith("__init__.py") and item.module != ".":
            result[_folder_of(item.location.path)].update(item.names)
    return result


def _is_built_in(name: str) -> bool:
    """Whether Python itself comes with a module of this name, such as "json"."""
    return name in sys.stdlib_module_names


def _parents(path: str) -> list[Folder]:
    """Every folder that contains this file, from the repository folder down."""
    folder = _folder_of(path)
    return [folder[:length] for length in range(len(folder) + 1)]


def _folder_of(path: str) -> Folder:
    return PurePosixPath(path).parts[:-1]


def _split(module: str) -> list[str]:
    return module.split(".") if module else []


def _path(folder: Folder, file_name: str) -> str:
    return "/".join((*folder, file_name))
