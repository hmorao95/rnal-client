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
