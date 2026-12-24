"""Reads functions, classes and imports from Python files.

tree-sitter turns the code into a tree. We never run the code we read.
"""

import ast
import io
import tokenize
from collections.abc import Sequence

import tree_sitter_python
from tree_sitter import Language, Node, Parser, Query, QueryCursor

from find_gaps_quickly.languages.base import (
    FileFacts,
    LinkResult,
    UnreadableCodeError,
)
from find_gaps_quickly.languages.python_links import find_links
from find_gaps_quickly.models import (
    Certainty,
    Import,
    Location,
    Symbol,
    SymbolKind,
)

_PYTHON = Language(tree_sitter_python.language())

# The parts of the tree we need. The word after "@" is the name we give each match.
_FACTS = Query(
    _PYTHON,
    """
    [(function_definition) (class_definition)] @definition

    [
      (import_statement)
      (import_from_statement)
      (future_import_statement)
    ] @import

    (call
      function: [
        (identifier) @called
        (attribute attribute: (identifier) @called)
      ]
      (#any-of? @called "import_module" "__import__")) @dynamic_import
    """,
)

_DYNAMIC_IMPORTS = {"importlib.import_module", "import_module", "__import__"}


class PythonReader:
    language = "python"
    extensions = frozenset({".py"})
    version = 1

    def read(self, path: str, code: bytes) -> FileFacts:
        text = _to_text(code)
        # tree-sitter needs UTF-8, but a Python file may name another encoding.
        tree = Parser(_PYTHON).parse(text.encode())
        has_error = tree.root_node.has_error
        # After a syntax error, tree-sitter guesses how the rest fits together.
        certainty = Certainty.UNSURE if has_error else Certainty.CERTAIN

        found = QueryCursor(_FACTS).captures(tree.root_node)
        symbols = _read_definitions(found.get("definition", []), path, certainty)
        imports = [
            item
            for node in found.get("import", [])
            for item in _read_import(node, path, certainty)
        ]
        imports += [
            item
            for node in found.get("dynamic_import", [])
            if (item := _read_dynamic_import(node, path))
        ]
        return FileFacts(
            symbols=tuple(symbols),
            imports=tuple(sorted(imports, key=lambda fact: fact.location.line)),
            has_syntax_error=has_error,
            text=text,
        )

    def link(
        self, paths: Sequence[str], symbols: Sequence[Symbol], imports: Sequence[Import]
    ) -> LinkResult:
        return find_links(paths, symbols, imports)


def _to_text(code: bytes) -> str:
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(code).readline)
        text = code.decode(encoding)
    except (SyntaxError, UnicodeDecodeError, LookupError) as error:
        raise UnreadableCodeError(f"not readable as text: {error}") from error
    # Python accepts all three line endings, but tree-sitter only counts "\n".
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _read_definitions(
    nodes: list[Node], path: str, certainty: Certainty
) -> list[Symbol]:
    """Name every function, class and method, such as "Cart.total".

    Goes through the file once from top to bottom, and remembers which
    definitions we are still inside of.
    """
    symbols = []
    inside: list[tuple[Node, str]] = []  # outer definitions and their full names
    for node in sorted(nodes, key=lambda node: node.start_byte):
        while inside and inside[-1][0].end_byte <= node.start_byte:
            inside.pop()  # that definition has ended

        name_node = node.child_by_field_name("name")
        name = _text(name_node) if name_node else ""
        if not name:
            continue  # broken code such as "def ():"

        owner, owner_name = inside[-1] if inside else (None, "")
        full_name = f"{owner_name}.{name}" if owner else name
        inside.append((node, full_name))

        if node.type == "class_definition":
            kind = SymbolKind.CLASS
        elif owner and owner.type == "class_definition":
            kind = SymbolKind.METHOD
        else:
            kind = SymbolKind.FUNCTION
        symbols.append(
            Symbol(
                name=full_name,
                kind=kind,
                location=_location(node, path),
                certainty=certainty,
            )
        )
    return symbols


def _read_import(node: Node, path: str, certainty: Certainty) -> list[Import]:
    names = [
        name for item in node.children_by_field_name("name") if (name := _dotted(item))
    ]
    location = _location(node, path)

    if node.type == "import_statement":
        # "import a, b" is two separate imports.
        return [
            Import(module=name, names=(), location=location, certainty=certainty)
            for name in names
        ]

    if node.type == "future_import_statement":
        module = "__future__"
    else:
        module_node = node.child_by_field_name("module_name")
        module = _dotted(module_node) if module_node else ""
    if any(child.type == "wildcard_import" for child in node.children):
        names = ["*"]
    if not module or not names:
        return []  # broken code such as "from import x"
    return [
        Import(
            module=module,
            names=tuple(names),
            location=location,
            certainty=certainty,
        )
    ]


def _read_dynamic_import(node: Node, path: str) -> Import | None:
    """Read calls such as import_module("shop.cart").

    These are always unsure: we see the call, but not whether it runs. If the
    module name is not written as plain text, we cannot know it.
    """
    function = node.child_by_field_name("function")
    arguments = node.child_by_field_name("arguments")
    if _text(function) not in _DYNAMIC_IMPORTS or not arguments.named_children:
        return None
    first = arguments.named_children[0]
    if first.type != "string":
        return None
    try:
        module = ast.literal_eval(_text(first))
    except (ValueError, SyntaxError):
        return None  # an f-string, for example
    if not isinstance(module, str) or not _is_module_name(module):
        return None
    return Import(
        module=module,
        names=(),
        location=_location(node, path),
        certainty=Certainty.UNSURE,
    )


def _is_module_name(text: str) -> bool:
    return all(part.isidentifier() for part in text.lstrip(".").split("."))


def _dotted(node: Node) -> str:
    """Return a module name such as "shop.cart" or "..cart", without spaces."""
    if node.type == "aliased_import":  # "shop.cart as c"
        node = node.child_by_field_name("name")
    if node.type == "relative_import":  # dots, then an optional name
        return "".join(
            _text(child).replace(" ", "")
            if child.type == "import_prefix"
            else _dotted(child)
            for child in node.children
        )
    return ".".join(_text(child) for child in node.named_children if child.text)


def _text(node: Node) -> str:
    return node.text.decode()


def _location(node: Node, path: str) -> Location:
    return Location(path=path, line=node.start_point.row + 1)
