"""The registries served, and the building of ArcGIS ``where`` clauses.

Turismo de Portugal publishes its registries as layers of an ArcGIS map
server (``https://geo.turismodeportugal.pt/server/rest/services/TDP``):

- ``al``: the Registo Nacional de Alojamento Local (RNAL), short-term
  rental units registered today (apartments, houses, rooms, guest houses,
  hostels), layer ``OpenData_AL/MapServer/6``;
- ``et``: the Registo Nacional dos Empreendimentos Turísticos (RNET),
  tourist establishments open today (hotels, apartment hotels, rural and
  country houses, campsites...), layer ``OpenData_ETExistentes/MapServer/0``;
- ``projects``: projects of tourist establishments with a favourable
  opinion from Turismo de Portugal (the pipeline of new and altered
  hotels), layer ``OpenData_ET_PF/MapServer/1``;
- ``pip``: prior information requests (pedidos de informação prévia) for
  tourist establishments with a favourable opinion, an earlier stage,
  layer ``OpenData_ET_PIP_PF/MapServer/2``.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import starmap
from typing import Any, Literal, cast

import pandas as pd
from wrapkit.frames import period_end, period_start

__all__ = [
    "REGISTRIES",
    "Registry",
    "RegistryName",
    "days_of",
    "registry_of",
    "sql_text",
    "where_clause",
]

#: The registries' short names.
type RegistryName = Literal["al", "et", "projects", "pip"]


@dataclass(frozen=True)
class Registry:
    """One registry: where its layer is and which fields matter.

    Attributes:
        name: The short name (``al``, ``et``, ``projects`` or ``pip``).
        title: The registry's name, in Portuguese.
        layer: The layer's path below the services root.
        number_field: The field holding the registration number.
        date_field: The date ``start`` and ``end`` select on.
        capacity_fields: Fields that :meth:`rnal.RnalClient.counts` adds up.
    """

    name: RegistryName
    title: str
    layer: str
    number_field: str
    date_field: str
    capacity_fields: tuple[str, ...]


#: The registries, by short name.
REGISTRIES: dict[RegistryName, Registry] = {
    "al": Registry(
        name="al",
        title="Registo Nacional de Alojamento Local (RNAL)",
        layer="OpenData_AL/MapServer/6",
        number_field="NrRNAL",
        date_field="DataRegisto",
        capacity_fields=("NrUtentes",),
    ),
    "et": Registry(
        name="et",
        title="Registo Nacional dos Empreendimentos Turísticos (RNET), existentes",
        layer="OpenData_ETExistentes/MapServer/0",
        number_field="NrRNET",
        date_field="DataTituloValAbert",
        capacity_fields=("NrUnidAloj", "NrCamasFixas"),
    ),
    "projects": Registry(
        name="projects",
        title="Projetos de Empreendimentos Turísticos com Parecer Favorável do TdP",
        layer="OpenData_ET_PF/MapServer/1",
        number_field="NrRNET",
        date_field="DataDespachoSuperior",
        capacity_fields=("NovasUnidAloj", "NovasCamas"),
    ),
    "pip": Registry(
        name="pip",
        title=(
            "Pedidos de Informação Prévia de Empreendimentos Turísticos com "
            "Parecer Favorável do TdP"
        ),
        layer="OpenData_ET_PIP_PF/MapServer/2",
        number_field="NrRNET",
        date_field="DataDespachoSuperior",
        capacity_fields=("NovasUnidAloj", "NovasCamas"),
    ),
}


# The date fields of the four registries, in lower case. Text given for them in a
# filter is read as a day, a period or a time.
_DATE_FIELDS = frozenset(
    {
        "dataregisto",
        "dataaberturapublico",
        "datatitulovalabert",
        "datadespachosuperior",
    }
)

# A day in numbers with its year last. pandas takes the month first where it can:
# 05/06/2024, 5 June as days are written in Portugal, would be 6 May. A time or a
# weekday may come before it; the seconds of a time are none of its figures.
_YEAR_LAST = re.compile(r"(?<![\d:])(\d{1,2})[-/., ]+(\d{1,2})[-/., ]+(\d{4})(?!\d)")

# Text that pandas takes for one day though it is none: a quarter written first
# (3Q2024) or with a T for "trimestre" (2024-T2, read as February), any other
# number with a letter (M6 2024, 02-M-2024, 2024-S1, 2024-6M; 2024-Q2 and 2024-M06 are
# read), a month and year in five or six figures (112026), an unfinished date (2024-)
# and two days (2024-06-15/2024-06-20). A weekday may come before each.
_NOT_A_DAY = re.compile(
    r"(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\W+)?(?:"
    r"\d{0,2}\W?[A-Z]\d{0,2}\W?\d{4}|\d{4}\W?\d{0,2}[A-LN-PR-Z]\d{0,2}$|"
    r"\d{4}T?\W*\d{1,2}\s?[AP]?M$|(?!19|20)\d{6}(?!\d)|\d{5}(?!\d)|\d{4}[^\w-]M\d+$|\d{4}\W+$|"
    r"\d{4}\D\d{1,2}\D\d{1,2}(?![\dTZ]|$|\s+\d{1,2}:))",
    re.IGNORECASE,
)

# A day in eight figures. After a weekday (Monday 20240615) wrapkit reads it before
# 0.11.10 only.
_EIGHT_FIGURES = re.compile(
    r"(?<![\d:.])((?:19|20)\d\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?=\s|$)"
)

# The comma in 10:00:05,5.
_COMMA = re.compile(r"(?<=:\d\d),(?=\d)")

# A time of day in the text of a date: 2024-06-15 18:30, 20240615T1830.
_CLOCK = re.compile(r":|\dT\d", re.IGNORECASE)

# A full day: year, month and day in figures (2024-06-15, or 20240615 and perhaps the
# time without a break) or with the month as a word. To a month or a year with a time,
# such as 10:00 01-2021, pandas adds a day of its own; so the day of the month may be
# no part of a time (10:00, 10h, 10 am, 10.30 pm, 30 min).
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
_DAY = (
    r"\d{1,2}(?:st|[nr]d|th)?"
    r"(?![\d:]|(?:\.\d+)?\s*(?:h|[ap]\.?m|m(?!ar|ay|on)|s(?!at|un|ep)))"
)
_FULL_DAY = re.compile(
    r"(?<![\d:.])\d{8}(?:\d{4}|\d{6})?(?!\d)|"
    rf"(?<![\d:])\d{{4}}[-/., ]+\d{{1,2}}[-/., ]+{_DAY}|"
    rf"(?<![\w:.,+]){_DAY}[-/., ]*{_MONTH}[-/., ]*\d{{4}}|"
    rf"{_MONTH}[-/., ]*{_DAY}[-/., ]+\d{{4}}|"
    rf"(?<![\d:])\d{{4}}[-/., ]*{_MONTH}[-/., ]*{_DAY}",
    re.IGNORECASE,
)

# A time after a T, which wrapkit can take for a month or a year (2021 T10).
_T_TIME = re.compile(r"(?<![A-Z])T\d", re.IGNORECASE)


def registry_of(value: str) -> Registry:
    """Check a ``registry`` argument.

    Args:
        value: ``al``, ``et``, ``projects`` or ``pip`` (case ignored).

    Returns:
        The registry.

    Raises:
        ValueError: For any other value.
    """
    key = str(value).strip().lower()
    for name, registry in REGISTRIES.items():
        if key == name:
            return registry
    names = ", ".join(f"'{name}'" for name in REGISTRIES)
    msg = f"registry must be one of {names}; got {value!r}."
    raise ValueError(msg)


def days_of(value: object) -> tuple[dt.date, dt.date]:
    """Read the first and the last day of a day or a period.

    Args:
        value: The text (``2024``, ``2024-Q2``, ``2024-06``, ``2024-06-15``); a
            time of day is dropped.

    Returns:
        The two days, the same for a day.

    Raises:
        ValueError: If the text is not one day or period, or is a day that can
            be read in two ways (``05/06/2024``; ``30/06/2024`` cannot).
    """
    text = str(value).strip()
    label = _EIGHT_FIGURES.sub(r"\1-\2-\3", text)
    clear = not _NOT_A_DAY.match(text)
    if found := _YEAR_LAST.search(text):
        month, day = sorted((int(found[1]), int(found[2])))
        # Two different numbers up to 12 can each be the month.
        clear = clear and (month == day or day > 12)  # ruff: ignore[magic-value-comparison] - months
        # The year first: wrapkit from 0.11.10 on refuses 10:00 30/11/2026, but
        # not 10:00 2026-11-30.
        iso = f"{found[3]}-{month:02}-{day:02}"
        label = f"{text[: found.start()]}{iso}{text[found.end() :]}"
    # wrapkit from 0.11.10 on refuses a comma before the fraction of a second.
    label = _COMMA.sub(".", label)
    # Versions of wrapkit differ in what they refuse and in what they say.
    with contextlib.suppress(ValueError):
        # period_end gives the day after a year, quarter or month, but a day as it
        # is. Only the days are compared: "today" gives two instants.
        first, after = period_start(label).date(), period_end(label).date()
        # Neither a time nor its figures may stand for a part of the day.
        whole = _FULL_DAY.search(label) if after == first else not _T_TIME.search(label)
        # A year that is not in the text is a guess (24-06-15, 12:30).
        written = whole and f"{first.year:04d}" in text
        if clear and (written or text.lower() in {"now", "today"}):
            return first, first if after == first else after - dt.timedelta(days=1)
    msg = (
        f"Cannot parse {text!r} as one day or period in one way only: write a day "
        "year first, as 2024-06-15, and a quarter as 2024-Q2."
    )
    raise ValueError(msg)


def _plain(value: object) -> object:
    """Turn a NumPy number, truth value or date into Python's own.

    Args:
        value: Any value.

    Returns:
        ``4`` for ``np.int64(4)``, a ``date`` or ``datetime`` for a
        ``np.datetime64``; any other value unchanged.
    """
    kind = getattr(getattr(value, "dtype", None), "kind", None)
    scalar = cast("Any", value)
    if kind == "M":
        # By its unit, item() is a date, a time or a bare number of nanoseconds.
        item = scalar.item()
        return item if isinstance(item, dt.date) else pd.Timestamp(scalar)
    return scalar.item() if kind in {"b", "i", "u", "f"} else value


def sql_text(value: object) -> str:
    """Write a value as an SQL literal for a ``where`` clause.

    Args:
        value: Text (quoted, inner quotes doubled), a number (``4.0`` is written
            ``4``), a ``bool`` (as 1 or 0) or a ``date`` (as ``DATE
            'YYYY-MM-DD'``), of Python, NumPy or pandas.

    Returns:
        The literal.

    Raises:
        ValueError: For a missing or infinite value, or another type.
    """
    plain = _plain(value)
    if isinstance(plain, bool):
        return "1" if plain else "0"
    if isinstance(plain, int):
        return repr(plain)
    if isinstance(plain, float) and math.isfinite(plain):
        # A column of whole numbers with a missing one among them holds decimals.
        return repr(int(plain) if plain.is_integer() else plain)
    if plain is not pd.NaT and isinstance(plain, dt.date):
        day = plain.date() if isinstance(plain, dt.datetime) else plain
        return f"DATE '{day.isoformat()}'"
    if isinstance(plain, str):
        return "'" + plain.replace("'", "''") + "'"
    msg = f"Cannot use {value!r} in a filter: give text, a number or a date."
    raise ValueError(msg)


def _listed(value: object) -> list[object] | None:
    """Read a filter's value as a list, if it is one.

    Args:
        value: One value or several.

    Returns:
        The values; ``None`` for a single value, and for a dict or a table,
        whose keys or column names would be taken for values.
    """
    if isinstance(value, Mapping) or getattr(value, "ndim", 1) != 1:
        return None
    if not pd.api.types.is_list_like(value):
        return None
    return list(cast("Any", value))


def _whole_days(value: object, *, dated: bool) -> tuple[dt.date, dt.date] | None:
    """Return the first and last day of a filter's value that means whole days.

    Args:
        value: One value.
        dated: Whether the field holds dates.

    Returns:
        The two days of a ``date``, or of the text of a day or period (or a year
        as a number) given for a date field; ``None`` for anything else, such as
        a time.
    """
    if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
        return value, value
    # A bare number is no date: a year or a day in digits is read, others refused.
    if dated and isinstance(value, str | int | float) and not _CLOCK.search(str(value)):
        return days_of(value)
    return None


def _literal(value: object, *, dated: bool) -> str:
    """Write a filter's value as an SQL literal, a time to the second.

    Args:
        value: One value.
        dated: Whether the field holds dates.

    Returns:
        ``TIMESTAMP 'YYYY-MM-DD hh:mm:ss'`` for a ``datetime``, or for the text
        of one given for a date field; else see :func:`sql_text`.

    Raises:
        ValueError: For a time with a time zone or a fraction of a second,
            which no record has.
    """
    if dated and isinstance(value, str):
        days_of(value)  # refuses a day that can be read in two ways
        value = pd.Timestamp(value.strip())
    if value is pd.NaT or not isinstance(value, dt.datetime):
        return sql_text(value)
    moment = pd.Timestamp(value)
    if moment.tz is not None or moment != moment.floor("s"):
        msg = (
            f"Cannot use {value!r} in a filter: the registries give Lisbon clock "
            "time, to the second and without a time zone."
        )
        raise ValueError(msg)
    if moment == moment.normalize():
        return sql_text(moment)  # DATE 'YYYY-MM-DD' is midnight
    return f"TIMESTAMP '{moment:%Y-%m-%d %H:%M:%S}'"


def _condition(field: str, value: object) -> str:
    """Write one filter as a condition.

    A day is written as a range, since registrations have a time of day: ``field
    = DATE '2024-06-15'`` would find those of midnight only.

    Args:
        field: The field name.
        value: One value, or a list, tuple, set, column (``Series``), array or
            other iterable of values.

    Returns:
        ``field = v``, ``field IN (v1, v2)`` or, for a day, ``(field >= d AND
        field < d2)``; several of these are joined with ``OR``.

    Raises:
        ValueError: For a field name that is not a plain name, or an empty
            list of values.
    """
    if not field.isidentifier():
        msg = f"Filter keys must be field names, got {field!r}."
        raise ValueError(msg)
    given = _listed(value)
    if given is not None and not given:
        msg = f"Give at least one value for {field}."
        raise ValueError(msg)
    dated = field.lower() in _DATE_FIELDS
    literals: list[str] = []
    ranges: list[str] = []
    for item in map(_plain, [value] if given is None else given):
        days = _whole_days(item, dated=dated)
        if days is None:
            literals.append(_literal(item, dated=dated))
            continue
        first, after = sql_text(days[0]), sql_text(days[1] + dt.timedelta(days=1))
        ranges.append(f"({field} >= {first} AND {field} < {after})")
    # A column can hold the same value many times.
    conditions = list(dict.fromkeys(ranges))
    if literals := list(dict.fromkeys(literals)):
        equal = (
            f"= {literals[0]}" if len(literals) == 1 else f"IN ({', '.join(literals)})"
        )
        conditions.insert(0, f"{field} {equal}")
    return conditions[0] if len(conditions) == 1 else f"({' OR '.join(conditions)})"


def where_clause(
    filters: dict[str, object] | None = None,
    *,
    date_field: str,
    start: dt.date | None = None,
    end: dt.date | None = None,
    where: str | None = None,
) -> str:
    """Build the ``where`` clause of a query.

    Args:
        filters: Field to a value or a list of values (``{"Concelho":
            ["Lisboa", "Porto"]}``), which may be a column or an array; text
            is compared without regard to case or accents. A ``date`` means
            that whole day, a ``datetime`` that moment.
        date_field: The field ``start`` and ``end`` apply to.
        start: The first day kept.
        end: The last day kept.
        where: Any further condition, in ArcGIS SQL, added with ``AND``.

    Returns:
        The clause, ``1=1`` when nothing is selected.
    """
    parts = list(starmap(_condition, (filters or {}).items()))
    if start is not None:
        parts.append(f"{date_field} >= {sql_text(start)}")
    if end is not None:
        parts.append(f"{date_field} < {sql_text(end + dt.timedelta(days=1))}")
    if where and where.strip():
        parts.append(f"({where.strip()})")
    return " AND ".join(parts) if parts else "1=1"
