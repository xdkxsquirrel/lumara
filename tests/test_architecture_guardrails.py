"""Checks that the source code obeys the AGENTS.md limits, and that each check works."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from layer_checks import find_layer_violations
from shape_checks import find_shape_violations

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = REPO_ROOT / "src" / "lumara"

# Every planted module starts with these lines, so its own code starts on line 2.
FUTURE_IMPORT = "from __future__ import annotations\n"

# The lines before and after the body of each kind of block. Each line before it adds an indent.
BLOCK_PARTS: dict[str, tuple[list[str], list[str]]] = {
    "if": (["if x:"], []),
    "for": (["for i in x:"], []),
    "while": (["while x:"], []),
    "with": (["with x:"], []),
    "try": (["try:"], ["except ValueError:", "    pass"]),
    "match": (["match x:", "    case 1:"], []),
    "async for": (["async for i in x:"], []),
    "async with": (["async with x:"], []),
    "except*": (["try:"], ["except* ValueError:", "    pass"]),
}


def indent(lines: Sequence[str], levels: int = 1) -> list[str]:
    """Indent lines by four spaces per level."""
    return ["    " * levels + line for line in lines]


def nested_blocks(kinds: Sequence[str]) -> str:
    """Return an async function with the given blocks inside each other, outermost first."""
    body = ["pass"]
    for kind in reversed(kinds):
        before, after = BLOCK_PARTS[kind]
        body = [*before, *indent(body, len(before)), *after]
    return "\n".join(["async def f(x):", *indent(body)]) + "\n"


def plant(
    root: Path,
    source: str,
    path: str = "ui/planted.py",
    check: Callable[[Path], list[str]] = find_shape_violations,
) -> list[str]:
    """Write one module into a package folder and return the violations found there."""
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")
    return check(root)


CHECKS = [find_shape_violations, find_layer_violations]


@pytest.mark.parametrize("check", CHECKS)
def test_lumara_obeys_every_rule(check: Callable[[Path], list[str]]) -> None:
    """The real package has no violations."""
    assert check(PACKAGE_ROOT) == []


@pytest.mark.parametrize("check", CHECKS)
@pytest.mark.parametrize("folder", [".", "missing"])
def test_folder_without_python_files_is_an_error(
    tmp_path: Path, folder: str, check: Callable[[Path], list[str]]
) -> None:
    """An empty or missing folder raises an error instead of passing."""
    with pytest.raises(ValueError, match="No Python files found"):
        check(tmp_path / folder)


# --- Function size -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "template",
    [
        "def f():\n{body}",
        "async def f():\n{body}",
        "class C:\n    def f(self):\n{body}",
        "def outer():\n    def f():\n{body}",
    ],
    ids=["function", "async", "method", "nested"],
)
def test_function_size_limit(tmp_path: Path, template: str) -> None:
    """35 lines of code pass and 36 fail, in every kind of function."""
    levels = 2 if "    def f" in template else 1

    def source(size: int) -> str:
        """Return a module whose function f has the given number of body lines."""
        body = "\n".join(indent(["x = 1"] * size, levels))
        return FUTURE_IMPORT + template.format(body=body) + "\n"

    # The outer function also holds the line `def f():`, so it is over the limit one line sooner.
    size = 34 if "outer" in template else 35
    assert plant(tmp_path, source(size)) == []
    violations = plant(tmp_path, source(36))
    assert any(text.endswith(": f has 36 lines (max 35)") for text in violations)


def test_docstring_comments_and_blank_lines_do_not_count(tmp_path: Path) -> None:
    """Explaining the code never pushes a function over the limit."""
    extra = ['"""Summary.', "", "More detail.", '"""', "# A comment.", ""]
    body = "\n".join(indent([*extra, *["x = 1"] * 35]))
    assert plant(tmp_path, f"{FUTURE_IMPORT}def f():\n{body}\n") == []


def test_hash_lines_inside_a_string_count_as_code(tmp_path: Path) -> None:
    """A multi-line string counts in full, even where its lines look like comments."""
    body = "\n".join(indent(['x = """', *["# text"] * 34, '"""']))
    violations = plant(tmp_path, f"{FUTURE_IMPORT}def f():\n{body}\n")
    assert violations == ["ui/planted.py:2: f has 36 lines (max 35)"]


def test_decorator_of_a_leading_inner_function_counts(tmp_path: Path) -> None:
    """The decorator line of an inner function belongs to the outer function's body."""
    body = "\n".join(indent(["@wraps", "def g():", *indent(["x = 1"] * 34)]))
    violations = plant(tmp_path, f"{FUTURE_IMPORT}def f():\n{body}\n")
    assert violations == ["ui/planted.py:2: f has 36 lines (max 35)"]


