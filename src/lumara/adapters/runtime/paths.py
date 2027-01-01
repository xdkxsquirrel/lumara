"""Chooses the folder for customer data and finds the files bundled with the program.

The two never overlap. PyInstaller unpacks bundled files into a temporary folder and deletes it
when the program closes, so customer data stored there would be lost.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from uuid import uuid4

APP_FOLDER_NAME = "Lumara"
# Lets a developer, a test, or an administrator choose the data folder in every kind of run.
DATA_DIR_VARIABLE = "LUMARA_DATA_DIR"
# A folder with this name beside Lumara.exe makes the installation portable.
LOCAL_DATA_FOLDER = "data"


class DataMode(Enum):
    """Why a data folder was chosen."""

    OVERRIDE = "override"
    PORTABLE = "portable"
    INSTALLED = "installed"
    SOURCE = "source"


class DataFolderError(Exception):
    """The data folder is unknown, unsafe, or cannot be written to."""

    def __init__(self, folder: Path | str, reason: str) -> None:
        """Explain the problem and how to choose another folder.

        Args:
            folder: The folder that cannot be used.
            reason: What is wrong with it, as a full sentence.
        """
        super().__init__(
            f"Lumara cannot use the data folder {folder}. {reason} "
            f"Set {DATA_DIR_VARIABLE} to choose another folder."
        )


@dataclass(frozen=True)
class RunContext:
    """How this copy of Lumara was started."""

    frozen: bool
    executable: Path
    bundle_dir: Path | None
    source_root: Path
    environment: Mapping[str, str]

    def __post_init__(self) -> None:
        """Refuse a mix of an `.exe` run and a source run."""
        if self.frozen != (self.bundle_dir is not None):
            raise ValueError("Only a frozen run has a bundle folder, and it always has one")

    @classmethod
    def current(cls) -> RunContext:
        """Describe the running process. Nothing else here reads `sys` or `os.environ`."""
        # PyInstaller sets both attributes, and normal Python has neither.
        bundle = getattr(sys, "_MEIPASS", None)
        return cls(
            frozen=bool(getattr(sys, "frozen", False)),
            executable=Path(sys.executable),
            bundle_dir=Path(bundle) if bundle else None,
            # This file is <repository>/src/lumara/adapters/runtime/paths.py.
            source_root=Path(__file__).resolve().parents[4],
            environment=dict(os.environ),
        )


@dataclass(frozen=True)
class RuntimePaths:
    """The folders and files that one run uses."""

    mode: DataMode
    assets_dir: Path
    data_dir: Path
    settings_path: Path
    database_path: Path
    logs_dir: Path


def resolve_paths(context: RunContext) -> RuntimePaths:
    """Choose every folder without creating anything.

    Args:
        context: How this copy of Lumara was started.

    Returns:
        The folders and files to use.

    Raises:
        DataFolderError: If no safe data folder can be chosen.
    """
    mode, data_dir = _choose_data_dir(context)
    assets_dir = _find_assets_dir(context)
    _refuse_program_folders(data_dir, [assets_dir, context.bundle_dir])
    return RuntimePaths(
        mode=mode,
        assets_dir=assets_dir,
        data_dir=data_dir,
        settings_path=data_dir / "settings.json",
        database_path=data_dir / "lumara.db",
        logs_dir=data_dir / "logs",
    )


def prepare_data_folders(paths: RuntimePaths) -> None:
    """Create the data and log folders, and prove that files can be written in both.

    Args:
        paths: The folders chosen by `resolve_paths`.

    Raises:
        DataFolderError: If a folder cannot be created or written to.
    """
    for folder in (paths.data_dir, paths.logs_dir):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            _write_test_file(folder)
        except OSError as error:
            reason = error.strerror or type(error).__name__
            raise DataFolderError(folder, f"Windows reported: {reason}.") from error


def _choose_data_dir(context: RunContext) -> tuple[DataMode, Path]:
    """Return the first data folder that applies, and why it was chosen."""
    override = context.environment.get(DATA_DIR_VARIABLE, "").strip()
    if override:
        return DataMode.OVERRIDE, Path(os.path.abspath(override))
    if not context.frozen:
        return DataMode.SOURCE, _source_data_dir(context.source_root)
    portable = context.executable.parent / LOCAL_DATA_FOLDER
    if portable.is_dir():
        return DataMode.PORTABLE, portable
    local_app_data = context.environment.get("LOCALAPPDATA", "").strip()
    # Guessing would open an empty folder, which looks like lost customer records.
    if not local_app_data:
        raise DataFolderError(
            rf"%LOCALAPPDATA%\{APP_FOLDER_NAME}", "Windows did not say where LOCALAPPDATA is."
        )
    return DataMode.INSTALLED, Path(local_app_data) / APP_FOLDER_NAME


def _source_data_dir(source_root: Path) -> Path:
    """Return the repository's data folder, which Git ignores."""
    data_dir = source_root / LOCAL_DATA_FOLDER
    # Without this file, Lumara was copied somewhere else and the folder is not the repository.
    if not (source_root / "pyproject.toml").is_file():
        raise DataFolderError(data_dir, "It is not inside the Lumara source folder.")
    return data_dir


def _find_assets_dir(context: RunContext) -> Path:
    """Return the folder with the read-only files that ship with Lumara."""
    if context.bundle_dir is not None:
        return context.bundle_dir / "assets"
    return context.source_root / "packaging" / "assets"


def _refuse_program_folders(data_dir: Path, program_dirs: list[Path | None]) -> None:
    """Raise an error when customer data would be stored among the program's own files."""
    # Windows can give the same folder a short and a long name, and resolve() makes them equal.
    resolved = data_dir.resolve()
    for folder in program_dirs:
        if folder is not None and resolved.is_relative_to(folder.resolve()):
            raise DataFolderError(data_dir, "It belongs to the program and can be deleted.")


def _write_test_file(folder: Path) -> None:
    """Write and delete a small file, because `os.access` is wrong about folders on Windows."""
    test_file = folder / f".lumara-write-test-{uuid4()}"
    test_file.write_bytes(b"test")
    test_file.unlink()
