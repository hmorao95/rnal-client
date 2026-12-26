"""Tests of the ``rnal`` command line, driven through ``main(argv)``."""

from __future__ import annotations

import sys

import pytest
import responses

from rnal import cli as cli_module
from rnal.cli import _filters, main
from tests.conftest import (
    ET,
    PROJECTS,
    add_layer,
    add_query,
    al_record,
    query_answer,
    sent,
)


def test_filters_parsing():
    """--filters takes a dict or ``field=a|b;other=c`` text."""
    assert _filters(None) is None
    assert _filters("  ") is None
    assert _filters({"Concelho": "Vila"}) == {"Concelho": "Vila"}
    assert _filters("Concelho=Vila A|Vila B; Modalidade=Moradia;") == {
        "Concelho": ["Vila A", "Vila B"],
        "Modalidade": "Moradia",
    }
    with pytest.raises(ValueError, match="must look like"):
        _filters("Concelho")


@pytest.mark.parametrize(
    "filters",
    ["Concelho=Vila A;Concelho=Vila B", "Concelho=Vila A|Vila B; CONCELHO =Vila C"],
)
def test_field_given_twice(filters):
    """A field given twice is refused: only its last value would be used."""
    with pytest.raises(ValueError, match=r"(?i)concelho twice.*concelho=a\|b"):
        _filters(filters)


@responses.activate
def test_no_empty_line_after_the_csv(capsys):
    """Fire ends the output with a line break; the CSV brings none of its own."""
    add_layer()
    add_query({"features": [{"attributes": {"Concelho": "Vila", "records": 1}}]})
    add_query(query_answer([al_record(1)]))
    main(["fields"])
    main(["counts", "Concelho"])
    main(["records", "--fields", "Concelho"])
    lines = capsys.readouterr().out.split("\n")
    assert lines.count("") == 1
    assert not lines[-1]


@responses.activate
def test_fields():
    """``fields`` prints the field descriptions as CSV."""
    add_layer()
    out = main(["fields"])
    assert out.startswith("field,type,label,codes\nOBJECTID,OID,")


@responses.activate
def test_count():
    """``count`` prints the number; bounds stay text."""
    add_query({"count": 5})
    assert main(["count", "--filters", "Concelho=Vila", "--start", "2024"]) == 5
    assert "DATE '2024-01-01'" in sent()[0]["where"]


@pytest.mark.parametrize(
    ("filters", "where"),
    [
        ("NrUtentes=4", "NrUtentes = 4"),
        ("NRUTENTES=4|6", "NRUTENTES IN (4, 6)"),
        ("Area=2.5", "Area = 2.5"),
        ("Concelho=0801;NrUtentes=4", "Concelho = '0801' AND NrUtentes = 4"),
        ("NrUtentes=four", "NrUtentes = 'four'"),
    ],
)
@responses.activate
def test_number_filters(filters, where):
    """Number fields get numbers; digits in a text field stay quoted text."""
    add_layer()
    add_query({"count": 5})
    assert main(["count", "--filters", filters]) == 5
    assert sent()[0]["where"] == where


@responses.activate
def test_day_filters():
    """A day of a date field is the whole day, without asking for the fields."""
    add_query({"count": 5})
    assert main(["count", "--filters", "DataRegisto=2024-06-15"]) == 5
    assert sent()[0]["where"] == (
        "(DataRegisto >= DATE '2024-06-15' AND DataRegisto < DATE '2024-06-16')"
    )
    assert len(responses.calls) == 1


@responses.activate
def test_text_filters_send_one_request():
    """The fields are read only for a filter value written as a number."""
    add_query({"count": 5})
    main(["count", "--filters", "Concelho=Vila"])
    assert len(responses.calls) == 1


@responses.activate
def test_counts_et():
    """``counts`` groups on the server, in the registry asked for."""
    add_query(
        {
            "features": [
                {
                    "attributes": {
                        "NUTSII": "Norte",
                        "records": 1,
                        "NrUnidAloj": 2,
                        "NrCamasFixas": 3,
                    }
                }
            ]
        },
        url=ET,
    )
    out = main(["--registry", "et", "counts", "NUTSII"])
    assert out == "NUTSII,records,NrUnidAloj,NrCamasFixas\nNorte,1,2,3"


@responses.activate
def test_counts_projects():
    """``--registry projects`` adds up new units and beds by decision date."""
    add_query(
        {
            "features": [
                {
                    "attributes": {
                        "NUTSII": "Norte",
                        "records": 2,
                        "NovasUnidAloj": 30,
                        "NovasCamas": 60,
                    }
                }
            ]
        },
        url=PROJECTS,
    )
    out = main(["--registry", "projects", "counts", "NUTSII", "--start", "2024"])
    assert out == "NUTSII,records,NovasUnidAloj,NovasCamas\nNorte,2,30,60"
    assert "DataDespachoSuperior >= DATE '2024-01-01'" in sent()[0]["where"]


@responses.activate
def test_records():
    """``records`` prints the records as CSV."""
    add_query(query_answer([al_record(1)]))
    out = main(["records", "--fields", "NrRNAL,Concelho", "--where", "NrUtentes > 1"])
    assert out.splitlines()[0].startswith("NrRNAL,")
    assert sent()[0]["where"] == "(NrUtentes > 1)"


@responses.activate
def test_to_file(tmp_path):
    """``to-file`` writes the file and reports the records."""
    add_query(query_answer([al_record(1), al_record(2)]))
    path = tmp_path / "al.csv"
    out = main(["to-file", str(path), "--end", "2024"])
    assert out == f"Wrote 2 records to {path}"
    assert path.read_text("utf-8").startswith("OBJECTID,NrRNAL")


@responses.activate
def test_cache_flags(tmp_path):
    """--cache-dir caches answers; --no-cache turns it off again."""
    add_query({"count": 1})
    main(["--cache-dir", str(tmp_path), "count"])
    main(["--cache-dir", str(tmp_path), "count"])
    assert len(sent()) == 1
    main(["--cache-dir", str(tmp_path), "--no-cache", "count"])
    assert len(sent()) == 2


@responses.activate
def test_query_error_exits_1(capsys):
    """An expected error prints a message and exits 1."""
    add_query({"error": {"code": 400, "message": "Failed to execute query."}})
    with pytest.raises(SystemExit) as info:
        main(["count", "--where", "Nope = 1"])
    assert info.value.code == 1
    assert "refused the query" in capsys.readouterr().err


def test_bad_registry_exits_1(capsys):
    """An unknown registry is refused."""
    with pytest.raises(SystemExit) as info:
        main(["--registry", "xx", "fields"])
    assert info.value.code == 1
    assert "registry must be one of" in capsys.readouterr().err


@responses.activate
def test_cli_entry_point(monkeypatch, capsys):
    """The console script prints the output once and returns None."""
    add_layer()
    monkeypatch.setattr(sys, "argv", ["rnal", "fields"])
    assert cli_module.cli() is None
    assert capsys.readouterr().out.startswith("field,type")
