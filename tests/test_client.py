"""Tests of :class:`rnal.RnalClient` against mocked map-server answers."""

from __future__ import annotations

import datetime as dt
import json
from urllib.parse import parse_qsl, urlsplit

import pandas as pd
import polars as pl
import pytest
import requests
import responses

from rnal import (
    PAGE_SIZE,
    RATE_LIMIT,
    BlockedError,
    QueryError,
    RnalClient,
    RnalError,
    RnalHTTPError,
)
from rnal import client as client_module
from rnal.client import _end_day, _names, _position, _start_day
from tests.conftest import (
    AL,
    DAY,
    ET,
    JAN_2024,
    PIP,
    PROJECTS,
    add_layer,
    add_query,
    al_fields,
    al_record,
    query_answer,
    sent,
)


def test_bounds():
    """Bounds take days, periods and dates; ``end`` keeps a period whole."""
    assert _start_day(None) is None
    assert _end_day(None) is None
    assert _start_day("2024-Q2") == dt.date(2024, 4, 1)
    assert _start_day(dt.date(2024, 5, 6)) == dt.date(2024, 5, 6)
    assert _start_day(dt.datetime(2024, 5, 6, 9, tzinfo=dt.UTC)) == dt.date(2024, 5, 6)
    assert _end_day("2024-02") == dt.date(2024, 2, 29)
    assert _end_day(dt.date(2024, 5, 6)) == dt.date(2024, 5, 6)
    assert _end_day(dt.datetime(2024, 5, 6, 9, tzinfo=dt.UTC)) == dt.date(2024, 5, 6)


@pytest.mark.parametrize(
    "end", ["2024-06-15", " 2024-06-15 ", "2024-06-15T18:30", dt.date(2024, 6, 15)]
)
@responses.activate
def test_end_day_is_kept(client, end):
    """A day given as ``end`` is the last one kept, as text, with a time or as a date."""
    add_query({"count": 3})
    assert client.count(start="2024-06-15", end=end) == 3
    assert sent()[0]["where"] == (
        "DataRegisto >= DATE '2024-06-15' AND DataRegisto < DATE '2024-06-16'"
    )


@pytest.mark.parametrize("bound", ["start", "end"])
def test_day_with_two_readings(client, bound):
    """A day that can be read in two ways is refused before any request."""
    with pytest.raises(ValueError, match="in one way only"):
        client.count(**{bound: "01/11/2026"})


@responses.activate
def test_filter_by_day(client):
    """A day in ``filters`` selects what the same ``start`` and ``end`` select."""
    day = dt.date(2024, 6, 15)
    for _ in range(2):
        add_query({"count": 8})
    assert client.count({"DataRegisto": day}) == client.count(start=day, end=day)
    by_filter, by_bounds = (q["where"] for q in sent())
    assert by_filter == f"({by_bounds})"


@responses.activate
def test_filter_with_values_of_a_frame(client):
    """Numbers and times of a frame select its records again."""
    add_query(query_answer([al_record(1), al_record(2)]))
    add_query({"count": 2})
    frame = client.records()
    client.count({"NrRNAL": frame["NrRNAL"], "DataRegisto": frame["DataRegisto"].max()})
    assert sent()[1]["where"] == (
        "NrRNAL IN (1001, 1002) AND DataRegisto = DATE '2024-01-03'"
    )


def test_helpers():
    """Field lists and positions are read leniently."""
    assert _names(None) is None
    assert _names(" , ") is None
    assert _names("Concelho, Modalidade") == ["Concelho", "Modalidade"]
    assert _names(["NUTSII"]) == ["NUTSII"]
    assert _position("40,5 ; -8,25") == (40.5, -8.25)
    assert _position("40.5;-8.25") == (40.5, -8.25)
    assert _position("38 ; -9") == (38.0, -9.0)
    assert _position("north ; west") == (None, None)
    assert _position(None) == (None, None)


