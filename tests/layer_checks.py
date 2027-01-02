"""Checks that each Lumara layer imports only what it may use.

The checks read parsed code, so they also see imports that `scripts/check-boundary` misses
because it reads one line at a time.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from shape_checks import SourceModule, load_package

PACKAGE = "lumara"
# Any layer may show the version, for example in an About box.
VERSION_NAME = f"{PACKAGE}.__version__"

# Packages from outside the standard library that the engine may use.
# Adding a name needs a comment that explains why the engine must have it.
ENGINE_ALLOWED_THIRD_PARTY: frozenset[str] = frozenset()


@dataclass(frozen=True)
class LayerRule:
    """What one layer may import. Every name also covers the modules inside it."""

    internal: frozenset[str]
    denied: frozenset[str] = frozenset()
    stdlib_only: bool = False


# Keyed by the first folder or file name under src/lumara/. See AGENTS.md Section 5.4.
LAYER_RULES: Mapping[str, LayerRule] = {
    "engine": LayerRule(
        internal=frozenset({"lumara.engine"}),
        denied=frozenset(
            [
                "tkinter",
                "sqlite3",
                "smtplib",
                "imaplib",
                "poplib",
                "ftplib",
                "socket",
                "ssl",
                "http",
                "urllib.request",
                "subprocess",
                "ctypes",
                "winreg",
            ]
        ),
        stdlib_only=True,
    ),
    "adapters": LayerRule(
        internal=frozenset({"lumara.engine", "lumara.adapters"}),
        denied=frozenset({"tkinter", "tkinterdnd2"}),
    ),
    "ui": LayerRule(
        internal=frozenset({"lumara.engine", "lumara.ui"}),
        # The libraries of `ui-isolation` in .ai/boundary-rules.json, plus direct network use.
        denied=frozenset(
            [
                "sqlite3",
                "sqlalchemy",
                "psycopg",
                "psycopg2",
                "smtplib",
                "imaplib",
                "twilio",
                "reportlab",
                "pypdf",
                "requests",
                "httpx",
                "keyring",
                "socket",
                "http",
                "urllib.request",
            ]
        ),
    ),
    # The composition root connects every layer, so it has no limits.
    "app": LayerRule(internal=frozenset({PACKAGE})),
    # `app.py` gives it everything from the adapters, so that those have only one user.
    "smoke": LayerRule(internal=frozenset({"lumara.engine", "lumara.ui"}), stdlib_only=True),
    "command_line": LayerRule(internal=frozenset(), stdlib_only=True),
    "__main__": LayerRule(internal=frozenset({"lumara.app"}), stdlib_only=True),
    "__init__": LayerRule(internal=frozenset(), stdlib_only=True),
}


@dataclass(frozen=True)
class ImportedName:
    """One imported name. `name` is None when the code does not show what is imported."""

    line: int
    name: str | None


def matches(name: str, modules: frozenset[str]) -> bool:
    """Return True when name is one of the modules or lies inside one.

    Whole parts are compared, so `http` covers `http.client` but not `httpx`.
    """
    return any(name == module or name.startswith(f"{module}.") for module in modules)


def containing_package(path: str) -> list[str]:
    """Return the name parts of the package that a leading dot refers to in this file.

    For `engine/cases.py` and `engine/__init__.py` this is `lumara.engine` in both cases,
    because an `__init__.py` is the package itself and not a module inside it.
    """
    return [PACKAGE, *path.split("/")[:-1]]


def import_base(node: ast.ImportFrom, path: str) -> str | None:
    """Return the full module name of a `from ... import`, or None above the top package."""
    if node.level == 0:
        return node.module
    package = containing_package(path)
    # One dot is the package itself, and each further dot goes up one level.
    kept = len(package) - (node.level - 1)
    if kept < 1:
        return None
    return ".".join([*package[:kept], *([node.module] if node.module else [])])


def dynamic_import_name(node: ast.Call) -> str | None:
    """Return the module named in a dynamic import, or None when it is not plain text."""
    values = [*node.args[:1], *(word.value for word in node.keywords if word.arg == "name")]
    if len(values) != 1 or not isinstance(values[0], ast.Constant):
        return None
    name = values[0].value
    # A leading dot depends on a second argument, so the full name is not certain.
    return name if isinstance(name, str) and not name.startswith(".") else None


def is_dynamic_import(node: ast.Call) -> bool:
    """Return True for calls to `import_module` and `__import__`."""
    called = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
    return called in {"import_module", "__import__"}


def iter_imports(module: SourceModule) -> Iterator[ImportedName]:
    """Yield every import in a module, including those inside functions and conditions."""
    for node in ast.walk(module.tree):
        if isinstance(node, ast.Import):
            yield from (ImportedName(node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = import_base(node, module.path)
            for alias in node.names:
                yield ImportedName(node.lineno, f"{base}.{alias.name}" if base else None)
        elif isinstance(node, ast.Call) and is_dynamic_import(node):
            yield ImportedName(node.lineno, dynamic_import_name(node))
        elif isinstance(node, ast.Attribute) and getattr(node.value, "id", None) == PACKAGE:
            # `import lumara.engine` also makes `lumara.adapters` reachable without an import.
            yield ImportedName(node.lineno, f"{PACKAGE}.{node.attr}")


def find_problem(imported: ImportedName, layer: str, rule: LayerRule) -> str | None:
    """Return what is wrong with one import, or None when the layer may use it."""
    name = imported.name
    if PACKAGE in rule.internal or name == VERSION_NAME:
        return None
    if name is None:
        return f"{layer} has an import that cannot be checked; write the full name as plain text"
    if name == PACKAGE:
        return f"{layer} must import the exact layer it needs instead of plain {PACKAGE}"
    if matches(name, frozenset({PACKAGE})):
        return None if matches(name, rule.internal) else f"{layer} must not import {name}"
    if matches(name, rule.denied):
        return f"{layer} must not import {name}"
    top = name.partition(".")[0]
    allowed = sys.stdlib_module_names | (
        ENGINE_ALLOWED_THIRD_PARTY if layer == "engine" else frozenset()
    )
    if rule.stdlib_only and top not in allowed:
        return f"{layer} may use only the standard library, not {top}"
    return None


def check_layer(module: SourceModule) -> Iterator[tuple[int, str]]:
    """Yield the line and description of every import problem in one module."""
    layer = module.path.split("/")[0].removesuffix(".py")
    rule = LAYER_RULES.get(layer)
    # A new folder must get its own rule, because skipping it would hide every import in it.
    if rule is None:
        yield 1, f"{layer} has no import rule; add an entry to LAYER_RULES in layer_checks.py"
        return
    for imported in iter_imports(module):
        problem = find_problem(imported, layer, rule)
        if problem is not None:
            yield imported.line, problem


def find_layer_violations(package_root: Path) -> list[str]:
    """Check the imports of every module in the package.

    Args:
        package_root: The `lumara` package folder, or a folder with the same layout.

    Returns:
        One `<relative path>:<line>: <problem>` message per violation.

    Raises:
        ValueError: If the folder holds no Python files, because a wrong path must not pass.
    """
    return [
        f"{module.path}:{line}: {problem}"
        for module in load_package(package_root)
        for line, problem in check_layer(module)
    ]
