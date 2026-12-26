"""The HTTP and data layer: :class:`RnalClient`.

Turismo de Portugal publishes the national registries of short-term rental
units (Alojamento Local, RNAL) and of tourist establishments (RNET), and the
projects and prior information requests of tourist establishments it gave a
favourable opinion on, as layers of an ArcGIS map server. This client asks the layers' ``query``
endpoint for records, counts and grouped totals, and returns typed frames.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import re
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack, overload, override

import pandas as pd
from wrapkit.client import BaseClient
from wrapkit.frames import as_polars as to_polars
from wrapkit.http import RateLimit, RetryPolicy
from wrapkit.io import write_frame
from wrapkit.log import package_logger

from rnal.exceptions import BlockedError, QueryError, RnalError, RnalHTTPError
from rnal.registries import days_of, registry_of, where_clause

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    import polars as pl
    import requests
    from wrapkit.client import ClientOptions

    from rnal.registries import Registry, RegistryName

__all__ = ["PAGE_SIZE", "RATE_LIMIT", "ROOT", "RnalClient"]

#: The map server's services; each registry is a layer below it.
ROOT = "https://geo.turismodeportugal.pt/server/rest/services/TDP"

#: The request limit the client keeps to. The server publishes none and
#: sends no rate-limit headers; one request a second is the client's choice.
RATE_LIMIT = RateLimit(
    requests_per_second=1.0,
    source="none published (no rate-limit headers); one a second chosen",
)

#: Records asked for per request. The server allows up to 200,000; pages of
#: 10,000 records are about 6 MB each, so the whole AL registry (about
#: 112,000 units) takes a dozen requests.
PAGE_SIZE = 10_000

# Names the source in error messages.
_SOURCE = "Turismo de Portugal's map server (geo.turismodeportugal.pt)"

# ArcGIS field types read as whole numbers, decimals and dates.
_INTEGERS = frozenset(
    {"esriFieldTypeOID", "esriFieldTypeInteger", "esriFieldTypeSmallInteger"}
)
_DECIMALS = frozenset({"esriFieldTypeDouble", "esriFieldTypeSingle"})
_DATES = frozenset({"esriFieldTypeDate", "esriFieldTypeDateOnly"})

# Fields of the layer that are not data: the map geometry.
_SKIPPED = frozenset({"esriFieldTypeGeometry"})

# The record number of every layer: unique, and the order of the pages.
_ID = "OBJECTID"

# The published position: "40,1234 ; -8,1234" (decimal commas).
_LATLONG = "LatLong"

# A position without the semicolon: "40,1234-8,1234", "40,1234, -8,1234". The
# minus sign of the longitude tells where it starts. Text with a semicolon never
# matches.
_NO_SEMICOLON = re.compile(r"\s*(\d+[.,]\d+)[\s,]*(-\d+[.,]\d+)\s*")

# Longer addresses than this were not tried on the server; one of 3,134 characters
# (300 registration numbers in a filter) was answered.
_LONG_ADDRESS = 4_000

# The most pages read in one call: far more than any registry needs.
_MAX_PAGES = 1_000


def _start_day(value: dt.date | str | None) -> dt.date | None:
    """Read a ``start`` bound.

    Args:
        value: A ``date``, text (``2024``, ``2024-Q2``, ``2024-06``,
            ``2024-06-15``) or ``None``.

    Returns:
        The first day kept, or ``None``.

    Raises:
        ValueError: If the text is not a period or day, or can be read in two
            ways.
    """  # ruff: ignore[extraneous-docstring-exception] - raised by days_of
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return days_of(value)[0]


def _end_day(value: dt.date | str | None) -> dt.date | None:
    """Read an ``end`` bound; a day is kept, and a period is kept whole.

    Args:
        value: A ``date``, text (``2024-06`` ends on 30 June) or ``None``.

    Returns:
        The last day kept, or ``None``.

    Raises:
        ValueError: If the text is not a period or day, or can be read in two
            ways.
    """  # ruff: ignore[extraneous-docstring-exception] - raised by days_of
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return days_of(value)[1]


def _names(value: str | Sequence[str] | None) -> list[str] | None:
    """Turn one field name or a list of them into a list.

    Args:
        value: ``"Concelho"``, ``"Concelho,Modalidade"``, a list, or
            ``None``.

    Returns:
        The names, trimmed, or ``None``.
    """
    if value is None:
        return None
    items = value.split(",") if isinstance(value, str) else list(value)
    names = [str(v).strip() for v in items if str(v).strip()]
    return names or None


def _position(text: object) -> tuple[float | None, float | None]:
    """Read a published position.

    Args:
        text: ``"40,1234 ; -8,1234"`` (latitude, then longitude, decimal
            commas), the same without the semicolon, or anything else.

    Returns:
        Latitude and longitude, or ``(None, None)`` if they cannot be read.
    """
    if not isinstance(text, str):
        return None, None
    joined = _NO_SEMICOLON.fullmatch(text)
    lat, lon = joined.groups() if joined else text.partition(";")[::2]
    try:
        return float(lat.strip().replace(",", ".")), float(
            lon.strip().replace(",", ".")
        )
    except ValueError:
        return None, None


def _typed_column(column: pd.Series[Any], kind: object) -> pd.Series[Any]:
    """Type one column by its field's ArcGIS type.

    Args:
        column: The values as sent.
        kind: The type (``esriFieldTypeDate``...); text if unknown.

    Returns:
        Whole numbers as ``Int64``, decimals as ``float64``, dates as datetimes,
        anything else as it is, text trimmed.
    """
    if kind in _INTEGERS:
        return pd.to_numeric(column, errors="coerce").astype("Int64")
    if kind in _DECIMALS:
        return pd.to_numeric(column, errors="coerce").astype("float64")
    if kind in _DATES:
        # Missing values stay out: pandas 2.2 fails on them in some runs.
        millis = pd.to_numeric(column, errors="coerce").dropna()
        return pd.to_datetime(millis, unit="ms").reindex(column.index)
    return column.map(lambda v: v.strip() if isinstance(v, str) else v).astype(object)


def _typed(
    rows: list[dict[str, Any]], fields: Sequence[dict[str, Any]]
) -> pd.DataFrame:
    """Type the records of a query by the layer's field definitions.

    Args:
        rows: The records' ``attributes``.
        fields: The field definitions of the answer (name and type).

    Returns:
        One row per record, the fields in the server's order: whole numbers
        as ``Int64``, decimals as ``float64``, dates as datetimes (Lisbon
        clock time, no time zone), text trimmed. A ``LatLong`` field adds
        ``latitude`` and ``longitude`` columns.
    """
    kept = [f for f in fields if f.get("type") not in _SKIPPED]
    names = [str(f["name"]) for f in kept]
    frame = pd.DataFrame.from_records(rows, columns=names)
    for spec in kept:
        name = str(spec["name"])
        frame[name] = _typed_column(frame[name], spec.get("type"))
    if _LATLONG in frame.columns:
        pairs = [_position(v) for v in frame[_LATLONG]]
        frame["latitude"] = pd.Series([p[0] for p in pairs], dtype="float64")
        frame["longitude"] = pd.Series([p[1] for p in pairs], dtype="float64")
    return frame


def _query_where(
    registry: Registry,
    filters: dict[str, object] | None,
    start: dt.date | str | None,
    end: dt.date | str | None,
    where: str | None,
) -> str:
    """Build a query's ``where`` clause.

    Args:
        registry: The registry.
        filters: See :meth:`RnalClient.records`.
        start: See :meth:`RnalClient.records`.
        end: See :meth:`RnalClient.records`.
        where: See :meth:`RnalClient.records`.

    Returns:
        The clause.

    Raises:
        ValueError: If ``start`` is after ``end``.
    """
    first, last = _start_day(start), _end_day(end)
    if first is not None and last is not None and first > last:
        msg = f"start ({first}) is after end ({last})."
        raise ValueError(msg)
    return where_clause(
        filters, date_field=registry.date_field, start=first, end=last, where=where
    )


class RnalClient(BaseClient):
    """Client for Turismo de Portugal's registries of tourist accommodation.

    Four registries are served (``registry``): ``al``, the Registo Nacional
    de Alojamento Local, short-term rental units; ``et``, the tourist
    establishments open today (hotels and the like); ``projects``, the
    projects of new or altered tourist establishments with a favourable
    opinion from Turismo de Portugal; and ``pip``, prior information
    requests with a favourable opinion. See their fields with
    :meth:`fields`.

    ``al`` and ``et`` hold what is registered now. Units that have left are in
    no count, so units counted by registration year are those still there.

    The client keeps to :data:`RATE_LIMIT`, one request a second. Answers
    can be cached on disk (off by default) for six hours; errors and records
    of more than one page are not.

    Example:
        >>> from rnal import RnalClient
        >>> with RnalClient() as client:  # doctest: +SKIP
        ...     lisbon = client.units({"Concelho": "Lisboa"}, start="2024")
        ...     by_type = client.counts("Modalidade", {"Distrito": "Faro"})
    """

    distribution: ClassVar[str] = "rnal-client"
    project_url: ClassVar[str] = "https://github.com/hmorao95/rnal-client"
    default_base_url: ClassVar[str] = ROOT
    default_timeout: ClassVar[float] = 120.0
    rate_limit = RATE_LIMIT
    retry_policy: ClassVar[RetryPolicy] = RetryPolicy(
        statuses=frozenset({429, 500, 502, 503, 504}),
        retry_after_statuses=frozenset({429, 503}),
    )
    logger = package_logger("rnal")
    error_class: ClassVar[type[Exception]] = RnalError
    default_cache_ttl: ClassVar[float] = 6 * 3600.0
    force_user_agent: ClassVar[bool] = True

    def __init__(self, **options: Unpack[ClientOptions]) -> None:
        """Set the client up; performs no network access.

        Args:
            **options: Keyword-only options of wrapkit's ``BaseClient``:
                ``timeout`` (seconds, default 120), ``session`` (a
                ``requests.Session`` to send through), ``requests_per_second``
                (at most 1), ``max_retries``, ``cache_dir`` (a folder, or
                wrapkit's ``DEFAULT_CACHE_DIR`` for ``~/.cache/rnal``;
                ``None``, the default, turns the cache off) and
                ``cache_ttl`` (seconds, default six hours).
        """
        super().__init__(**options)
        # Layer descriptions already read, by registry.
        self._layers: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------ #
    # HTTP
    # ------------------------------------------------------------------ #
    @override
    def _check(self, resp: requests.Response, label: str) -> None:
        """Map a web page or an error status to the package's errors.

        Args:
            resp: The answer.
            label: The request's name, for messages.

        Raises:
            BlockedError: For an HTML answer.
            RnalHTTPError: For a status of 400 or more.
        """
        if "html" in resp.headers.get("Content-Type", "").lower():
            msg = (
                f"{_SOURCE} answered {label} with a web page (HTTP "
                f"{resp.status_code}), not data: a block or an outage. Wait "
                "and retry later."
            )
            if len(resp.url) > _LONG_ADDRESS:
                msg += (
                    f" Or the address is too long ({len(resp.url)} characters): "
                    "give a long list of filter values in parts."
                )
            raise BlockedError(msg)
        if resp.status_code >= 400:  # ruff: ignore[magic-value-comparison] - the first error status
            # "<" is excluded inside a tag, so a run of them takes linear time.
            plain = re.sub(r"<[^<>]+>", " ", resp.text)
            text = " ".join(html.unescape(plain).split())
            raise RnalHTTPError(resp.status_code, resp.url.split("?", 1)[0], text[:200])

    @override
    def _cacheable(self, resp: requests.Response) -> bool:
        """Keep only whole answers in the disk cache.

        ArcGIS sends its errors with HTTP 200, so they pass :meth:`_check`. The
        first page of a longer answer is asked for again with the others:
        records leave the registry, and an old page would bring them back.
        Grouped totals come in one answer, however many groups there are.

        Args:
            resp: The answer.

        Returns:
            Whether the answer is data and no other page follows it.
        """
        try:
            data = json.loads(resp.content.decode("utf-8-sig"))
        except ValueError:
            return False
        if not isinstance(data, dict) or "error" in data:
            return False
        full = len(data.get("features") or []) >= PAGE_SIZE
        followed = full and "outStatistics=" not in resp.url
        return not (followed or data.get("exceededTransferLimit"))

    def _get(
        self, path: str, params: dict[str, str], label: str, *, cache: bool = True
    ) -> dict[str, Any]:
        """Send a GET through the throttle, the retries and the cache.

        Args:
            path: The path below :data:`ROOT`.
            params: The query parameters (``f=json`` is added).
            label: The request's name, for logs and messages.
            cache: Whether to use the disk cache, if the client has one.

        Returns:
            The decoded JSON object.

        Raises:
            QueryError: If the server refused the query.
            RnalError: If the answer is not a JSON object.
        """
        resp = self._send(
            "GET", path, params={**params, "f": "json"}, label=label, cache=cache
        )
        try:
            data = json.loads(resp.content.decode("utf-8-sig"))
        except ValueError:
            msg = f"{_SOURCE} answered {label} with something other than JSON."
            raise RnalError(msg) from None
        if not isinstance(data, dict):
            msg = f"{_SOURCE} answered {label} with JSON of an unexpected shape."
            raise RnalError(msg)
        error = data.get("error")
        if isinstance(error, dict):
            details = [str(d) for d in error.get("details") or []]
            code = error.get("code")
            raise QueryError(
                code if isinstance(code, int) else None,
                str(error.get("message", "")),
                details,
            )
        return data

    def _layer(self, registry: Registry) -> dict[str, Any]:
        """Read a registry's layer description once.

        Args:
            registry: The registry.

        Returns:
            The layer's JSON description (fields, domains, limits).
        """
        if registry.name not in self._layers:
            self._layers[registry.name] = self._get(
                registry.layer, {}, f"the {registry.name} layer"
            )
        return self._layers[registry.name]

    # ------------------------------------------------------------------ #
    # Fields
    # ------------------------------------------------------------------ #
    def fields(self, registry: RegistryName | str = "al") -> pd.DataFrame:
        """Describe a registry's fields.

        Args:
            registry: ``al`` (default), ``et``, ``projects`` or ``pip``.

        Returns:
            One row per field: ``field`` (the name to filter and group on),
            ``type`` (ArcGIS's, without the ``esriFieldType`` prefix),
            ``label`` (the Portuguese label) and ``codes`` (for coded fields,
            ``code=label`` pairs joined by semicolons, else empty).
        """
        layer = self._layer(registry_of(registry))
        rows = []
        for spec in layer.get("fields") or []:
            if spec.get("type") in _SKIPPED:
                continue
            domain = spec.get("domain") or {}
            coded = domain.get("codedValues") or []
            rows.append(
                {
                    "field": spec.get("name"),
                    "type": str(spec.get("type", "")).removeprefix("esriFieldType"),
                    "label": spec.get("alias"),
                    "codes": "; ".join(
                        f"{c.get('code')}={c.get('name')}" for c in coded
                    ),
                }
            )
        return pd.DataFrame(rows, columns=["field", "type", "label", "codes"])

    # ------------------------------------------------------------------ #
    # Queries
    # ------------------------------------------------------------------ #
    def count(
        self,
        filters: dict[str, object] | None = None,
        *,
        registry: RegistryName | str = "al",
        start: dt.date | str | None = None,
        end: dt.date | str | None = None,
        where: str | None = None,
    ) -> int:
        """Count the records a query selects (one request).

        Args:
            filters: See :meth:`records`.
            registry: ``al`` (default), ``et``, ``projects`` or ``pip``.
            start: See :meth:`records`.
            end: See :meth:`records`.
            where: See :meth:`records`.

        Returns:
            The number of records.

        Raises:
            RnalError: If the answer holds no count.
        """
        reg = registry_of(registry)
        clause = _query_where(reg, filters, start, end, where)
        data = self._get(
            f"{reg.layer}/query",
            {"where": clause, "returnCountOnly": "true"},
            f"count of {reg.name}",
        )
        count = data.get("count")
        if not isinstance(count, int):
            msg = f"{_SOURCE} sent no count: {str(data)[:200]}"
            raise RnalError(msg)
        return count

    @overload
    def records(
        self,
        filters: dict[str, object] | None = ...,
        *,
        registry: RegistryName | str = ...,
        start: dt.date | str | None = ...,
        end: dt.date | str | None = ...,
        where: str | None = ...,
        fields: str | Sequence[str] | None = ...,
        as_polars: Literal[False] = ...,
    ) -> pd.DataFrame: ...

    @overload
    def records(
        self,
        filters: dict[str, object] | None = ...,
        *,
        registry: RegistryName | str = ...,
        start: dt.date | str | None = ...,
        end: dt.date | str | None = ...,
        where: str | None = ...,
        fields: str | Sequence[str] | None = ...,
        as_polars: Literal[True],
    ) -> pl.DataFrame: ...

    def records(  # ruff: ignore[too-many-parameters] - keyword-only query options
        self,
        filters: dict[str, object] | None = None,
        *,
        registry: RegistryName | str = "al",
        start: dt.date | str | None = None,
        end: dt.date | str | None = None,
        where: str | None = None,
        fields: str | Sequence[str] | None = None,
        as_polars: bool = False,
    ) -> pd.DataFrame | pl.DataFrame:
        """Fetch a registry's records, as a typed frame.

        Records are asked for in pages of :data:`PAGE_SIZE`, in the order of
        ``OBJECTID``. Records of more than one page are never cached.

        Args:
            filters: Field to a value or a list of values, compared on the
                server without regard to case or accents: ``{"Concelho":
                "Lisboa"}``, ``{"Modalidade": ["Moradia", "Apartamento"]}``.
                The list may be a column of a frame or an array. Field names
                are those of :meth:`fields`; coded fields take the code. For
                a date field, a ``date`` (or ``"2024-06-15"``) means that
                whole day, and a ``datetime`` or ``Timestamp`` that moment,
                in Lisbon clock time and to the second.
            registry: ``al`` (default), ``et``, ``projects`` or ``pip``.
            start: The first day kept (``2024``, ``2024-Q2``, ``2024-06``,
                ``2024-06-15`` or a ``date``; ``01/11/2026``, which can be
                read in two ways, is refused), on the registration date
                (``DataRegisto``, AL), the opening date
                (``DataTituloValAbert``, ET) or the date of the decision
                (``DataDespachoSuperior``, projects and prior requests).
            end: The last day kept (``2024-06-15`` keeps 15 June, whatever
                its time); a period is kept whole.
            where: A further condition in ArcGIS SQL, added with ``AND``
                (``"NrUtentes >= 10"``).
            fields: The fields to return (all by default), as a list or a
                comma-separated text.
            as_polars: Return a polars frame (needs the ``polars`` extra).

        Returns:
            One row per record, the fields in the server's order: whole
            numbers as ``Int64``, dates as datetimes (Lisbon clock time, no
            time zone), text trimmed. With ``LatLong``, also ``latitude`` and
            ``longitude`` as floats.

        Raises:
            ValueError: For a bad argument (a bound that cannot be read or can
                be read in two ways, ``start`` after ``end``, a filter that is
                not a field name, an empty list of values or fields).
            RnalError: If a page brings no new record though it says that more
                follow, or the server sends more pages than any registry holds.
        """
        reg = registry_of(registry)
        clause = _query_where(reg, filters, start, end, where)
        names = ["*"] if fields is None else _names(fields)
        if not names:
            msg = "Give at least one field, or leave fields out for all of them."
            raise ValueError(msg)
        # Each page starts after the last OBJECTID of the one before. Counting the
        # records already read (resultOffset) would skip some when others have left
        # the registry in between.
        added = not {"*", _ID.lower()} & {n.lower() for n in names}
        out_fields = ",".join([*names, _ID] if added else names)
        rows: list[dict[str, Any]] = []
        definitions: list[dict[str, Any]] = []
        last: int | None = None
        for _page in range(_MAX_PAGES):
            data = self._get(
                f"{reg.layer}/query",
                {
                    "where": clause if last is None else f"{clause} AND {_ID} > {last}",
                    "outFields": out_fields,
                    "returnGeometry": "false",
                    "orderByFields": _ID,
                    "resultOffset": "0",
                    "resultRecordCount": str(PAGE_SIZE),
                },
                f"{reg.name} records from {len(rows)}",
                cache=last is None,
            )
            definitions = data.get("fields") or definitions
            batch = [f.get("attributes") or {} for f in data.get("features") or []]
            rows.extend(batch)
            if len(batch) < PAGE_SIZE and not data.get("exceededTransferLimit"):
                break
            newest = batch[-1].get(_ID) if batch else None
            if not isinstance(newest, int) or (last is not None and newest <= last):
                msg = (
                    f"{_SOURCE} kept sending pages without a new record; stopped after "
                    f"{len(rows)}, as others could be missing. Try again later."
                )
                raise RnalError(msg)
            last = newest
        else:
            msg = f"{_SOURCE} kept sending pages after {_MAX_PAGES}; stopped."
            raise RnalError(msg)
        if not definitions:
            definitions = [
                f for f in self._layer(reg).get("fields") or [] if out_fields == "*"
            ]
        if added:
            definitions = [d for d in definitions if d.get("name") != _ID]
        frame = _typed(rows, definitions)
        return to_polars(frame, self.distribution) if as_polars else frame

    def units(
        self, filters: dict[str, object] | None = None, **options: Any
    ) -> pd.DataFrame:
        """Fetch Alojamento Local units: :meth:`records` with ``registry="al"``.

        Args:
            filters: See :meth:`records`.
            **options: Any other keyword option of :meth:`records` but
                ``registry`` and ``as_polars``.

        Returns:
            One row per unit.
        """
        return self.records(filters, **options, registry="al", as_polars=False)

    def establishments(
        self, filters: dict[str, object] | None = None, **options: Any
    ) -> pd.DataFrame:
        """Fetch tourist establishments: :meth:`records` with ``registry="et"``.

        Args:
            filters: See :meth:`records`.
            **options: Any other keyword option of :meth:`records` but
                ``registry`` and ``as_polars``.

        Returns:
            One row per establishment.
        """
        return self.records(filters, **options, registry="et", as_polars=False)

    def projects(
        self, filters: dict[str, object] | None = None, **options: Any
    ) -> pd.DataFrame:
        """Fetch hotel projects: :meth:`records` with ``registry="projects"``.

        Projects of new tourist establishments, or of alterations to
        existing ones (``AlteracoesETClass``), that Turismo de Portugal gave
        a favourable opinion on, dated by the decision
        (``DataDespachoSuperior``).

        Args:
            filters: See :meth:`records`.
            **options: Any other keyword option of :meth:`records` but
                ``registry`` and ``as_polars``.

        Returns:
            One row per project.
        """
        return self.records(filters, **options, registry="projects", as_polars=False)

    def counts(
        self,
        by: str | Sequence[str],
        filters: dict[str, object] | None = None,
        *,
        registry: RegistryName | str = "al",
        start: dt.date | str | None = None,
        end: dt.date | str | None = None,
        where: str | None = None,
    ) -> pd.DataFrame:
        """Count records and add up their capacity by group, on the server.

        One request, whatever the number of records: use it for totals by
        municipality, parish, type... without fetching the records.

        Args:
            by: The field or fields to group by (``"Concelho"``,
                ``["NUTSII", "Modalidade"]``, ``"Concelho,Modalidade"``).
            filters: See :meth:`records`.
            registry: ``al`` (default), ``et``, ``projects`` or ``pip``.
            start: See :meth:`records`.
            end: See :meth:`records`.
            where: See :meth:`records`.

        Returns:
            One row per group, sorted by the group fields: the group fields,
            typed as in :meth:`records`, ``records`` (the count) and the
            summed capacity: ``NrUtentes`` (guests, AL), ``NrUnidAloj`` and
            ``NrCamasFixas`` (units and beds, ET), or ``NovasUnidAloj`` and
            ``NovasCamas`` (new units and beds, projects and prior requests),
            all ``Int64``. A capacity field that is also a group field is not
            summed. Groups that differ only in outer spaces are one group.

        Raises:
            ValueError: If no field is given to group by.
        """
        groups = _names(by)
        if not groups:
            msg = "Give at least one field to group by."
            raise ValueError(msg)
        reg = registry_of(registry)
        clause = _query_where(reg, filters, start, end, where)
        # The server refuses a sum named as a group field; such a sum is only the
        # group's value times its records.
        grouped = {name.lower() for name in groups}
        capacity = [f for f in reg.capacity_fields if f.lower() not in grouped]
        statistics = [
            {
                "statisticType": "count",
                "onStatisticField": "OBJECTID",
                "outStatisticFieldName": "records",
            }
        ] + [
            {"statisticType": "sum", "onStatisticField": f, "outStatisticFieldName": f}
            for f in capacity
        ]
        data = self._get(
            f"{reg.layer}/query",
            {
                "where": clause,
                "groupByFieldsForStatistics": ",".join(groups),
                "outStatistics": json.dumps(statistics),
                "orderByFields": ",".join(groups),
                "returnGeometry": "false",
            },
            f"{reg.name} counts by {','.join(groups)}",
        )
        rows = [f.get("attributes") or {} for f in data.get("features") or []]
        kinds = {f.get("name"): f.get("type") for f in data.get("fields") or []}
        kinds |= dict.fromkeys(["records", *capacity], "esriFieldTypeInteger")
        frame = pd.DataFrame.from_records(rows, columns=[*groups, "records", *capacity])
        for name in frame.columns:
            frame[name] = _typed_column(frame[name], kinds.get(name))
        if frame.duplicated(groups).any():
            # Groups that differed only in outer spaces. Adding up is right for the
            # count and the sums, the only statistics asked for. groupby has its own
            # type for text.
            types = frame.dtypes.to_dict()
            frame = frame.groupby(groups, dropna=False, as_index=False).sum(min_count=1)
            frame = frame.astype(types)
        return frame.sort_values(groups, kind="stable", ignore_index=True)

    # ------------------------------------------------------------------ #
    # Files
    # ------------------------------------------------------------------ #
    def to_file(
        self,
        output: str | Path,
        filters: dict[str, object] | None = None,
        **options: Any,
    ) -> int:
        """Write records to a CSV, Excel, Parquet or JSON file.

        The format follows the extension (``.csv``, ``.xlsx``, ``.parquet``,
        ``.json``).

        Args:
            output: The file to write; its folder must exist.
            filters: See :meth:`records`.
            **options: Any other keyword option of :meth:`records` (not
                ``as_polars``).

        Returns:
            The number of records written.
        """
        frame = self.records(filters, **options, as_polars=False)
        write_frame(frame, output)
        return len(frame)
