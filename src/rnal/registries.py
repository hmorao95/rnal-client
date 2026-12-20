"""The registries served, and the building of ArcGIS ``where`` clauses.

Turismo de Portugal publishes its registries as layers of an ArcGIS map
server (``https://geo.turismodeportugal.pt/server/rest/services/TDP``):

- ``al``: the Registo Nacional de Alojamento Local (RNAL), short-term
  rental units (apartments, houses, rooms, guest houses, hostels), layer
  ``OpenData_AL/MapServer/6``;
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

import datetime as dt
from dataclasses import dataclass
from itertools import starmap
from typing import Literal

__all__ = [
    "REGISTRIES",
    "Registry",
    "RegistryName",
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


def sql_text(value: object) -> str:
    """Write a value as an SQL literal for a ``where`` clause.

    Args:
        value: Text (quoted, inner quotes doubled), a number, a ``bool``
            (as 1 or 0) or a ``date`` (as ``DATE 'YYYY-MM-DD'``).

    Returns:
        The literal.

    Raises:
        ValueError: For ``None`` or another type.
    """
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, dt.date):
        day = value.date() if isinstance(value, dt.datetime) else value
        return f"DATE '{day.isoformat()}'"
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    msg = f"Cannot use {value!r} in a filter: give text, a number or a date."
    raise ValueError(msg)


def _condition(field: str, value: object) -> str:
    """Write one filter as a condition.

    Args:
        field: The field name.
        value: One value, or a list, tuple or set of values.

    Returns:
        ``field = v`` or ``field IN (v1, v2)``.

    Raises:
        ValueError: For a field name that is not a plain name, or an empty
            list of values.
    """
    if not field.isidentifier():
        msg = f"Filter keys must be field names, got {field!r}."
        raise ValueError(msg)
    if isinstance(value, (list, tuple, set, frozenset)):
        values = list(value)
        if not values:
            msg = f"Give at least one value for {field}."
            raise ValueError(msg)
        if len(values) > 1:
            listed = ", ".join(sql_text(v) for v in values)
            return f"{field} IN ({listed})"
        value = values[0]
    return f"{field} = {sql_text(value)}"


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
            ["Lisboa", "Porto"]}``); text is compared without regard to case.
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