@pytest.mark.parametrize(
    ("text", "position"),
    [
        ("40,5-8,25", (40.5, -8.25)),
        ("40,5, -8,25", (40.5, -8.25)),
        (" 40.5 -8.25 ", (40.5, -8.25)),
        ("40,5, 8,25", (None, None)),
        ("40,5", (None, None)),
        ("40,5 ; -8,25 ; 3,5", (None, None)),
        ("", (None, None)),
    ],
)
def test_position_without_semicolon(text, position):
    """A longitude with its minus sign is read without the semicolon too."""
    assert _position(text) == position


def test_rate_limit():
    """The client keeps to one request a second."""
    assert RATE_LIMIT.requests_per_second == pytest.approx(1.0)
    assert RnalClient.rate_limit is RATE_LIMIT


@responses.activate
def test_fields(client):
    """Fields are described once per registry; the geometry is left out."""
    add_layer()
    frame = client.fields()
    client.fields("al")
    assert frame["field"].tolist()[:3] == ["OBJECTID", "NrRNAL", "Denominacao"]
    assert "Shape" not in frame["field"].tolist()
    row = frame.set_index("field").loc["Modalidade"]
    assert row["type"] == "String"
    assert row["codes"] == "Moradia=Moradia; Apartamento=Apartamento"
    assert len(responses.calls) == 1
    assert sent("6") == [{"f": "json"}]


@responses.activate
def test_count(client):
    """``count`` sends the where clause and returns the number."""
    add_query({"count": 42})
    assert client.count({"Concelho": "Vila Inventada"}, start="2024", end="2024") == 42
    assert sent() == [
        {
            "where": (
                "Concelho = 'Vila Inventada' AND DataRegisto >= DATE '2024-01-01' "
                "AND DataRegisto < DATE '2025-01-01'"
            ),
            "returnCountOnly": "true",
            "f": "json",
        }
    ]


@responses.activate
def test_count_without_number(client):
    """An answer without a count is an error."""
    add_query({"features": []})
    with pytest.raises(RnalError, match="sent no count"):
        client.count()


@responses.activate
def test_records_typed(client):
    """Records are typed by the field definitions and gain a position."""
    add_query(query_answer([al_record(1), al_record(2), al_record(3)]))
    frame = client.records()
    assert frame.columns.tolist() == [
        "OBJECTID",
        "NrRNAL",
        "Denominacao",
        "DataRegisto",
        "Modalidade",
        "NrUtentes",
        "Area",
        "LatLong",
        "Concelho",
        "latitude",
        "longitude",
    ]
    assert frame["NrRNAL"].dtype == "Int64"
    assert frame["Area"].dtype == "float64"
    assert frame["DataRegisto"].dt.strftime("%Y-%m-%d").tolist() == [
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
    ]
    assert frame["Denominacao"].iloc[0] == "Casa Inventada 1"
    assert frame["latitude"].tolist() == pytest.approx([40.1, 40.2, 40.3])
    assert frame["longitude"].iloc[0] == pytest.approx(-8.1)
    query = sent()[0]
    assert query["where"] == "1=1"
    assert query["outFields"] == "*"
    assert query["returnGeometry"] == "false"
    assert query["orderByFields"] == "OBJECTID"


@responses.activate
def test_records_missing_values(client):
    """Nulls stay missing in every type."""
    record = dict.fromkeys(al_record(1)) | {"OBJECTID": 1}
    add_query(query_answer([record]))
    frame = client.records()
    assert frame["NrUtentes"].isna().all()
    assert frame["DataRegisto"].isna().all()
    assert frame["latitude"].isna().all()


