"""Checks on the size and shape of source code that Ruff does not cover.

Each check reads one parsed module and yields the line and description of every problem.
"""

from __future__ import annotations

import ast
import io
import tokenize
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

# AGENTS.md Section 5.4: a function should fit on one screen.
MAX_FUNCTION_LINES = 35
# AGENTS.md Section 5.4: a longer module usually has more than one responsibility.
MAX_MODULE_LINES = 350
# AGENTS.md Section 5.4: deeper code is hard to follow and should become a function.
MAX_NESTING = 3

# Records live in the engine. Screens may keep changing state in a dataclass.
RECORD_LAYER = "engine/"

# The only way to create a logger for messages. Other names would not be checked.
LOGGER_LINE = "LOG = logging.getLogger(__name__)"
# Where each logging call takes its message. `log` takes the level first.
LOG_MESSAGE_POSITIONS = {
    "debug": 0,
    "info": 0,
    "warning": 0,
    "error": 0,
    "exception": 0,
    "critical": 0,
    "fatal": 0,
    "log": 1,
}

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef
Problem = tuple[int, str]

BLOCKS = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.With,
    ast.AsyncWith,
    ast.Try,
    ast.TryStar,
    ast.Match,
)

# Tokens that carry no code. Every other token marks its lines as code.
NON_CODE_TOKENS = frozenset(
    {
        tokenize.COMMENT,
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.ENDMARKER,
    }
)


@dataclass(frozen=True)
class SourceModule:
    """One parsed source file."""

    path: str
    lines: tuple[str, ...]
    tree: ast.Module


def load_module(path: Path, package_root: Path) -> SourceModule:
    """Read and parse one file, and record its path relative to the package."""
    source = path.read_text(encoding="utf-8")
    return SourceModule(
        path=path.relative_to(package_root).as_posix(),
        # StringIO splits lines the same way the tokenizer does, unlike str.splitlines().
        lines=tuple(io.StringIO(source)),
        tree=ast.parse(source),
    )


def load_package(package_root: Path) -> list[SourceModule]:
    """Load every Python file under a folder, in a fixed order.

    Raises:
        ValueError: If the folder holds no Python files, because a wrong path must not pass.
    """
    paths = sorted(package_root.rglob("*.py"))
    if not paths:
        raise ValueError(f"No Python files found under {package_root}")
    return [load_module(path, package_root) for path in paths]


def code_line_numbers(module: SourceModule) -> set[int]:
    """Return the numbers of all lines that hold code.

    Reading tokens keeps a `#` line inside a multi-line string from counting as a comment.
    """
    numbers: set[int] = set()
    for token in tokenize.generate_tokens(iter(module.lines).__next__):
        if token.type not in NON_CODE_TOKENS:
            numbers.update(range(token.start[0], token.end[0] + 1))
    return {number for number in numbers if module.lines[number - 1].strip()}


def body_line_numbers(function: FunctionNode) -> set[int]:
    """Return the line numbers of a function's body without its docstring."""
    first = function.body[0]
    # A decorated inner function starts at its first decorator, not at its `def` line.
    decorators = getattr(first, "decorator_list", [])
    start = min([first.lineno, *(decorator.lineno for decorator in decorators)])
    numbers = set(range(start, (function.end_lineno or start) + 1))
    if ast.get_docstring(function, clean=False) is not None:
        numbers -= set(range(first.lineno, (first.end_lineno or first.lineno) + 1))
    return numbers


def check_function_size(module: SourceModule) -> Iterator[Problem]:
    """Find functions and methods with too many lines of code."""
    code_lines = code_line_numbers(module)
    for node in ast.walk(module.tree):
        if not isinstance(node, FunctionNode):
            continue
        size = len(body_line_numbers(node) & code_lines)
        if size > MAX_FUNCTION_LINES:
            yield node.lineno, f"{node.name} has {size} lines (max {MAX_FUNCTION_LINES})"


def is_elif(parent: ast.AST, child: ast.AST) -> bool:
    """Tell an `elif` from an `if` that is nested inside an `else` block.

    Python stores both the same way. Only an `elif` starts in the same column as its `if`.
    """
    return (
        isinstance(parent, ast.If)
        and isinstance(child, ast.If)
        and child in parent.orelse
        and child.col_offset == parent.col_offset
    )


