"""Shared pytest fixtures for the rnal test-suite.

The map server is never called. Its answers are built here, in the shape
ArcGIS sends them, from made-up data: layer descriptions with a few of the
registries' fields, and records with invented names, places and numbers
that follow simple formulas.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlsplit

import pytest
import responses
from wrapkit.testing import cli_logger_fixture

from rnal import RnalClient
from rnal.cli import _CLI_HANDLER_FLAG

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

# wrapkit's fixtures: fake sleeps, fresh throttles, an isolated home folder.
pytest_plugins = ["wrapkit.testing"]

# The services root every mocked route is registered under.
BASE = "https://geo.turismodeportugal.pt/server/rest/services/TDP"
AL = f"{BASE}/OpenData_AL/MapServer/6"
ET = f"{BASE}/OpenData_ETExistentes/MapServer/0"
PROJECTS = f"{BASE}/OpenData_ET_PF/MapServer/1"
PIP = f"{BASE}/OpenData_ET_PIP_PF/MapServer/2"

# 2024-01-01T00:00:00Z in milliseconds since 1970.
JAN_2024 = 1_704_067_200_000
DAY = 86_400_000


def al_fields() -> list[dict[str, Any]]:
    """Return the made-up AL field definitions (a subset of the real names)."""
    return [
        {"name": "OBJECTID", "type": "esriFieldTypeOID", "alias": "OBJECTID"},
        {"name": "NrRNAL", "type": "esriFieldTypeInteger", "alias": "N.º do RNAL"},
        {"name": "Denominacao", "type": "esriFieldTypeString", "alias": "Denominação"},
        {
            "name": "DataRegisto",
            "type": "esriFieldTypeDate",
            "alias": "Data do registo",
        },
        {
            "name": "Modalidade",
            "type": "esriFieldTypeString",
            "alias": "Modalidade",
            "domain": {
                "type": "codedValue",
                "name": "dModalidade",
                "codedValues": [
                    {"code": "Moradia", "name": "Moradia"},
                    {"code": "Apartamento", "name": "Apartamento"},
                ],
            },
        },
        {
            "name": "NrUtentes",
            "type": "esriFieldTypeInteger",
            "alias": "N.º de utentes",
        },
        {"name": "Area", "type": "esriFieldTypeDouble", "alias": "Área inventada"},
        {
            "name": "LatLong",
            "type": "esriFieldTypeString",
            "alias": "Latitude, Longitude",
        },
        {"name": "Concelho", "type": "esriFieldTypeString", "alias": "Concelho"},
        {"name": "Shape", "type": "esriFieldTypeGeometry", "alias": "SHAPE"},
    ]


def al_record(n: int) -> dict[str, Any]:
    """Return made-up AL record number ``n`` (1, 2, 3...)."""
    return {
        "OBJECTID": n,
        "NrRNAL": 1000 + n,
        "Denominacao": f" Casa Inventada {n} ",
        "DataRegisto": JAN_2024 + n * DAY,
        "Modalidade": "Moradia" if n % 2 else "Apartamento",
        "NrUtentes": 2 * n,
        "Area": n + 0.5,
        "LatLong": f"40,{n} ; -8,{n}" if n % 3 else f"40.{n} ; -8.{n}",
        "Concelho": "Vila Inventada" if n % 2 else "Outra Vila",
    }


def query_answer(
    records: list[dict[str, Any]],
    fields: list[dict[str, Any]] | None = None,
    *,
    exceeded: bool = False,
) -> dict[str, Any]:
    """Wrap records as ArcGIS's query answer (geometry not asked for)."""
    answer: dict[str, Any] = {
        "displayFieldName": "Denominacao",
        "fields": [
            f for f in fields or al_fields() if f["type"] != "esriFieldTypeGeometry"
        ],
        "features": [{"attributes": r} for r in records],
    }
    if exceeded:
        answer["exceededTransferLimit"] = True
    return answer


def add(
    url: str, body: Any, *, status: int = 200, content_type: str = "application/json"
) -> None:
    """Register an answer for a URL (any query)."""
    text = body if isinstance(body, str) else json.dumps(body)
    responses.add(
        responses.GET,
        url,
        body=text.encode("utf-8"),
        status=status,
        content_type=content_type,
    )


def add_layer(url: str = AL, fields: list[dict[str, Any]] | None = None) -> None:
    """Register a layer description."""
    add(
        url,
        {
            "name": "Made-up layer",
            "maxRecordCount": 200000,
            "fields": fields or al_fields(),
        },
    )


def add_query(body: Any, url: str = AL, **options: Any) -> None:
    """Register one answer of a layer's ``query`` endpoint."""
    add(f"{url}/query", body, **options)


def sent(path: str = "query") -> list[dict[str, str]]:
    """Return the query parameters of each request whose path ends with ``path``."""
    found = []
    for call in responses.calls:
        parts = urlsplit(str(call.request.url))
        if parts.path.endswith(f"/{path}"):
            found.append(dict(parse_qsl(parts.query, keep_blank_values=True)))
    return found


@pytest.fixture
def client() -> Iterator[RnalClient]:
    """Return a client without an on-disk cache."""
    with RnalClient(cache_dir=None) as instance:
        yield instance


@pytest.fixture(autouse=True)
def _home(isolated_home: Path) -> None:
    """Point the home directory at a temporary folder.

    ``DEFAULT_CACHE_DIR`` means ``~/.cache/rnal``; a test that opts in to it
    must not touch the real home directory.
    """


# Undo any CLI logging setup a test made, so tests stay independent.
_reset_package_logger = cli_logger_fixture("rnal", _CLI_HANDLER_FLAG)


@pytest.fixture(autouse=True)
def sleeps(wrapkit_fresh_throttles: None, wrapkit_sleeps: list[float]) -> list[float]:
    """Record wrapkit's throttle and retry sleeps instead of sleeping.

    Returns:
        The seconds each sleep asked for, in order.
    """
    return wrapkit_sleeps