# --- Nesting -----------------------------------------------------------------------------


@pytest.mark.parametrize("kind", BLOCK_PARTS)
def test_nesting_limit_for_every_kind_of_block(tmp_path: Path, kind: str) -> None:
    """Three levels pass and four fail, with each kind of block outermost and innermost."""
    too_deep = ["block is nested more than 3 levels deep"]
    assert plant(tmp_path, FUTURE_IMPORT + nested_blocks([kind, "if", "if"])) == []
    for kinds in ([kind, "if", "if", "if"], ["if", "if", "if", kind]):
        violations = plant(tmp_path, FUTURE_IMPORT + nested_blocks(kinds))
        assert [text.split(": ", 1)[1] for text in violations] == too_deep


def test_nesting_reports_the_line_once(tmp_path: Path) -> None:
    """Six levels give one message, at the first block past the limit."""
    violations = plant(tmp_path, FUTURE_IMPORT + nested_blocks(["if"] * 6))
    assert violations == ["ui/planted.py:6: block is nested more than 3 levels deep"]


def test_elif_chain_is_one_level(tmp_path: Path) -> None:
    """A long `elif` chain passes, and blocks inside it count from the chain's level."""
    chain = ["if x == 0:", "    pass"]
    for number in range(1, 10):
        chain += [f"elif x == {number}:", "    pass"]
    two_deep = ["    if x:", "        if x:", "            pass"]
    source = "\n".join(["def f(x):", *indent([*chain[:-1], *two_deep])]) + "\n"
    assert plant(tmp_path, FUTURE_IMPORT + source) == []
    three_deep = [*two_deep[:-1], "            if x:", "                pass"]
    source = "\n".join(["def f(x):", *indent([*chain[:-1], *three_deep])]) + "\n"
    assert len(plant(tmp_path, FUTURE_IMPORT + source)) == 1


def test_if_inside_else_adds_a_level(tmp_path: Path) -> None:
    """An `if` nested in an `else` block is deeper than an `elif`."""
    inner = ["if x:", "    pass", "else:", "    if x:", "        pass"]
    body = ["if x:", "    if x:", *indent(inner, 2)]
    source = "\n".join(["def f(x):", *indent(body)]) + "\n"
    assert plant(tmp_path, FUTURE_IMPORT + source) == [
        "ui/planted.py:8: block is nested more than 3 levels deep"
    ]


def test_inner_function_starts_again_at_zero(tmp_path: Path) -> None:
    """An inner function gets its own three levels."""
    inner = nested_blocks(["if"] * 3).splitlines()
    source = "\n".join(["def outer(x):", "    if x:", "        if x:", *indent(inner, 3)]) + "\n"
    assert plant(tmp_path, FUTURE_IMPORT + source) == []


# --- Module size, annotations import, and frozen records ---------------------------------


def test_module_size_limit(tmp_path: Path) -> None:
    """350 lines pass and 351 fail."""
    assert plant(tmp_path, FUTURE_IMPORT + "x = 1\n" * 349) == []
    assert plant(tmp_path, FUTURE_IMPORT + "x = 1\n" * 350) == [
        "ui/planted.py:351: module has 351 lines (max 350)"
    ]


