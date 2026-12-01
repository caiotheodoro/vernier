"""Shared test setup."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_inherited_keep_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    """CI sets `VERNIER_KEEP_DRIFT` for the whole job (D155) so that the deterministic-artifact
    gate keeps what it regenerated. A test that drives that gate on a scratch tree must not
    write its made-up drift into the directory the job uploads."""
    monkeypatch.delenv("VERNIER_KEEP_DRIFT", raising=False)
