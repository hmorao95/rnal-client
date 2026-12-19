"""Tests of the registry list and the where-clause builder."""

from __future__ import annotations

import datetime as dt

import pytest

from rnal.registries import REGISTRIES, registry_of, sql_text, where_clause


def test_registry_of():
    """Registries are found by short name, case ignored."""
    assert registry_of(" ET ") is REGISTRIES["et"]
    assert registry_of("al").date_field == "DataRegisto"
    assert registry_of("Projects").layer == "OpenData_ET_PF/MapServer/1"
    assert registry_of("pip").date_field == "DataDespachoSuperior"
    assert registry_of("pip").capacity_fields == ("NovasUnidAloj", "NovasCamas")
    with pytest.raises(ValueError, match="'al', 'et', 'projects', 'pip'"):
        registry_of("hotels")


def test_sql_text():
    """Values become SQL literals; quotes are doubled."""
    assert sql_text("D'Ouro") == "'D''Ouro'"
    assert sql_text(5) == "5"
    assert sql_text(2.5) == "2.5"
    assert sql_text(value=True) == "1"
    assert sql_text(value=False) == "0"
    assert sql_text(dt.date(2024, 2, 1)) == "DATE '2024-02-01'"
    assert sql_text(dt.datetime(2024, 2, 1, 9, tzinfo=dt.UTC)) == "DATE '2024-02-01'"
    with pytest.raises(ValueError, match="Cannot use None"):
        sql_text(None)


def test_where_clause():
    """Filters, bounds and a free condition are joined with AND."""
    assert where_clause(date_field="D") == "1=1"
    clause = where_clause(
        {"Concelho": ["Vila A", "Vila B"], "Modalidade": ("Moradia",), "NrUtentes": 4},
        date_field="DataRegisto",
        start=dt.date(2024, 1, 1),
        end=dt.date(2024, 12, 31),
        where=" NrUtentes > 2 ",
    )
    assert clause == (
        "Concelho IN ('Vila A', 'Vila B') AND Modalidade = 'Moradia' AND "
        "NrUtentes = 4 AND DataRegisto >= DATE '2024-01-01' AND "
        "DataRegisto < DATE '2025-01-01' AND (NrUtentes > 2)"
    )


def test_where_clause_refuses_bad_filters():
    """Filter keys must be names, and lists must not be empty."""
    with pytest.raises(ValueError, match="must be field names"):
        where_clause({"1=1 OR x": "a"}, date_field="D")
    with pytest.raises(ValueError, match="at least one value"):
        where_clause({"Concelho": []}, date_field="D")
