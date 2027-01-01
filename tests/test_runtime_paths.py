"""Checks which folder holds customer data in each kind of run."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from lumara.adapters.runtime.paths import (
    DATA_DIR_VARIABLE,
    DataFolderError,
    DataMode,
    RunContext,
    RuntimePaths,
    prepare_data_folders,
    resolve_paths,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def exe_context(root: Path, **environment: str) -> RunContext:
    """Return a pretend `.exe` run with its program, bundle, and profile folders under root."""
    program, bundle = root / "program", root / "bundle"
    program.mkdir(exist_ok=True)
    bundle.mkdir(exist_ok=True)
    return RunContext(
        frozen=True,
        executable=program / "Lumara.exe",
        bundle_dir=bundle,
        source_root=root / "unused",
        environment={"LOCALAPPDATA": str(root / "profile"), **environment},
    )


def source_context(root: Path, **environment: str) -> RunContext:
    """Return a pretend source run with its repository under root."""
    repository = root / "repository"
    repository.mkdir(exist_ok=True)
    (repository / "pyproject.toml").touch()
    return RunContext(
        frozen=False,
        executable=root / "python" / "python.exe",
        bundle_dir=None,
        source_root=repository,
        environment={"LOCALAPPDATA": str(root / "profile"), **environment},
    )


def paths_in(data_dir: Path) -> RuntimePaths:
    """Return paths with the given data folder."""
    return RuntimePaths(
        mode=DataMode.OVERRIDE,
        assets_dir=data_dir.parent / "assets",
        data_dir=data_dir,
        settings_path=data_dir / "settings.json",
        database_path=data_dir / "lumara.db",
        logs_dir=data_dir / "logs",
    )


@pytest.fixture(name="locked_folder")
def locked_folder_fixture(tmp_path: Path) -> Iterator[Path]:
    """Yield a folder in which Windows refuses to create files, and unlock it afterwards."""
    folder = tmp_path / "locked"
    folder.mkdir()
    user = os.environ["USERNAME"]
    # WD and AD are the rights to add a file and to add a folder.
    subprocess.run(
        ["icacls", str(folder), "/deny", f"{user}:(WD,AD)"], check=True, capture_output=True
    )
    yield folder
    subprocess.run(["icacls", str(folder), "/remove:d", user], check=True, capture_output=True)


# --- Choosing the folder -----------------------------------------------------------------


def test_installed_run_uses_the_windows_profile(tmp_path: Path) -> None:
    """Without a data folder beside the `.exe`, data goes to the user's profile."""
    paths = resolve_paths(exe_context(tmp_path))
    data_dir = tmp_path / "profile" / "Lumara"
    assert paths == RuntimePaths(
        mode=DataMode.INSTALLED,
        assets_dir=tmp_path / "bundle" / "assets",
        data_dir=data_dir,
        settings_path=data_dir / "settings.json",
        database_path=data_dir / "lumara.db",
        logs_dir=data_dir / "logs",
    )


def test_portable_folder_wins_over_the_profile(tmp_path: Path) -> None:
    """A data folder beside the `.exe` is used."""
    context = exe_context(tmp_path)
    (tmp_path / "program" / "data").mkdir()
    paths = resolve_paths(context)
    assert (paths.mode, paths.data_dir) == (DataMode.PORTABLE, tmp_path / "program" / "data")


def test_portable_run_does_not_need_a_profile_folder(tmp_path: Path) -> None:
    """A portable copy works even when Windows does not report a profile folder."""
    context = exe_context(tmp_path, LOCALAPPDATA="")
    (tmp_path / "program" / "data").mkdir()
    assert resolve_paths(context).mode is DataMode.PORTABLE


def test_file_named_data_is_not_portable(tmp_path: Path) -> None:
    """Only a folder makes the installation portable."""
    context = exe_context(tmp_path)
    (tmp_path / "program" / "data").touch()
    assert resolve_paths(context).mode is DataMode.INSTALLED


