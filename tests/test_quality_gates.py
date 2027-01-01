"""Breaks each Ruff, Mypy, and boundary rule on purpose, to prove that the tools catch it.

A rule that is switched off or loosened in the configuration makes a test here fail.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BOUNDARY_CONFIG = Path(".ai") / "boundary-rules.json"

# Each tool finishes in seconds. This leaves room for a busy CI machine with empty caches.
TOOL_TIMEOUT_SECONDS = 120

HEADER = '"""Planted module."""\n\nfrom __future__ import annotations\n\n'


def function(body: Sequence[str], parameters: str = "x: int") -> str:
    """Return a module with one documented, typed function that holds the given body."""
    lines = [f"def f({parameters}) -> int:", '    """Planted function."""']
    return HEADER + "\n" + "\n".join([*lines, *(f"    {line}" for line in body)]) + "\n"


def with_branches(pairs: int, singles: int) -> str:
    """Return a function with `if`/`else` pairs (two branches each) and single `if` blocks.

    Each `if` adds one to the complexity, which starts at one. An `else` adds only a branch.
    """
    body = ["y = 0"]
    for number in range(pairs):
        body += [f"if x == {number}:", "    y += 1", "else:", "    y -= 1"]
    for number in range(singles):
        body += [f"if x > {number}:", "    y += 2"]
    return function([*body, "return y"])


def with_parameters(count: int) -> str:
    """Return a function with the given number of parameters."""
    names = [f"p{number}" for number in range(count)]
    return function([f"return {' + '.join(names)}"], ", ".join(f"{name}: int" for name in names))


# For each entry of the Ruff `select` list: the exact rule that the sample breaks, and the sample.
RUFF_SAMPLES: dict[str, tuple[str, str]] = {
    "E": ("E501", HEADER + f'X = "{"a" * 95}"\n'),
    "W": ("W291", HEADER + "X = 1 \n"),
    "F": ("F401", HEADER + "import os\n"),
    "I": ("I001", HEADER + "import sys\nimport os\n\nX = (os, sys)\n"),
    "B": ("B006", function(["return len(x)"], "x: list[int] = []")),
    "UP": ("UP012", HEADER + 'X = "a".encode("utf-8")\n'),
    "SIM": ("SIM115", function(['handle = open("a")', "return len(handle.read()) + x"])),
    "C901": ("C901", with_branches(pairs=0, singles=8)),
    "PLR0912": ("PLR0912", with_branches(pairs=4, singles=1)),
    "PLR0913": ("PLR0913", with_parameters(6)),
    "D": ("D103", HEADER + "\ndef f() -> int:\n    return 1\n"),
    "G": ("G004", HEADER + 'import logging\n\nX = 1\nlogging.getLogger(__name__).info(f"{X}")\n'),
}

# For each typing error: the Mypy error code and the code that causes it.
MYPY_SAMPLES: dict[str, tuple[str, str]] = {
    "untyped_function": ("no-untyped-def", "def f(x):\n    return x\n"),
    "wrong_assignment": ("assignment", 'X: int = "a"\n'),
    "bare_list": ("type-arg", "def f(x: list) -> None:\n    print(x)\n"),
}
MYPY_CLEAN = "def f(x: list[int]) -> int:\n    return len(x)\n"

# One line for each forbidden pattern in .ai/boundary-rules.json, as (boundary, layer, line).
BOUNDARY_SAMPLES = (
    ("engine-isolation", "engine", "import tkinter"),
    ("engine-isolation", "engine", "import sqlite3"),
    ("engine-isolation", "engine", "import lumara.adapters"),
    ("engine-isolation", "engine", "from lumara import adapters"),
    ("engine-industry-neutral", "engine", "TAX_YEAR = 1"),
    ("ui-isolation", "ui", "import sqlalchemy"),
    ("ui-isolation", "ui", "import lumara.adapters"),
    ("ui-isolation", "ui", "from lumara import adapters"),
)


def run(command: Sequence[str], source: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run a command in the repository folder and capture its output."""
    return subprocess.run(
        command,
        cwd=REPO_ROOT,
        input=source,
        capture_output=True,
        encoding="utf-8",
        # The Windows console does not always print UTF-8, and only plain names are compared.
        errors="replace",
        timeout=TOOL_TIMEOUT_SECONDS,
        check=False,
    )


# --- Ruff --------------------------------------------------------------------------------


def ruff_codes(source: str) -> list[str]:
    """Return the codes that Ruff reports for source text placed in the engine layer."""
    options = ["--output-format", "json", "--stdin-filename", "src/lumara/engine/planted.py", "-"]
    result = run([sys.executable, "-m", "ruff", "check", *options], source)
    codes = [item["code"] for item in json.loads(result.stdout)]
    # The exit code is what stops CI, so it must agree with the report.
    assert result.returncode == (1 if codes else 0), result.stderr
    return codes


def test_every_selected_ruff_rule_has_a_sample() -> None:
    """Adding or removing a rule in pyproject.toml needs the same change here."""
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        selected = tomllib.load(handle)["tool"]["ruff"]["lint"]["select"]
    assert sorted(selected) == sorted(RUFF_SAMPLES)


@pytest.mark.parametrize("rule", RUFF_SAMPLES)
def test_ruff_reports_planted_violation(rule: str) -> None:
    """Each sample breaks exactly one rule, and Ruff reports that rule."""
    code, source = RUFF_SAMPLES[rule]
    assert ruff_codes(source) == [code]


