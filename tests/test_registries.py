"""Tests of the registry list and the where-clause builder."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from rnal.registries import (
    REGISTRIES,
    days_of,
    registry_of,
    sql_text,
    where_clause,
)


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


@pytest.mark.parametrize(
    ("value", "literal"),
    [
        (np.int64(1001), "1001"),
        (np.float64(1001.5), "1001.5"),
        (np.float64(1001), "1001"),
        (np.bool_(1), "1"),
        (np.str_("Vila"), "'Vila'"),
        (np.datetime64("2024-02-01T09:00", "ns"), "DATE '2024-02-01'"),
    ],
)
def test_sql_text_of_numpy_values(value, literal):
    """NumPy's numbers and dates are written as Python's own."""
    assert sql_text(value) == literal


@pytest.mark.parametrize("value", [float("nan"), float("inf"), pd.NA, pd.NaT, b"Vila"])
def test_sql_text_refuses_missing_values(value):
    """A missing or infinite value is no value to compare with."""
    with pytest.raises(ValueError, match="Cannot use"):
        sql_text(value)


NUMBERS = pd.Series([1001, 1002, 1001], dtype="Int64")


@pytest.mark.parametrize(
    "values",
    [
        NUMBERS,
        list(NUMBERS),
        NUMBERS.to_numpy(),
        NUMBERS.unique(),
        pd.Index(NUMBERS),
        NUMBERS.astype(float),
        (n for n in [1001, 1002]),
        {1001: "a", 1002: "b"}.keys(),
    ],
    ids=[
        "column",
        "list of a column",
        "array",
        "unique values",
        "index",
        "decimals",
        "generator",
        "keys",
    ],
)
def test_where_clause_with_a_column(values):
    """A column, an array or any iterable is a list of values, each sent once."""
    clause = where_clause({"NrRNAL": values}, date_field="D")
    assert clause == "NrRNAL IN (1001, 1002)"


@pytest.mark.parametrize(
    ("value", "match"),
    [
        (pd.Series([], dtype=object), "at least one value"),
        (pd.Series(["Vila", None]), "Cannot use"),
        (pd.DataFrame({"Concelho": ["Vila"]}), "Cannot use"),
        ({"Vila": 1}, "Cannot use"),
    ],
    ids=["empty column", "missing value", "table", "dict"],
)
def test_where_clause_refuses_other_values(value, match):
    """An empty column, a missing value, a table and a dict are refused."""
    with pytest.raises(ValueError, match=match):
        where_clause({"Concelho": value}, date_field="D")


JUNE_15 = "(DataRegisto >= DATE '2024-06-15' AND DataRegisto < DATE '2024-06-16')"
JULY_1 = "(DataRegisto >= DATE '2024-07-01' AND DataRegisto < DATE '2024-07-02')"
MORNING = "TIMESTAMP '2024-06-15 09:30:05'"


@pytest.mark.parametrize(
    ("value", "condition"),
    [
        (dt.date(2024, 6, 15), JUNE_15),
        (np.datetime64("2024-06-15"), JUNE_15),
        ("2024-06-15", JUNE_15),
        ("20240615", JUNE_15),
        ("15/06/2024", JUNE_15),
        (20240615, JUNE_15),
        (
            "2024-Q2",
            "(DataRegisto >= DATE '2024-04-01' AND DataRegisto < DATE '2024-07-01')",
        ),
        (pd.Timestamp("2024-06-15 09:30:05"), f"DataRegisto = {MORNING}"),
        (dt.datetime.fromisoformat("2024-06-15 09:30:05"), f"DataRegisto = {MORNING}"),
        ("2024-06-15 09:30:05", f"DataRegisto = {MORNING}"),
        ("20240615T093005", f"DataRegisto = {MORNING}"),
        (pd.Timestamp("2024-06-15"), "DataRegisto = DATE '2024-06-15'"),
        (
            pd.to_datetime(pd.Series(["2024-06-15 09:30:05", "2024-06-15 00:00:00"])),
            f"DataRegisto IN ({MORNING}, DATE '2024-06-15')",
        ),
        ([dt.date(2024, 6, 15)] * 2, JUNE_15),
        ([dt.date(2024, 6, 15), dt.date(2024, 7, 1)], f"({JUNE_15} OR {JULY_1})"),
        (
            [dt.date(2024, 7, 1), pd.Timestamp("2024-06-15 09:30:05")],
            f"(DataRegisto = {MORNING} OR {JULY_1})",
        ),
    ],
)
def test_where_clause_with_dates(value, condition):
    """A day is the whole day; a time is that moment (midnight is a DATE)."""
    clause = where_clause({"DataRegisto": value}, date_field="D", where="A = 1")
    assert clause == f"{condition} AND (A = 1)"


def test_where_clause_with_dates_in_other_fields():
    """Every date field takes a day as text; a text field keeps its text."""
    for field in ("DataAberturaPublico", "datatitulovalabert", "DataDespachoSuperior"):
        clause = where_clause({field: "2024-06-15"}, date_field="D")
        assert clause == JUNE_15.replace("DataRegisto", field)
    clause = where_clause({"Denominacao": "2024-06-15"}, date_field="D")
    assert clause == "Denominacao = '2024-06-15'"


@pytest.mark.parametrize(
    "value",
    [
        pd.Timestamp("2024-06-15 09:30:05.5"),
        pd.Timestamp("2024-06-15 09:30:05", tz="UTC"),
        "2024-06-15T09:30:05Z",
    ],
)
def test_where_clause_refuses_times_no_record_has(value):
    """A time zone or a fraction of a second is told, not cut off."""
    with pytest.raises(ValueError, match="Lisbon clock time"):
        where_clause({"DataRegisto": value}, date_field="D")


@pytest.mark.parametrize("value", [1733097600000, 1733097600000.0, True])
def test_where_clause_refuses_numbers_that_are_no_date(value):
    """A date field is never compared with a bare number."""
    with pytest.raises(ValueError, match="Cannot parse"):
        where_clause({"DataRegisto": value}, date_field="D")


@pytest.mark.parametrize("value", ["01/11/2026", "01/11/2026 09:30", "2024-T2"])
def test_where_clause_refuses_dates_with_two_readings(value):
    """A day that could be another one is refused, with or without a time."""
    with pytest.raises(ValueError, match="in one way only"):
        where_clause({"DataRegisto": value}, date_field="D")


@pytest.mark.parametrize(
    ("text", "first", "last"),
    [
        ("2024", (2024, 1, 1), (2024, 12, 31)),
        (2024, (2024, 1, 1), (2024, 12, 31)),
        ("2024-Q2", (2024, 4, 1), (2024, 6, 30)),
        ("2024-02", (2024, 2, 1), (2024, 2, 29)),
        ("06/2024", (2024, 6, 1), (2024, 6, 30)),
        ("2024-06-15", (2024, 6, 15), (2024, 6, 15)),
        ("2024-06-15T18:30", (2024, 6, 15), (2024, 6, 15)),
        ("20240615", (2024, 6, 15), (2024, 6, 15)),
        ("30/11/2026", (2026, 11, 30), (2026, 11, 30)),
        ("11/30/2026", (2026, 11, 30), (2026, 11, 30)),
        ("05/05/2026", (2026, 5, 5), (2026, 5, 5)),
        ("10:00 30/11/2026", (2026, 11, 30), (2026, 11, 30)),
        ("Monday 30/11/2026", (2026, 11, 30), (2026, 11, 30)),
        ("Monday 20261130", (2026, 11, 30), (2026, 11, 30)),
        ("30/11/2026 10:00", (2026, 11, 30), (2026, 11, 30)),
        ("1 Nov 2026", (2026, 11, 1), (2026, 11, 1)),
        ("10:00 1 Nov 2026", (2026, 11, 1), (2026, 11, 1)),
        ("10:00 2026-11-30", (2026, 11, 30), (2026, 11, 30)),
        ("20261130T1830", (2026, 11, 30), (2026, 11, 30)),
        ("202611301830", (2026, 11, 30), (2026, 11, 30)),
        ("10h30 30/11/2026", (2026, 11, 30), (2026, 11, 30)),
        ("10:00 +01:00 Nov 30, 2026", (2026, 11, 30), (2026, 11, 30)),
        ("10:00:05,5+01 30/11/2026", (2026, 11, 30), (2026, 11, 30)),
    ],
)
def test_days_of(text, first, last):
    """Days and periods with one reading give their first and last day."""
    assert days_of(text) == (dt.date(*first), dt.date(*last))


@pytest.mark.parametrize(
    "text",
    [
        "01/11/2026",
        "1.11.2026",
        "01-11-2026 10:00",
        "30/11/26",
        "24-06-15",
        "12:30",
        "3Q2024",
        "2024-T2",
        "2024-T12",
        "M6 2024",
        "2024-6M",
        "02-M-2024",
        "02 T 2024",
        "112026",
        "Monday 112026",
        "05624",
        "10:00 01/11/2026",
        "Monday 01/11/2026",
        "10:00 01-2021",
        "01-2021 10:00",
        "10:00 2021-01",
        "2021-01 10:00",
        "2021-01T1000",
        "10h 01-2021",
        "10 am 01-2021",
        "Jan 2021 10:00",
        "10:00 January 2021",
        "10:00 2021",
        "2021 10:00",
        "10:00+0100 2021-01",
        "10:00:05,5 2021-01",
        "2021-01 10h 30m",
        "10.30 pm Jan 2021",
        "10 a.m. 01-2021",
        "01-2021T18:30",
        "2021, T10",
        "T1830 01.2021",
        "31/02/2026",
        "2024-",
        "2024-06-15/2024-06-20",
    ],
)
def test_days_of_refuses_guesses(text):
    """A day with two readings, and text that is no one day or period, are refused."""
    with pytest.raises(ValueError, match="in one way only"):
        days_of(text)


def test_days_of_today():
    """The word "today" is one day, whatever the clock does in between."""
    first, last = days_of("today")
    assert first == last


def test_where_clause_refuses_bad_filters():
    """Filter keys must be names, and lists must not be empty."""
    with pytest.raises(ValueError, match="must be field names"):
        where_clause({"1=1 OR x": "a"}, date_field="D")
    with pytest.raises(ValueError, match="at least one value"):
        where_clause({"Concelho": []}, date_field="D")