@pytest.mark.parametrize("source", ["", '"""Doc."""\n', "from __future__ import division\n"])
def test_missing_annotations_import_is_reported(tmp_path: Path, source: str) -> None:
    """Every module needs the import, including an empty `__init__.py`."""
    assert plant(tmp_path, source, "ui/__init__.py") == [
        "ui/__init__.py:1: missing 'from __future__ import annotations'"
    ]


@pytest.mark.parametrize(
    "decorator",
    [
        "@dataclass",
        "@dataclass()",
        "@dataclass(frozen=False)",
        "@dataclass(frozen=FROZEN)",
        "@dataclass(slots=True)",
        "@dataclasses.dataclass",
        "@dataclasses.dataclass(slots=True)",
    ],
)
def test_mutable_dataclass_is_reported_only_in_the_engine(tmp_path: Path, decorator: str) -> None:
    """The engine needs frozen records, while a screen may keep changing state."""
    source = f"{FUTURE_IMPORT}{decorator}\nclass Customer:\n    name: str\n"
    assert plant(tmp_path, source, "ui/state.py") == []
    assert plant(tmp_path, source, "engine/models/customer.py") == [
        "engine/models/customer.py:3: dataclass Customer needs frozen=True"
    ]


@pytest.mark.parametrize(
    "decorator", ["@dataclass(frozen=True)", "@dataclasses.dataclass(slots=True, frozen=True)"]
)
def test_frozen_dataclass_passes(tmp_path: Path, decorator: str) -> None:
    """A literal `frozen=True` passes in both import styles."""
    source = f"{FUTURE_IMPORT}{decorator}\nclass Customer:\n    name: str\n"
    assert plant(tmp_path, source, "engine/customer.py") == []


# --- Log messages ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "call",
    [
        "LOG.debug(name)",
        "LOG.info(name)",
        "LOG.warning(name)",
        "LOG.error(name)",
        "LOG.exception(error)",
        "LOG.critical(name)",
        "LOG.fatal(name)",
        "LOG.log(logging.INFO, name)",
        "LOG.info(msg=name)",
        "LOG.info(*parts)",
        "LOG.log(*parts)",
        'LOG.info("Saved {}".format(name))',
        'LOG.info("Saved " + name)',
        'LOG.info(f"Saved {name}")',
        "LOG.info(b'Saved')",
        "other.LOG.info(name)",
        "logging.info(name)",
        'logging.getLogger("lumara").info(name)',
        "getLogger(__name__).info(name)",
    ],
)
def test_log_message_must_be_literal_text(tmp_path: Path, call: str) -> None:
    """A message that is not plain text could hold customer data."""
    assert plant(tmp_path, f"{FUTURE_IMPORT}def f(name):\n    {call}\n") == [
        "ui/planted.py:3: log message must be literal text; pass values as arguments"
    ]


@pytest.mark.parametrize(
    "line",
    [
        "logger = logging.getLogger(__name__)",
        "self.log = logging.getLogger(__name__)",
        "LOG = logging.getLogger(name)",
        'LOG = logging.getLogger("lumara")',
        "LOG = logging.getLogger()",
        "LOG: logging.Logger = logging.getLogger(__name__)",
        "print(log := logging.getLogger(__name__))",
    ],
)
def test_logger_must_be_created_in_one_way(tmp_path: Path, line: str) -> None:
    """Under another name, the messages would not be checked."""
    assert plant(tmp_path, f"{FUTURE_IMPORT}{line}\n") == [
        "ui/planted.py:2: create a logger only with LOG = logging.getLogger(__name__)"
    ]


@pytest.mark.parametrize(
    "line",
    [
        "LOG = logging.getLogger(__name__)",
        'LOG.info("Saved %s", record_id)',
        'LOG.info("Saved " "%s", record_id)',
        'LOG.log(logging.INFO, "Saved %s", record_id)',
        'LOG.info(msg="Started")',
        "LOG.setLevel(level)",
        'logging.getLogger("lumara").addHandler(handler)',
        "math.log(value)",
        "parser.error(text)",
    ],
)
def test_allowed_logging_code_passes(tmp_path: Path, line: str) -> None:
    """Literal messages pass, and so do calls that do not write to a log."""
    assert plant(tmp_path, f"{FUTURE_IMPORT}{line}\n") == []