def test_ruff_reports_bare_except() -> None:
    """A bare `except:` that hides an error is refused."""
    # Ruff accepts a bare `except:` that raises the error again, so this one must not.
    body = ["try:", "    return x", "except:", "    print(x)", "return 0"]
    assert ruff_codes(function(body)) == ["E722"]


@pytest.mark.parametrize(
    "source",
    [
        with_branches(pairs=0, singles=7),
        with_branches(pairs=4, singles=0),
        with_parameters(5),
    ],
    ids=["complexity-8", "branches-8", "parameters-5"],
)
def test_ruff_accepts_code_exactly_at_a_limit(source: str) -> None:
    """The samples above are one over each limit, and these are exactly at it."""
    assert ruff_codes(source) == []


@pytest.mark.parametrize(("source", "exit_code"), [("x = 1\n", 0), ("x=1\n", 1)])
def test_ruff_format_check_refuses_bad_formatting(source: str, exit_code: int) -> None:
    """The format check passes formatted code and refuses anything else."""
    options = ["format", "--check", "--stdin-filename", "src/lumara/planted.py", "-"]
    assert run([sys.executable, "-m", "ruff", *options], source).returncode == exit_code


# --- Mypy --------------------------------------------------------------------------------


def mypy_errors(folder: Path, samples: dict[str, str]) -> set[tuple[str, str]]:
    """Write one file per sample, run Mypy once, and return (sample name, error code) pairs."""
    sources = folder / "samples"
    sources.mkdir()
    for name, source in samples.items():
        (sources / f"{name}.py").write_text(source, encoding="utf-8")
    options = ["--config-file", "pyproject.toml", "--cache-dir", str(folder / "cache")]
    result = run([sys.executable, "-m", "mypy", *options, str(sources)])
    errors = set(re.findall(r"(\w+)\.py:\d+: error: .*\[([\w-]+)\]", result.stdout))
    # An exit code above 1 means that Mypy itself failed.
    assert result.returncode == (1 if errors else 0), result.stdout + result.stderr
    return errors


def test_mypy_reports_each_planted_error(tmp_path: Path) -> None:
    """Each sample gives its own error, and the clean file beside them gives none."""
    sources = {name: source for name, (_, source) in MYPY_SAMPLES.items()}
    expected = {(name, code) for name, (code, _) in MYPY_SAMPLES.items()}
    assert mypy_errors(tmp_path, {**sources, "clean": MYPY_CLEAN}) == expected


def test_mypy_accepts_clean_code(tmp_path: Path) -> None:
    """Typed code passes."""
    assert mypy_errors(tmp_path, {"clean": MYPY_CLEAN}) == set()


# --- Boundary script ---------------------------------------------------------------------


def check_boundaries(project: Path, files: dict[str, str]) -> set[tuple[str, str]]:
    """Write files into a small project, run the script, and return (boundary, file) pairs."""
    (project / BOUNDARY_CONFIG).parent.mkdir()
    shutil.copy(REPO_ROOT / BOUNDARY_CONFIG, project / BOUNDARY_CONFIG)
    for path, source in files.items():
        target = project / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8")
    powershell = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
    command = (
        [*powershell, "scripts/check-boundary.ps1", "-ProjectRoot", str(project)]
        if sys.platform == "win32"
        else ["bash", "scripts/check-boundary.sh", str(project)]
    )
    result = run(command)
    reported = re.findall(r"- \[([\w-]+)\] (\S+\.py):\d+", result.stdout)
    assert result.returncode == (1 if reported else 0), result.stdout + result.stderr
    # Without this, a script that scanned nothing would look like a clean project.
    assert reported or re.search(r"\([1-9]\d* file\(s\) scanned\)", result.stdout)
    return {(boundary, path.replace("\\", "/")) for boundary, path in reported}


def test_every_boundary_pattern_has_a_sample() -> None:
    """Adding a pattern to .ai/boundary-rules.json needs a planted line here."""
    config = json.loads((REPO_ROOT / BOUNDARY_CONFIG).read_text(encoding="utf-8"))
    missing = [
        rule["pattern"]
        for boundary in config["boundaries"]
        for rule in boundary["forbiddenPatterns"]
        if not any(
            name == boundary["name"]
            and re.search(rule["pattern"], line, re.I if rule.get("caseInsensitive") else 0)
            for name, _, line in BOUNDARY_SAMPLES
        )
    ]
    assert missing == []


def test_boundary_script_reports_each_planted_file(tmp_path: Path) -> None:
    """One run reports every planted file under the right boundary, and no clean file.

    The planted files have one line each, which PowerShell reads differently from longer files.
    """
    files = {"src/lumara/engine/clean.py": "import datetime"}
    expected = set()
    for number, (boundary, layer, line) in enumerate(BOUNDARY_SAMPLES):
        path = f"src/lumara/{layer}/planted_{number}.py"
        files[path] = line
        expected.add((boundary, path))
    assert check_boundaries(tmp_path, files) == expected


def test_boundary_script_accepts_a_clean_project(tmp_path: Path) -> None:
    """Allowed imports pass, and so does sales tax, which any business may put on an invoice."""
    files = {
        "src/lumara/engine/billing.py": "import datetime\n\n# Sales tax on invoices.\n",
        "src/lumara/engine/empty.py": "",
        "src/lumara/ui/invoices.py": "import tkinter\n\nfrom lumara.engine import billing\n",
    }
    assert check_boundaries(tmp_path, files) == set()