@responses.activate
def test_records_pages(client, monkeypatch):
    """Records are asked for page by page until a short page."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 2)
    add_query(query_answer([al_record(1), al_record(2)], exceeded=True))
    add_query(query_answer([al_record(3), al_record(4)], exceeded=True))
    add_query(query_answer([al_record(5)]))
    frame = client.records(
        {"Modalidade": ["Moradia", "Apartamento"]}, fields=["NrRNAL", "Concelho"]
    )
    assert frame["NrRNAL"].tolist() == [1001, 1002, 1003, 1004, 1005]
    first = "Modalidade IN ('Moradia', 'Apartamento')"
    assert [q["where"] for q in sent()] == [
        first,
        f"{first} AND OBJECTID > 2",
        f"{first} AND OBJECTID > 4",
    ]
    assert {q["resultOffset"] for q in sent()} == {"0"}
    assert {q["resultRecordCount"] for q in sent()} == {"2"}


@pytest.mark.parametrize(
    ("fields", "asked", "returned"),
    [
        (["NrRNAL", "Concelho"], "NrRNAL,Concelho,OBJECTID", False),
        ("objectid,NrRNAL", "objectid,NrRNAL", True),
        (None, "*", True),
    ],
)
@responses.activate
def test_object_id_is_returned_only_when_asked_for(client, fields, asked, returned):
    """The pages need ``OBJECTID``; the frame has it only if the caller wants it."""
    add_query(query_answer([al_record(1)]))
    frame = client.records(fields=fields)
    assert sent()[0]["outFields"] == asked
    assert ("OBJECTID" in frame.columns) is returned


@responses.activate
def test_records_server_limit_below_page(client, monkeypatch):
    """A short page flagged as exceeding the limit is not the last one."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 3)
    add_query(query_answer([al_record(1)], exceeded=True))
    add_query(query_answer([]))
    assert len(client.records()) == 1
    assert len(sent()) == 2


@pytest.mark.parametrize(
    "pages",
    [
        [([1, 2], True), ([], True)],
        [([], True)],
        [([1, 2], True), ([1, 2], True)],
    ],
    ids=["empty", "first empty", "repeated"],
)
@responses.activate
def test_records_page_without_a_new_record(client, monkeypatch, pages):
    """A page without a new record that says more follow is not the end."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 2)
    for ids, exceeded in pages:
        add_query(query_answer([al_record(n) for n in ids], exceeded=exceeded))
    with pytest.raises(RnalError, match="without a new record"):
        client.records()
    assert len(sent()) == len(pages)


@responses.activate
def test_records_too_many_pages(client, monkeypatch):
    """A server that never stops paging is cut off."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 1)
    monkeypatch.setattr(client_module, "_MAX_PAGES", 2)
    add_query(query_answer([al_record(1)]))
    with pytest.raises(RnalError, match="kept sending pages"):
        client.records()


@responses.activate
def test_records_pages_beyond_the_most(client, monkeypatch):
    """New records without end are cut off too."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 1)
    monkeypatch.setattr(client_module, "_MAX_PAGES", 2)
    add_query(query_answer([al_record(1)]))
    add_query(query_answer([al_record(2)]))
    with pytest.raises(RnalError, match="kept sending pages after 2"):
        client.records()


class Layer:
    """A made-up layer that pages as ArcGIS does and can change between pages."""

    def __init__(self, size):
        """Fill the layer with records 1 to ``size``."""
        self.ids = list(range(1, size + 1))
        # What happens before the request of this number (1, 2...) is answered.
        self.before = {}
        self.requests = 0
        responses.add_callback(responses.GET, f"{AL}/query", callback=self.answer)

    def answer(self, request):
        """Answer a query for records or for their count."""
        self.requests += 1
        self.before.get(self.requests, lambda: None)()
        query = dict(parse_qsl(urlsplit(request.url).query))
        last = query["where"].partition("OBJECTID > ")[2]
        ids = [n for n in self.ids if n > int(last or 0)]
        start, size = int(query["resultOffset"]), int(query["resultRecordCount"])
        page = ids[start : start + size]
        fields = [{"name": "OBJECTID", "type": "esriFieldTypeOID"}]
        records = [{"OBJECTID": n} for n in page]
        answer = query_answer(records, fields, exceeded=start + size < len(ids))
        return 200, {"Content-Type": "application/json"}, json.dumps(answer)

    def remove(self, *ids):
        """Take records out of the layer."""
        self.ids = [n for n in self.ids if n not in ids]


def _dropped():
    """Drop the connection."""
    raise requests.ConnectionError


@responses.activate
def test_records_that_leave_between_pages(client, monkeypatch):
    """Records that leave the registry during a download hide no others."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 10)
    layer = Layer(49)
    layer.before[3] = lambda: layer.remove(3, 5, 7, 12, 18)
    found = client.records()["OBJECTID"].tolist()
    assert found == list(range(1, 50))
    assert layer.requests == 5