# --- Imports between layers --------------------------------------------------------------

UNCHECKABLE = "has an import that cannot be checked; write the full name as plain text"


def boundary_libraries(boundary_name: str) -> list[str]:
    """Return the outside libraries that .ai/boundary-rules.json forbids for one boundary."""
    config = json.loads((REPO_ROOT / ".ai" / "boundary-rules.json").read_text(encoding="utf-8"))
    (boundary,) = [item for item in config["boundaries"] if item["name"] == boundary_name]
    libraries: list[str] = []
    for rule in boundary["forbiddenPatterns"]:
        # Patterns for outside libraries look like `(from|import)\s+(first|second)\b`.
        found = re.fullmatch(r"\^\\s\*\(from\|import\)\\s\+\(([\w|]+)\)\\b", rule["pattern"])
        libraries.extend(found.group(1).split("|") if found else [])
    return libraries


@pytest.mark.parametrize(
    ("path", "source", "problem"),
    [
        ("engine/a.py", "import os, sqlite3", "1: engine must not import sqlite3"),
        (
            "engine/a.py",
            "from lumara import (\n    adapters,\n)",
            "1: engine must not import lumara.adapters",
        ),
        (
            "engine/a.py",
            'import importlib\nimportlib.import_module("sqlite3")',
            "2: engine must not import sqlite3",
        ),
        (
            "engine/a.py",
            '__import__("lumara.adapters")',
            "1: engine must not import lumara.adapters",
        ),
        ("engine/a.py", "import socket", "1: engine must not import socket"),
        ("engine/a.py", "import urllib.request", "1: engine must not import urllib.request"),
        ("engine/a.py", "from urllib import request", "1: engine must not import urllib.request"),
        (
            "adapters/a.py",
            "from lumara.ui import theme",
            "1: adapters must not import lumara.ui.theme",
        ),
        ("adapters/a.py", "import lumara.app", "1: adapters must not import lumara.app"),
    ],
)
def test_imports_missed_by_the_boundary_script_are_reported(
    tmp_path: Path, path: str, source: str, problem: str
) -> None:
    """Every import known to slip past scripts/check-boundary is caught here."""
    assert plant(tmp_path, source, path, find_layer_violations) == [f"{path}:{problem}"]


@pytest.mark.parametrize(
    ("path", "source", "problem"),
    [
        ("engine/a.py", "from ..ui import theme", "engine must not import lumara.ui.theme"),
        ("engine/a.py", "from .. import adapters", "engine must not import lumara.adapters"),
        ("engine/__init__.py", "from .. import ui", "engine must not import lumara.ui"),
        ("engine/m/__init__.py", "from ... import ui", "engine must not import lumara.ui"),
        ("engine/a.py", "from .... import x", f"engine {UNCHECKABLE}"),
        (
            "engine/a.py",
            "import requests",
            "engine may use only the standard library, not requests",
        ),
        ("engine/a.py", "import lumara", "engine must import the exact layer"),
        ("adapters/a.py", "import lumara", "adapters must import the exact layer"),
        ("adapters/a.py", "from tkinter import ttk", "adapters must not import tkinter.ttk"),
        ("ui/a.py", "import lumara", "ui must import the exact layer"),
        ("ui/a.py", "from http import client", "ui must not import http.client"),
        ("ui/a.py", "from lumara import *", "ui must not import lumara.*"),
        ("__main__.py", "import lumara.engine", "__main__ must not import lumara.engine"),
        ("__init__.py", "from . import engine", "__init__ must not import lumara.engine"),
        ("smoke.py", "from lumara import adapters", "smoke must not import lumara.adapters"),
        ("smoke.py", "import lumara.app", "smoke must not import lumara.app"),
        ("command_line.py", "import lumara.ui", "command_line must not import lumara.ui"),
        ("packs/a.py", "", "packs has no import rule; add an entry to LAYER_RULES"),
        ("helpers.py", "", "helpers has no import rule; add an entry to LAYER_RULES"),
    ],
)
def test_forbidden_import_is_reported(tmp_path: Path, path: str, source: str, problem: str) -> None:
    """Relative, outside, and unnamed imports follow the same rules in every layer."""
    (violation,) = plant(tmp_path, source, path, find_layer_violations)
    assert violation.startswith(f"{path}:1: {problem}")


