"""Checks that CI runs every quality gate on Windows, so none can be dropped unnoticed."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"

JOB_NAME = "python-quality"

# The AGENTS.md Section 2 commands, run with the Python that the CI job sets up.
GATE_COMMANDS = (
    "python -m ruff check src tests",
    "python -m ruff format --check src tests",
    "python -m mypy src",
    "python -m pytest -v",
    "powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-boundary.ps1",
)

Version = tuple[int, int]


def read_requires_python() -> str:
    """Return the `requires-python` value from pyproject.toml."""
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        value = tomllib.load(handle)["project"]["requires-python"]
    assert isinstance(value, str)
    return value


def active_lines(workflow: str) -> list[str]:
    """Return workflow lines that are not blank and not comments."""
    return [
        line for line in workflow.splitlines() if line.strip() and not line.lstrip().startswith("#")
    ]


def job_lines(workflow: str, job_name: str) -> list[str]:
    """Return the active lines of one job, or an empty list when the job is missing."""
    lines = active_lines(workflow)
    header = f"  {job_name}:"
    if header not in lines:
        return []
    block: list[str] = []
    for line in lines[lines.index(header) + 1 :]:
        # Job names are indented by two spaces, so a smaller indent than four ends the job.
        if not line.startswith("    "):
            break
        block.append(line)
    return block


def parse_versions(text: str, pattern: str) -> list[Version]:
    """Return every major and minor version number that the pattern finds in text."""
    return [(int(major), int(minor)) for major, minor in re.findall(pattern, text)]


def find_version_problems(job_text: str, requires_python: str) -> list[str]:
    """Check that the oldest tested Python is the oldest supported Python."""
    matrix = re.search(r"^\s*python-version: \[(.*)\]$", job_text, re.MULTILINE)
    # Versions must be quoted, because YAML reads an unquoted 3.10 as the number 3.1.
    tested = parse_versions(matrix.group(1), r'"(\d+)\.(\d+)"') if matrix else []
    supported = parse_versions(requires_python, r">=\s*(\d+)\.(\d+)")
    if not tested or not supported:
        return ["cannot read the Python versions from the matrix and requires-python"]
    if min(tested) != min(supported):
        return [f"oldest tested Python {min(tested)} is not the minimum {min(supported)}"]
    return []


def find_workflow_problems(workflow: str, requires_python: str) -> list[str]:
    """Return every way the Windows job fails to run the quality gates.

    Args:
        workflow: Full text of the GitHub Actions workflow file.
        requires_python: The `requires-python` value from pyproject.toml.

    Returns:
        One message per problem, or an empty list when the job is complete.
    """
    lines = job_lines(workflow, JOB_NAME)
    if not lines:
        return [f"job {JOB_NAME} is missing"]
    job_text = "\n".join(lines)
    problems: list[str] = []
    if "    runs-on: windows-latest" not in lines:
        problems.append("the job does not run on windows-latest")
    if "continue-on-error" in "\n".join(active_lines(workflow)):
        problems.append("continue-on-error can hide a failed step")
    # Only an exact match counts, so a command joined with another one is reported.
    commands = re.findall(r"^\s*(?:- )?run: (.*)$", job_text, re.MULTILINE)
    problems.extend(f"no step of its own: {gate}" for gate in GATE_COMMANDS if gate not in commands)
    return problems + find_version_problems(job_text, requires_python)


@pytest.fixture(name="workflow")
def workflow_fixture() -> str:
    """Return the text of the real workflow file."""
    return WORKFLOW_PATH.read_text(encoding="utf-8")


def plant(workflow: str, old: str, new: str) -> str:
    """Replace text in the real workflow, failing when it is not there exactly once."""
    assert workflow.count(old) == 1, f"expected exactly one {old!r}"
    return workflow.replace(old, new)


def test_real_workflow_runs_every_gate(workflow: str) -> None:
    """The committed workflow has no problems."""
    assert find_workflow_problems(workflow, read_requires_python()) == []


@pytest.mark.parametrize("gate", GATE_COMMANDS)
@pytest.mark.parametrize(
    "replacement", ["run: echo skipped", "# run: {gate}", "run: {gate} ; exit 0"]
)
def test_missing_commented_or_changed_gate_is_reported(
    workflow: str, gate: str, replacement: str
) -> None:
    """Each gate is reported when it is removed, commented out, or given extra commands."""
    planted = plant(workflow, f"run: {gate}\n", replacement.format(gate=gate) + "\n")
    assert find_workflow_problems(planted, ">=3.11") == [f"no step of its own: {gate}"]


def test_two_gates_in_one_step_are_reported(workflow: str) -> None:
    """Gates joined in one multi-line step are reported, because one could hide the other."""
    lint, types = GATE_COMMANDS[0], GATE_COMMANDS[2]
    joined = plant(workflow, f"run: {types}\n", "run: echo moved\n")
    joined = plant(joined, f"run: {lint}\n", f"run: |\n          {lint}\n          {types}\n")
    assert find_workflow_problems(joined, ">=3.11") == [
        f"no step of its own: {lint}",
        f"no step of its own: {types}",
    ]


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("  python-quality:\n", "  other-job:\n", "job python-quality is missing"),
        ("runs-on: windows-latest", "runs-on: ubuntu-latest", "windows-latest"),
        ("fail-fast: false", "fail-fast: false\n    continue-on-error: true", "continue-on-error"),
        ('["3.11", "3.14"]', '["3.12", "3.14"]', "(3, 12) is not the minimum (3, 11)"),
        ('["3.11", "3.14"]', "[3.11, 3.14]", "cannot read the Python versions"),
    ],
)
def test_weakened_job_settings_are_reported(
    workflow: str, old: str, new: str, problem: str
) -> None:
    """A missing job, wrong system, ignored failure, or wrong Python version is reported."""
    problems = find_workflow_problems(plant(workflow, old, new), ">=3.11")
    assert len(problems) == 1
    assert problem in problems[0]


def test_raised_minimum_python_is_reported(workflow: str) -> None:
    """Raising requires-python without changing the matrix is reported."""
    problems = find_workflow_problems(workflow, ">=3.12")
    assert problems == ["oldest tested Python (3, 11) is not the minimum (3, 12)"]


def test_gate_in_another_job_does_not_count(workflow: str) -> None:
    """A gate that runs only in the Ubuntu job is reported, because Lumara ships on Windows."""
    types = GATE_COMMANDS[2]
    moved = plant(workflow, f"run: {types}\n", "run: echo moved\n")
    moved = plant(moved, "run: bash ./scripts/check-boundary.sh\n", f"run: {types}\n")
    assert find_workflow_problems(moved, ">=3.11") == [f"no step of its own: {types}"]