@responses.activate
def test_cache_after_an_interrupted_download(tmp_path, monkeypatch):
    """A download begun again mixes no old pages with new ones."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 10)
    layer = Layer(50)
    layer.before[3] = _dropped
    with RnalClient(cache_dir=tmp_path, max_retries=0) as client:
        with pytest.raises(requests.ConnectionError):
            client.records()
        layer.remove(3, 5, 7, 12, 18)
        assert client.records()["OBJECTID"].tolist() == layer.ids
    assert layer.requests == 3 + 5


@pytest.mark.parametrize(("size", "again"), [(9, 0), (10, 2), (11, 2)])
@responses.activate
def test_only_whole_answers_are_cached(tmp_path, monkeypatch, size, again):
    """Records of one page are kept; a page that another one follows is not."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 10)
    layer = Layer(size)
    with RnalClient(cache_dir=tmp_path) as client:
        assert len(client.records()) == size
        first = layer.requests
        assert len(client.records()) == size
    assert layer.requests - first == again


@responses.activate
def test_long_grouped_totals_are_cached(tmp_path, monkeypatch):
    """Grouped totals are one answer, kept also with more groups than a page has."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 2)
    rows = [{"Concelho": f"Vila {n}", "records": n, "NrUtentes": n} for n in (1, 2, 3)]
    add_query(_groups(rows, Concelho="String"))
    with RnalClient(cache_dir=tmp_path) as client:
        assert [len(client.counts("Concelho")) for _ in range(2)] == [3, 3]
    assert len(sent()) == 1


@responses.activate
def test_requests_for_the_whole_registry(client):
    """The page size of the client takes 111,703 records in twelve requests."""
    layer = Layer(111_703)
    assert len(client.records(fields="OBJECTID")) == 111_703
    assert layer.requests == 12


@pytest.mark.parametrize("fields", [[], "", " , "])
def test_no_field_chosen(client, fields):
    """An empty choice of fields is refused; it would fetch names and addresses."""
    with pytest.raises(ValueError, match="at least one field"):
        client.records(fields=fields)


@responses.activate
def test_records_empty_without_fields(client):
    """An empty answer without field definitions takes the layer's."""
    add_query({"features": []})
    add_layer()
    frame = client.records({"Concelho": "Nenhuma"})
    assert frame.empty
    assert "NrRNAL" in frame.columns
    assert frame["NrRNAL"].dtype == "Int64"


@responses.activate
def test_establishments_and_units(client):
    """The shortcuts ask the right layers, by the right date."""
    add_query(query_answer([al_record(1)]))
    add_query(query_answer([]), url=ET)
    assert len(client.units(start="2024-01")) == 1
    assert client.establishments({"TipologiaET": "Hotel"}, start="2020").empty
    calls = [str(c.request.url) for c in responses.calls]
    assert calls[0].startswith(f"{AL}/query")
    assert calls[1].startswith(f"{ET}/query")
    assert "DataTituloValAbert" in sent()[1]["where"]


