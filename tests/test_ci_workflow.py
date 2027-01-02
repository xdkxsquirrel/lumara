"""Checks that CI runs every quality gate and tests Lumara.exe, so nothing is dropped unnoticed."""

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

BUILD_JOB = "standalone-exe"
CLEAN_JOB = "exe-without-python"

# What these jobs do, in this order. The check comes before the upload, so that nobody downloads a
# program that has failed it.
EXE_STEPS = {
    BUILD_JOB: (
        "run: python -m PyInstaller --noconfirm --clean packaging/lumara.spec",
        "run: python -m pytest tests/exe_checks.py -v",
        "uses: actions/upload-artifact",
    ),
    CLEAN_JOB: (
        "uses: actions/download-artifact",
        "run: powershell -NoProfile -ExecutionPolicy Bypass "
        "-File scripts/smoke-exe.ps1 -HidePython",
    ),
}

WINDOWS = "    runs-on: windows-latest"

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


def job_names(workflow: str) -> list[str]:
    """Return the name of every job."""
    lines = active_lines(workflow)
    jobs = "\n".join(lines[lines.index("jobs:") :])
    return re.findall(r"^  ([\w-]+):$", jobs, re.MULTILINE)


def steps_of(lines: list[str]) -> list[str]:
    """Return what each step runs or uses, without the version of an action."""
    steps = re.findall(r"^\s*(?:- )?((?:run|uses): .*)$", "\n".join(lines), re.MULTILINE)
    return [re.sub(r"@v\d+$", "", step) for step in steps]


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


def find_gate_problems(workflow: str, requires_python: str) -> list[str]:
    """Return every way the Windows job fails to run the quality gates."""
    lines = job_lines(workflow, JOB_NAME)
    if not lines:
        return [f"job {JOB_NAME} is missing"]
    problems: list[str] = []
    if WINDOWS not in lines:
        problems.append("the job does not run on windows-latest")
    # Only an exact match counts, so a command joined with another one is reported.
    steps = steps_of(lines)
    problems.extend(
        f"no step of its own: {gate}" for gate in GATE_COMMANDS if f"run: {gate}" not in steps
    )
    return problems + find_version_problems("\n".join(lines), requires_python)


def find_exe_problems(workflow: str, job: str) -> list[str]:
    """Return every way a job fails to build or test Lumara.exe."""
    lines = job_lines(workflow, job)
    if not lines:
        return [f"job {job} is missing"]
    problems = [] if WINDOWS in lines else [f"{job} does not run on windows-latest"]
    expected = EXE_STEPS[job]
    steps = [step for step in steps_of(lines) if step in expected]
    problems.extend(
        f"{job} has no step of its own: {step}" for step in expected if step not in steps
    )
    if steps != sorted(steps, key=expected.index):
        problems.append(f"{job} has its steps in another order")
    return problems


def find_clean_machine_problems(workflow: str) -> list[str]:
    """Check that the second smoke test gets the new file on a computer without Python."""
    lines = job_lines(workflow, CLEAN_JOB)
    problems: list[str] = []
    if lines and f"    needs: {BUILD_JOB}" not in lines:
        problems.append(f"{CLEAN_JOB} does not wait for {BUILD_JOB}")
    if "uses: actions/setup-python" in steps_of(lines):
        problems.append(f"{CLEAN_JOB} sets up Python")
    return problems


def find_hidden_failures(workflow: str) -> list[str]:
    """Return every way a problem could stay unnoticed, or a job could hang for hours."""
    text = "\n".join(active_lines(workflow))
    problems: list[str] = []
    if "continue-on-error" in text:
        problems.append("continue-on-error can hide a failed step")
    # GitHub shows a job that it has skipped as a good one.
    if re.search(r"^\s*(?:- )?if:", text, re.MULTILINE):
        problems.append("a condition can skip a job or a step")
    for job in job_names(workflow):
        lines = job_lines(workflow, job)
        # A step can have a limit too, with a larger indent.
        if not any(line.startswith("    timeout-minutes: ") for line in lines):
            problems.append(f"{job} has no time limit")
    return problems


