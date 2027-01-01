"""Checks that the source code obeys the AGENTS.md limits, and that each check works."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from shape_checks import find_shape_violations

PACKAGE_ROOT = Path(__file__).resolve().parents[1] / "src" / "lumara"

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


def plant(root: Path, source: str, path: str = "ui/planted.py") -> list[str]:
    """Write one module into a package folder and return the violations found there."""
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")
    return find_shape_violations(root)


def test_lumara_obeys_every_shape_limit() -> None:
    """The real package has no violations."""
    assert find_shape_violations(PACKAGE_ROOT) == []


@pytest.mark.parametrize("folder", [".", "missing"])
def test_folder_without_python_files_is_an_error(tmp_path: Path, folder: str) -> None:
    """An empty or missing folder raises an error instead of passing."""
    with pytest.raises(ValueError, match="No Python files found"):
        find_shape_violations(tmp_path / folder)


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