@responses.activate
def test_projects_and_prior_requests(client):
    """Projects and prior requests are dated by the decision."""
    record = {"OBJECTID": 1, "NovasCamas": -4, "DataDespachoSuperior": 0}
    fields = [
        {"name": "OBJECTID", "type": "esriFieldTypeOID"},
        {"name": "NovasCamas", "type": "esriFieldTypeInteger"},
        {"name": "DataDespachoSuperior", "type": "esriFieldTypeDate"},
    ]
    add_query(query_answer([record], fields), url=PROJECTS)
    add_query(query_answer([], fields), url=PIP)
    frame = client.projects({"AlteracoesETClass": "Sim"}, start="2024", end="2024")
    assert frame["NovasCamas"].tolist() == [-4]
    assert frame["DataDespachoSuperior"].iloc[0] == pd.Timestamp("1970-01-01")
    assert client.records(registry="pip").empty
    assert sent()[0]["where"] == (
        "AlteracoesETClass = 'Sim' AND DataDespachoSuperior >= DATE '2024-01-01' "
        "AND DataDespachoSuperior < DATE '2025-01-01'"
    )
    calls = [str(c.request.url) for c in responses.calls]
    assert calls[0].startswith(f"{PROJECTS}/query")
    assert calls[1].startswith(f"{PIP}/query")


@responses.activate
def test_counts_projects(client):
    """Project counts add up new units and beds."""
    add_query({"features": []}, url=PROJECTS)
    frame = client.counts("NUTSII", registry="projects")
    assert frame.columns.tolist() == [
        "NUTSII",
        "records",
        "NovasUnidAloj",
        "NovasCamas",
    ]
    statistics = json.loads(sent()[0]["outStatistics"])
    assert [s["onStatisticField"] for s in statistics[1:]] == [
        "NovasUnidAloj",
        "NovasCamas",
    ]


@responses.activate
def test_start_after_end(client):
    """A reversed range is refused before any request."""
    with pytest.raises(ValueError, match="is after end"):
        client.records(start="2025", end="2024")
    assert not responses.calls


@responses.activate
def test_counts(client):
    """``counts`` asks for grouped statistics and types them."""
    add_query(
        {
            "features": [
                {"attributes": {"Concelho": "Vila B", "records": 3, "NrUtentes": 9}},
                {"attributes": {"Concelho": "Vila A", "records": 2, "NrUtentes": None}},
            ]
        }
    )
    frame = client.counts("Concelho", {"Modalidade": "Moradia"})
    assert frame["Concelho"].tolist() == ["Vila A", "Vila B"]
    assert frame["records"].tolist() == [2, 3]
    assert frame["NrUtentes"].dtype == "Int64"
    query = sent()[0]
    assert query["groupByFieldsForStatistics"] == "Concelho"
    assert query["orderByFields"] == "Concelho"
    statistics = json.loads(query["outStatistics"])
    assert [s["statisticType"] for s in statistics] == ["count", "sum"]
    assert statistics[1]["onStatisticField"] == "NrUtentes"


@responses.activate
def test_counts_et(client):
    """ET counts add up units and beds."""
    add_query({"features": []}, url=ET)
    frame = client.counts(["NUTSII", "TipologiaET"], registry="et")
    assert frame.columns.tolist() == [
        "NUTSII",
        "TipologiaET",
        "records",
        "NrUnidAloj",
        "NrCamasFixas",
    ]
    assert sent()[0]["groupByFieldsForStatistics"] == "NUTSII,TipologiaET"


def _groups(rows, **types):
    """Return a grouped answer; ``types`` gives a field's type without its prefix."""
    return {
        "fields": [
            {"name": name, "type": f"esriFieldType{types.get(name, 'Integer')}"}
            for name in rows[0]
        ],
        "features": [{"attributes": row} for row in rows],
    }


