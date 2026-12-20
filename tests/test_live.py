"""Live smoke test against the map server (deselected; ``pytest -m live``)."""

from __future__ import annotations

import pytest

from rnal import RnalClient

pytestmark = pytest.mark.live


def test_live_counts_and_records():
    """Counts, grouped totals and records agree (three requests)."""
    with RnalClient() as client:
        total = client.count({"Distrito": "Faro"}, end="2020")
        by_type = client.counts("Modalidade", {"Distrito": "Faro"}, end="2020")
        records = client.units(
            {"Concelho": "Vila do Bispo"}, end="2020", fields="NrRNAL,Modalidade"
        )
    assert total > 1000
    assert int(by_type["records"].sum()) == total
    assert records["NrRNAL"].dtype == "Int64"
    assert len(records) > 50


def test_live_hotel_projects():
    """The hotel pipeline counts and groups agree (two requests)."""
    with RnalClient() as client:
        total = client.count(registry="projects", start="2009", end="2025")
        by_region = client.counts(
            "NUTSII", registry="projects", start="2009", end="2025"
        )
    assert total > 1000
    assert int(by_region["records"].sum()) == total
    assert int(by_region["NovasCamas"].sum()) > 50_000
