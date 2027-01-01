"""Checks that the package installs correctly and its layers exist."""

from __future__ import annotations

import importlib
import importlib.metadata
import re

import pytest

import lumara

# MAJOR.MINOR.PATCH without leading zeros.
SEMVER_PATTERN = re.compile(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}")


def test_version_is_major_minor_patch() -> None:
    """The package version has exactly three numeric parts."""
    assert SEMVER_PATTERN.fullmatch(lumara.__version__) is not None


def test_installed_metadata_matches_source_version() -> None:
    """Packaging reads the version from the source instead of keeping its own copy."""
    installed = importlib.metadata.version("lumara")
    assert installed == lumara.__version__, (
        "The installed version is out of date. "
        'Run: .venv\\Scripts\\python.exe -m pip install -e ".[dev]"'
    )


@pytest.mark.parametrize("layer", ["engine", "adapters", "ui"])
def test_layer_imports_and_describes_itself(layer: str) -> None:
    """Each layer package imports and states its purpose in a docstring."""
    module = importlib.import_module(f"lumara.{layer}")
    assert module.__doc__ is not None
    assert module.__doc__.strip()