@responses.activate
def test_counts_are_typed_as_records(client):
    """Groups by date and by number have the types of ``records``."""
    rows = [
        {"DataRegisto": None, "Area": 1.5, "records": 1, "NrUtentes": 2},
        {"DataRegisto": JAN_2024 - DAY, "Area": None, "records": 3, "NrUtentes": 4},
        {"DataRegisto": -DAY, "Area": 2.0, "records": 5, "NrUtentes": 6},
    ]
    add_query(_groups(rows, DataRegisto="Date", Area="Double"))
    add_query(query_answer([al_record(1)]))
    frame = client.counts("DataRegisto,Area")
    records = client.records()
    assert frame["DataRegisto"].dtype == records["DataRegisto"].dtype
    assert frame["Area"].dtype == records["Area"].dtype
    assert frame["DataRegisto"].tolist() == [
        pd.Timestamp("1969-12-31"),
        pd.Timestamp("2023-12-31"),
        pd.NaT,
    ]
    assert frame["records"].tolist() == [5, 3, 1]


@pytest.mark.parametrize("field", ["NrUtentes", "nrutentes"])
@responses.activate
def test_counts_by_capacity(client, field):
    """A capacity field to group by is not summed too: the server refuses that."""
    add_query(_groups([{field: 4, "records": 7}, {field: 2, "records": 5}]))
    frame = client.counts(field)
    assert frame.columns.tolist() == [field, "records"]
    assert frame[field].dtype == "Int64"
    assert dict(zip(frame[field], frame["records"], strict=True)) == {2: 5, 4: 7}
    statistics = json.loads(sent()[0]["outStatistics"])
    assert [s["outStatisticFieldName"] for s in statistics] == ["records"]


@responses.activate
def test_counts_by_one_of_two_capacities(client):
    """The other capacity field is still summed."""
    row = {"NrUnidAloj": 10, "records": 2, "NrCamasFixas": 45}
    add_query(_groups([row]), url=ET)
    frame = client.counts("NrUnidAloj", registry="et")
    assert frame.to_dict("records") == [row]


@responses.activate
def test_counts_add_up_groups_equal_after_trimming(client):
    """Groups that differ only in outer spaces are one group, as in ``records``."""
    rows = [
        {"Concelho": " Vila", "Modalidade": "A", "records": 1, "NrUtentes": 4},
        {"Concelho": "Outra ", "Modalidade": "A", "records": 7, "NrUtentes": None},
        {"Concelho": "Vila", "Modalidade": "A", "records": 393, "NrUtentes": 900},
        {"Concelho": "Vila", "Modalidade": "B", "records": 2, "NrUtentes": 3},
        {"Concelho": "Outra", "Modalidade": "A", "records": 1, "NrUtentes": None},
        {"Concelho": None, "Modalidade": "A", "records": 6, "NrUtentes": 5},
        {"Concelho": "Vila ", "Modalidade": "A", "records": 1, "NrUtentes": None},
    ]
    add_query(_groups(rows, Concelho="String", Modalidade="String"))
    frame = client.counts(["Concelho", "Modalidade"])
    assert frame.columns.tolist() == ["Concelho", "Modalidade", "records", "NrUtentes"]
    assert frame["Concelho"].tolist()[:3] == ["Outra", "Vila", "Vila"]
    assert frame["Concelho"].isna().tolist() == [False, False, False, True]
    assert frame["records"].tolist() == [8, 395, 2, 6]
    assert frame["NrUtentes"].tolist() == [pd.NA, 904, 3, 5]
    assert frame["NrUtentes"].dtype == "Int64"
    assert frame["Concelho"].dtype == object  # as in records


def test_counts_need_a_group(client):
    """``counts`` needs a field to group by."""
    with pytest.raises(ValueError, match="group by"):
        client.counts(" ")


@responses.activate
def test_query_error(client):
    """ArcGIS's error object, sent with HTTP 200, becomes QueryError."""
    add_query(
        {"error": {"code": 400, "message": "Failed to execute query.", "details": []}}
    )
    with pytest.raises(QueryError) as info:
        client.count(where="Nope = 1")
    assert info.value.code == 400