def find_deep_blocks(parent: ast.AST, depth: int) -> Iterator[int]:
    """Yield the line of each block that is the first one past the nesting limit."""
    for child in ast.iter_child_nodes(parent):
        child_depth = depth
        if isinstance(child, FunctionNode):
            child_depth = 0
        elif isinstance(child, BLOCKS) and not is_elif(parent, child):
            child_depth = depth + 1
            # Report only the first level past the limit, not every level inside it.
            if child_depth == MAX_NESTING + 1:
                yield child.lineno
        yield from find_deep_blocks(child, child_depth)


def check_nesting(module: SourceModule) -> Iterator[Problem]:
    """Find blocks that are nested too deeply."""
    for line in find_deep_blocks(module.tree, 0):
        yield line, f"block is nested more than {MAX_NESTING} levels deep"


def check_module_size(module: SourceModule) -> Iterator[Problem]:
    """Find modules with too many lines."""
    size = len(module.lines)
    if size > MAX_MODULE_LINES:
        yield MAX_MODULE_LINES + 1, f"module has {size} lines (max {MAX_MODULE_LINES})"


def check_annotations_import(module: SourceModule) -> Iterator[Problem]:
    """Find modules without `from __future__ import annotations`."""
    imported = {
        alias.name
        for node in module.tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "__future__"
        for alias in node.names
    }
    if "annotations" not in imported:
        yield 1, "missing 'from __future__ import annotations'"


def is_mutable_dataclass(decorator: ast.expr) -> bool:
    """Return True for a dataclass decorator without a literal `frozen=True`."""
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    name = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", None)
    if name != "dataclass":
        return False
    keywords = decorator.keywords if isinstance(decorator, ast.Call) else []
    return not any(
        keyword.arg == "frozen"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is True
        for keyword in keywords
    )


def check_frozen_records(module: SourceModule) -> Iterator[Problem]:
    """Find engine dataclasses that can be changed after they are created."""
    if not module.path.startswith(RECORD_LAYER):
        return
    for node in ast.walk(module.tree):
        if isinstance(node, ast.ClassDef) and any(map(is_mutable_dataclass, node.decorator_list)):
            yield node.lineno, f"dataclass {node.name} needs frozen=True"


def last_name(node: ast.AST) -> str | None:
    """Return the last part of a name, such as `getLogger` for `logging.getLogger`."""
    return getattr(node, "attr", None) or getattr(node, "id", None)


def is_new_logger(node: ast.AST | None) -> bool:
    """Return True for a call to `getLogger`."""
    return isinstance(node, ast.Call) and last_name(node.func) == "getLogger"


def is_unchecked_logger(node: ast.AST) -> bool:
    """Return True when a logger is stored in any way except `LOGGER_LINE`."""
    if not isinstance(node, ast.Assign | ast.AnnAssign | ast.NamedExpr):
        return False
    return is_new_logger(node.value) and ast.unparse(node) != LOGGER_LINE


def is_log_call(node: ast.Call) -> bool:
    """Return True for a call that writes a log message."""
    if not isinstance(node.func, ast.Attribute) or node.func.attr not in LOG_MESSAGE_POSITIONS:
        return False
    logger = node.func.value
    return last_name(logger) in {"LOG", "logging"} or is_new_logger(logger)


def has_literal_message(node: ast.Call) -> bool:
    """Return True when the message of a log call is plain text in the source code."""
    position = LOG_MESSAGE_POSITIONS[last_name(node.func) or ""]
    messages = [word.value for word in node.keywords if word.arg == "msg"]
    messages += node.args[position : position + 1]
    return any(isinstance(item, ast.Constant) and isinstance(item.value, str) for item in messages)


def check_log_messages(module: SourceModule) -> Iterator[Problem]:
    """Find log messages that could hold customer data, and loggers that escape this check."""
    for node in ast.walk(module.tree):
        if isinstance(node, ast.Call) and is_log_call(node) and not has_literal_message(node):
            yield node.lineno, "log message must be literal text; pass values as arguments"
        elif is_unchecked_logger(node):
            yield node.lineno, f"create a logger only with {LOGGER_LINE}"


CHECKS: tuple[Callable[[SourceModule], Iterator[Problem]], ...] = (
    check_function_size,
    check_nesting,
    check_module_size,
    check_annotations_import,
    check_frozen_records,
    check_log_messages,
)


def find_shape_violations(package_root: Path) -> list[str]:
    """Run every shape check on a package.

    Args:
        package_root: Folder that holds the package's source files.

    Returns:
        One `<relative path>:<line>: <problem>` message per violation.

    Raises:
        ValueError: If the folder holds no Python files, because a wrong path must not pass.
    """
    return [
        f"{module.path}:{line}: {problem}"
        for module in load_package(package_root)
        for check in CHECKS
        for line, problem in check(module)
    ]