def test_source_run_uses_the_repository(tmp_path: Path) -> None:
    """A source run ignores the profile and a data folder beside Python itself."""
    (tmp_path / "python" / "data").mkdir(parents=True)
    paths = resolve_paths(source_context(tmp_path))
    repository = tmp_path / "repository"
    assert (paths.mode, paths.data_dir) == (DataMode.SOURCE, repository / "data")
    assert paths.assets_dir == repository / "packaging" / "assets"


@pytest.mark.parametrize("make_context", [exe_context, source_context])
def test_environment_variable_wins_over_everything(
    tmp_path: Path, make_context: Callable[..., RunContext]
) -> None:
    """LUMARA_DATA_DIR is used even beside a portable data folder."""
    chosen = tmp_path / "chosen"
    context = make_context(tmp_path, **{DATA_DIR_VARIABLE: f"  {chosen}  "})
    (context.executable.parent / "data").mkdir(parents=True)
    paths = resolve_paths(context)
    assert (paths.mode, paths.data_dir) == (DataMode.OVERRIDE, chosen)


def test_relative_environment_variable_becomes_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A relative folder is fixed at startup, so a later folder change cannot move the data."""
    monkeypatch.chdir(tmp_path)
    paths = resolve_paths(exe_context(tmp_path, LUMARA_DATA_DIR=r"some\..\chosen"))
    assert paths.data_dir == tmp_path / "chosen"


def test_blank_environment_variable_is_ignored(tmp_path: Path) -> None:
    """Spaces do not count as a folder."""
    assert resolve_paths(exe_context(tmp_path, LUMARA_DATA_DIR="  ")).mode is DataMode.INSTALLED


def test_choosing_folders_creates_nothing(tmp_path: Path) -> None:
    """Only `prepare_data_folders` writes to the disk."""
    contexts = [exe_context(tmp_path), source_context(tmp_path)]
    before = sorted(tmp_path.rglob("*"))
    for context in contexts:
        resolve_paths(context)
    assert sorted(tmp_path.rglob("*")) == before


# --- Refusing an unsafe folder -----------------------------------------------------------


def test_missing_profile_folder_is_an_error(tmp_path: Path) -> None:
    """Lumara stops instead of guessing where the customer data is."""
    with pytest.raises(DataFolderError, match="LOCALAPPDATA") as raised:
        resolve_paths(exe_context(tmp_path, LOCALAPPDATA=" "))
    assert DATA_DIR_VARIABLE in str(raised.value)


def test_source_run_outside_the_repository_needs_a_chosen_folder(tmp_path: Path) -> None:
    """Without pyproject.toml, only LUMARA_DATA_DIR can name the folder."""
    context = source_context(tmp_path)
    (context.source_root / "pyproject.toml").unlink()
    with pytest.raises(DataFolderError, match="not inside the Lumara source folder"):
        resolve_paths(context)
    chosen = source_context(tmp_path, LUMARA_DATA_DIR=str(tmp_path / "chosen"))
    (chosen.source_root / "pyproject.toml").unlink()
    assert resolve_paths(chosen).data_dir == tmp_path / "chosen"


@pytest.mark.parametrize("inside", ["bundle", "bundle/data", "bundle/assets", "BUNDLE/data"])
def test_bundle_folder_is_refused(tmp_path: Path, inside: str) -> None:
    """Data is never stored among the files that PyInstaller deletes."""
    with pytest.raises(DataFolderError, match="belongs to the program"):
        resolve_paths(exe_context(tmp_path, LUMARA_DATA_DIR=str(tmp_path / inside)))


def test_portable_folder_inside_the_bundle_is_refused(tmp_path: Path) -> None:
    """The rule also covers a folder that Lumara found by itself."""
    (tmp_path / "data").mkdir()
    context = RunContext(True, tmp_path / "Lumara.exe", tmp_path, tmp_path, {})
    with pytest.raises(DataFolderError, match="belongs to the program"):
        resolve_paths(context)


def test_link_into_the_bundle_is_refused(tmp_path: Path) -> None:
    """A Windows folder link does not hide where the data would really go."""
    context = exe_context(tmp_path, LUMARA_DATA_DIR=str(tmp_path / "link" / "data"))
    link = ["cmd", "/c", "mklink", "/J", str(tmp_path / "link"), str(tmp_path / "bundle")]
    subprocess.run(link, check=True, capture_output=True)
    with pytest.raises(DataFolderError, match="belongs to the program"):
        resolve_paths(context)


def test_source_asset_folder_is_refused(tmp_path: Path) -> None:
    """A source run protects its asset folder too."""
    assets = tmp_path / "repository" / "packaging" / "assets"
    with pytest.raises(DataFolderError, match="belongs to the program"):
        resolve_paths(source_context(tmp_path, LUMARA_DATA_DIR=str(assets)))


def test_folder_beside_the_bundle_is_allowed(tmp_path: Path) -> None:
    """A similar name is not the same folder."""
    context = exe_context(tmp_path, LUMARA_DATA_DIR=str(tmp_path / "bundle-data"))
    assert resolve_paths(context).data_dir == tmp_path / "bundle-data"


# --- Preparing the folder ----------------------------------------------------------------


def test_prepare_creates_folders_and_leaves_no_test_file(tmp_path: Path) -> None:
    """Preparing twice works, keeps existing files, and leaves only the folders."""
    paths = paths_in(tmp_path / "new" / "data")
    prepare_data_folders(paths)
    paths.settings_path.write_text("{}", encoding="utf-8")
    prepare_data_folders(paths)
    assert sorted(paths.data_dir.rglob("*")) == [paths.logs_dir, paths.settings_path]


def test_write_protected_folder_is_refused(locked_folder: Path) -> None:
    """A folder that exists but cannot be written to is found before it is used."""
    with pytest.raises(DataFolderError) as raised:
        prepare_data_folders(paths_in(locked_folder))
    message = str(raised.value)
    assert str(locked_folder) in message
    assert "Permission denied" in message
    assert DATA_DIR_VARIABLE in message


def test_write_protected_log_folder_is_refused(locked_folder: Path) -> None:
    """The log folder is checked too, because it can have its own permissions."""
    data_dir = locked_folder.parent
    paths = replace(paths_in(data_dir), logs_dir=locked_folder)
    with pytest.raises(DataFolderError, match="locked"):
        prepare_data_folders(paths)


def test_file_in_place_of_the_folder_is_refused(tmp_path: Path) -> None:
    """A file with the folder's name gives the same kind of error."""
    (tmp_path / "data").touch()
    with pytest.raises(DataFolderError, match="data"):
        prepare_data_folders(paths_in(tmp_path / "data"))


# --- Reading the running process ---------------------------------------------------------


def test_current_source_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """Running the tests is a source run in this repository."""
    monkeypatch.setenv(DATA_DIR_VARIABLE, "somewhere")
    context = RunContext.current()
    assert (context.frozen, context.bundle_dir) == (False, None)
    assert context.source_root == REPO_ROOT
    assert context.executable == Path(sys.executable)
    assert context.environment[DATA_DIR_VARIABLE] == "somewhere"


def test_current_exe_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The attributes that PyInstaller sets are recognized."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    context = RunContext.current()
    assert (context.frozen, context.bundle_dir) == (True, tmp_path)


@pytest.mark.parametrize(("frozen", "bundle"), [(True, None), (False, Path("bundle"))])
def test_contradictory_context_is_refused(frozen: bool, bundle: Path | None) -> None:
    """An `.exe` run without a bundle folder, or the reverse, is a programming mistake."""
    with pytest.raises(ValueError, match="bundle folder"):
        RunContext(frozen, Path("Lumara.exe"), bundle, Path("."), {})