@responses.activate
def test_query_error_without_code(client):
    """An error object without a numeric code still raises."""
    add_query({"error": {"code": "x", "message": "Odd."}})
    with pytest.raises(QueryError) as info:
        client.count()
    assert info.value.code is None


@responses.activate
def test_not_json(client):
    """A body that is not a JSON object is an error."""
    add_query("not json", content_type="application/json")
    add_query("[1, 2]")
    with pytest.raises(RnalError, match="other than JSON"):
        client.count()
    with pytest.raises(RnalError, match="unexpected shape"):
        client.count(start="2024")


@responses.activate
def test_web_page_is_blocked(client):
    """An HTML answer is a block or an outage."""
    add_query("<html>Access denied</html>", status=403, content_type="text/html")
    with pytest.raises(BlockedError, match="web page") as info:
        client.count()
    assert "too long" not in str(info.value)


@responses.activate
def test_web_page_for_a_long_address(client):
    """A long list of filter values can be the reason, so the message says it."""
    add_query("<html>Too long</html>", status=414, content_type="text/html")
    with pytest.raises(BlockedError, match="filter values in parts"):
        client.count({"NrRNAL": range(1000, 2000)})


@responses.activate
def test_error_status(client):
    """A plain error status becomes RnalHTTPError after the retries."""
    for _ in range(10):
        add_query('{"message": "Gone"}', status=404)
    with pytest.raises(RnalHTTPError) as info:
        client.count()
    assert info.value.status_code == 404
    assert info.value.url == f"{AL}/query"


@responses.activate
def test_error_text(client):
    """Tags are taken out of an error text, in linear time.

    A pattern that rescans the text from every "<" would take over a minute.
    """
    add_query("<b>Gone</b> &amp; away", status=404, content_type="text/plain")
    with pytest.raises(RnalHTTPError) as info:
        client.count()
    assert info.value.detail == "Gone & away"
    responses.reset()
    add_query("<" * 500_000, status=404, content_type="text/plain")
    with pytest.raises(RnalHTTPError) as info:
        client.count()
    assert info.value.detail == "<" * 200


@responses.activate
def test_retry_on_503(client, sleeps):
    """A 503 is retried with a wait."""
    add_query("busy", status=503, content_type="text/plain")
    add_query({"count": 1})
    assert client.count() == 1
    assert sleeps


@responses.activate
def test_as_polars(client):
    """``as_polars`` returns a polars frame."""
    add_query(query_answer([al_record(1), al_record(2)]))
    frame = client.records(as_polars=True)
    assert isinstance(frame, pl.DataFrame)
    assert frame.height == 2


@responses.activate
def test_to_file(client, tmp_path):
    """``to_file`` writes the records and returns the count."""
    add_query(query_answer([al_record(1), al_record(2)]))
    path = tmp_path / "al.csv"
    assert client.to_file(path, {"Concelho": "Vila Inventada"}) == 2
    assert pd.read_csv(path)["NrRNAL"].tolist() == [1001, 1002]


@responses.activate
def test_cache(tmp_path):
    """With a cache folder, the same query is sent once."""
    add_query({"count": 7})
    for _ in range(2):
        with RnalClient(cache_dir=tmp_path) as client:
            assert client.count() == 7
    assert len(sent()) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"error": {"code": 500, "message": "Error performing query operation"}},
        '{"count": 11',
        "[1, 2]",
    ],
    ids=["error object", "cut short", "list"],
)
@responses.activate
def test_errors_are_not_cached(tmp_path, body):
    """A passing error sent with HTTP 200 is asked again, not repeated."""
    add_query(body)
    add_query({"count": 7})
    with RnalClient(cache_dir=tmp_path) as client:
        with pytest.raises(RnalError):
            client.count()
        assert [client.count(), client.count()] == [7, 7]
    assert len(sent()) == 2


def test_page_size():
    """Pages stay well below the server's 200,000-record limit."""
    assert 1_000 <= PAGE_SIZE <= 50_000
    assert al_fields()[0]["name"] == "OBJECTID"
