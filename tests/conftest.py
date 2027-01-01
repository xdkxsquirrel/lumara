"""Protects real customer data from every test."""

from __future__ import annotations

import pytest

from lumara.adapters.runtime.paths import DATA_DIR_VARIABLE


@pytest.fixture(autouse=True)
def temporary_data_folder(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Give each test, and every program it starts, its own empty data folder.

    It is not inside the test's own `tmp_path`, whose content many tests check.
    """
    monkeypatch.setenv(DATA_DIR_VARIABLE, str(tmp_path_factory.mktemp("lumara-data")))