def find_workflow_problems(workflow: str, requires_python: str) -> list[str]:
    """Return every way CI fails to check a change.

    Args:
        workflow: Full text of the GitHub Actions workflow file.
        requires_python: The `requires-python` value from pyproject.toml.

    Returns:
        One message per problem, or an empty list when the workflow is complete.
    """
    return [
        *find_gate_problems(workflow, requires_python),
        *(problem for job in EXE_STEPS for problem in find_exe_problems(workflow, job)),
        *find_clean_machine_problems(workflow),
        *find_hidden_failures(workflow),
    ]


@pytest.fixture(name="workflow")
def workflow_fixture() -> str:
    """Return the text of the real workflow file."""
    return WORKFLOW_PATH.read_text(encoding="utf-8")


def plant(workflow: str, old: str, new: str) -> str:
    """Replace text in the real workflow, failing when it is not there exactly once."""
    assert workflow.count(old) == 1, f"expected exactly one {old!r}"
    return workflow.replace(old, new)


def test_real_workflow_is_complete(workflow: str) -> None:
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
        (
            "# Lumara ships as a Windows program.\n    runs-on: windows-latest",
            "runs-on: ubuntu-latest",
            "the job does not run on windows-latest",
        ),
        ("fail-fast: false", "fail-fast: false\n    continue-on-error: true", "continue-on-error"),
        ("      - name: Lint\n", "      - name: Lint\n        if: false\n", "a condition can skip"),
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


@pytest.mark.parametrize("step", [step for steps in EXE_STEPS.values() for step in steps])
def test_missing_exe_step_is_reported(workflow: str, step: str) -> None:
    """Lumara.exe is built, checked, offered for download, and tested on a second computer."""
    (job,) = (name for name, steps in EXE_STEPS.items() if step in steps)
    problems = find_workflow_problems(plant(workflow, step, "run: echo skipped"), ">=3.11")
    assert problems == [f"{job} has no step of its own: {step}"]


@pytest.mark.parametrize("job", EXE_STEPS)
def test_missing_exe_job_is_reported(workflow: str, job: str) -> None:
    """Nobody builds the program, or nobody tests it on a computer without Python."""
    planted = plant(workflow, f"  {job}:\n", "  other-job:\n")
    assert find_workflow_problems(planted, ">=3.11") == [f"job {job} is missing"]


@pytest.mark.parametrize("job", EXE_STEPS)
def test_exe_job_on_another_system_is_reported(workflow: str, job: str) -> None:
    """PyInstaller builds only for the system on which it runs."""
    before, after = workflow.split(f"  {job}:\n")
    other = after.replace("runs-on: windows-latest", "runs-on: ubuntu-latest", 1)
    problems = find_workflow_problems(f"{before}  {job}:\n{other}", ">=3.11")
    assert problems == [f"{job} does not run on windows-latest"]


def test_upload_before_the_check_is_reported(workflow: str) -> None:
    """Somebody could download a program that has failed its check."""
    _, check, upload = EXE_STEPS[BUILD_JOB]
    planted = plant(workflow, upload, "uses: first")
    planted = plant(planted, check, upload)
    planted = plant(planted, "uses: first", check)
    problems = find_workflow_problems(planted, ">=3.11")
    assert problems == [f"{BUILD_JOB} has its steps in another order"]


def test_python_on_the_clean_computer_is_reported(workflow: str) -> None:
    """With Python set up there, the smoke test would prove less."""
    download = EXE_STEPS[CLEAN_JOB][0]
    setup = f"uses: actions/setup-python@v7\n      - {download}"
    problems = find_workflow_problems(plant(workflow, download, setup), ">=3.11")
    assert problems == [f"{CLEAN_JOB} sets up Python"]


def test_smoke_test_without_a_new_build_is_reported(workflow: str) -> None:
    """It would start at once, when there is no file yet."""
    planted = plant(workflow, f"    needs: {BUILD_JOB}\n", "")
    problems = find_workflow_problems(planted, ">=3.11")
    assert problems == [f"{CLEAN_JOB} does not wait for {BUILD_JOB}"]


def test_missing_time_limit_is_reported(workflow: str) -> None:
    """GitHub alone would stop a hanging job after six hours."""
    jobs = job_names(workflow)
    assert {JOB_NAME, *EXE_STEPS} < set(jobs)
    planted = re.sub(r"    timeout-minutes: \d+\n", "", workflow)
    problems = find_workflow_problems(planted, ">=3.11")
    assert problems == [f"{job} has no time limit" for job in jobs]