@pytest.mark.parametrize(
    "source",
    [
        "if TYPE_CHECKING:\n    from lumara.adapters import database",
        "def load():\n    from lumara.adapters import database",
        "import lumara.engine\nlumara.adapters.database.connect()",
    ],
    ids=["type-checking", "inside-function", "through-package-name"],
)
def test_hidden_use_of_adapters_is_reported(tmp_path: Path, source: str) -> None:
    """A screen cannot reach the adapters through a less visible import."""
    (violation,) = plant(tmp_path, source, "ui/a.py", find_layer_violations)
    assert violation.startswith("ui/a.py:2: ui must not import lumara.adapters")


@pytest.mark.parametrize(
    "call",
    [
        "import_module(name)",
        'importlib.import_module(f"lumara.{name}")',
        'import_module(".database", package="lumara.adapters")',
        "__import__(name=module)",
        "import_module()",
    ],
)
def test_dynamic_import_without_plain_name_is_reported(tmp_path: Path, call: str) -> None:
    """A dynamic import that cannot be read is a violation, not a pass."""
    assert plant(tmp_path, call, "ui/a.py", find_layer_violations) == [
        f"ui/a.py:1: ui {UNCHECKABLE}"
    ]


@pytest.mark.parametrize("path", ["engine/a.py", "ui/a.py", "__main__.py", "__init__.py"])
def test_only_app_may_import_adapters(tmp_path: Path, path: str) -> None:
    """Every layer except the composition root is refused."""
    source = "from lumara.adapters import database"
    assert plant(tmp_path, source, "app.py", find_layer_violations) == []
    assert len(plant(tmp_path, source, path, find_layer_violations)) == 1


@pytest.mark.parametrize(
    ("layer", "library"),
    [
        (layer, library)
        for layer in ("engine", "ui")
        for library in boundary_libraries(f"{layer}-isolation")
    ],
)
def test_libraries_in_boundary_rules_are_refused_here_too(
    tmp_path: Path, layer: str, library: str
) -> None:
    """The two sets of rules cannot drift apart."""
    path = f"{layer}/a.py"
    assert len(plant(tmp_path, f"import {library}", path, find_layer_violations)) == 1


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("ui/a.py", "import tkinter\nfrom lumara.engine import cases\nfrom . import theme"),
        ("ui/a.py", "import http_tools\nimport urllib.parse"),
        ("adapters/a.py", "import sqlite3, sqlalchemy\nfrom lumara.engine.ports import Clock"),
        ("app.py", "import tkinter, sqlite3\nimport lumara\nfrom lumara import adapters, ui"),
        ("app.py", "import_module(name)"),
        ("__main__.py", "from lumara.app import main"),
        ("engine/a.py", "import datetime\nfrom . import adapters"),
        # The same text reaches lumara.engine here and lumara itself in engine/a.py.
        ("engine/m/__init__.py", "from .. import adapters"),
        *(
            (path, "from lumara import __version__")
            for path in ("engine/a.py", "adapters/a.py", "ui/a.py", "app.py", "__main__.py")
        ),
    ],
)
def test_allowed_imports_pass(tmp_path: Path, path: str, source: str) -> None:
    """Each layer can use what its rule allows."""
    assert plant(tmp_path, source, path, find_layer_violations) == []
