"""Command-line interface for the :mod:`rnal` package, powered by python-fire.

`Fire <https://github.com/google/python-fire>`_ turns the :class:`RnalCLI`
class into a CLI: each public method becomes a subcommand and its parameters
become flags. ``--registry``, ``--log-level``, ``--log-file``,
``--requests-per-second``, ``--cache-dir`` and ``--no-cache`` are
constructor flags shared by every subcommand.

Filters are written ``field=a|b;other=c``: values of one field joined by
``|``, fields joined by ``;``.

Examples:
    What the registries hold::

        rnal fields
        rnal --registry et fields
        rnal count --filters "Concelho=Lisboa" --start 2024

    Totals by group, computed on the server::

        rnal counts Concelho --filters "Distrito=Faro"
        rnal --registry et counts "NUTSII,TipologiaET"
        rnal --registry projects counts NUTSII --start 2024

    Records to stdout, or to a CSV / Excel / Parquet / JSON file::

        rnal records --filters "Concelho=Porto;Modalidade=Apartamento" --start 2025
        rnal to-file al.parquet
        rnal --registry et to-file hotels.csv --filters "TipologiaET=Hotel"
"""

from __future__ import annotations

import io
import re
import sys
from typing import TYPE_CHECKING, Any

import requests
from wrapkit.cli import as_text, run, set_parse_fns
from wrapkit.http import QuotaExhausted
from wrapkit.log import configure_logging, package_logger

from rnal.client import RnalClient
from rnal.exceptions import RnalError
from rnal.registries import registry_of

if TYPE_CHECKING:
    import pandas as pd
    from wrapkit.cache import CacheDir

# The package logger (the client logs to it); the CLI attaches its handlers here.
_log = package_logger("rnal")

# Marks the handlers the CLI installs, so reconfiguring replaces them instead of
# stacking duplicates.
_CLI_HANDLER_FLAG = "_rnal_cli_handler"

# Boolean flags, pinned to ``True`` so a bare flag works in any position
# (``rnal --no-cache fields``).
_BOOL_FLAGS = ("no_cache",)

# The types (as ``fields`` names them) of the fields that hold numbers.
_NUMERIC = ("OID", "Integer", "SmallInteger", "Double", "Single")

# A number as typed in ``--filters``: ``4``, ``-4``, ``2.5``.
_NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")


def _filters(value: Any) -> dict[str, object] | None:
    """Read the ``--filters`` flag.

    Args:
        value: ``field=a|b;other=c`` text, a dict (Fire reads ``{...}`` as
            one), or ``None``.

    Returns:
        Field to a value or a list of values, or ``None``.

    Raises:
        ValueError: For a part without ``=``, or a field given twice.
    """
    if value is None:
        return None
    if isinstance(value, dict):
        return {str(k): v for k, v in value.items()}
    found: dict[str, object] = {}
    for part in str(value).split(";"):
        if not part.strip():
            continue
        field, sep, values = part.partition("=")
        if not sep or not field.strip():
            msg = f"--filters must look like field=a|b;other=c, got {part!r}."
            raise ValueError(msg)
        name = field.strip()
        # A field name in any case is the same field in SQL.
        if name.lower() in {k.lower() for k in found}:
            msg = (
                f"--filters gives {name} twice: write all its values together, as "
                f"{name}=a|b."
            )
            raise ValueError(msg)
        items = [v.strip() for v in values.split("|")]
        found[name] = items if len(items) > 1 else items[0]
    return found or None


def _csv(frame: pd.DataFrame) -> str:
    """Write a frame as CSV text for stdout.

    Args:
        frame: The frame.

    Returns:
        The text without its last line break, since Fire prints one.
    """
    return frame.to_csv(index=False, lineterminator="\n").removesuffix("\n")


def _numbers(value: object) -> object:
    """Read a filter's text as a number, where it is written as one.

    Args:
        value: A filter value, or a list of them.

    Returns:
        ``4`` for ``"4"`` and ``2.5`` for ``"2.5"``; any other value
        unchanged. A list is read item by item.
    """
    if isinstance(value, list):
        return [_numbers(v) for v in value]
    if isinstance(value, str) and _NUMBER.fullmatch(value):
        return float(value) if "." in value else int(value)
    return value


def _typed_filters(
    client: RnalClient, registry: str, value: Any
) -> dict[str, object] | None:
    """Read the ``--filters`` flag, with numbers for the registry's number fields.

    The server refuses a number field compared with quoted text
    (``NrUtentes = '4'``). The field's type decides, not the look of the value,
    so a code made of digits in a text field stays text. The registry's
    fields are only read (one request) when a value is written as a number.

    Args:
        client: The client that sends the query.
        registry: The registry queried.
        value: See :func:`_filters`.

    Returns:
        Field to a value or a list of values, or ``None``.
    """
    filters = _filters(value)
    if filters is None or all(_numbers(v) == v for v in filters.values()):
        return filters
    fields = client.fields(registry)
    # A field name in any case is the same field in SQL.
    numeric = {str(f).lower() for f in fields["field"][fields["type"].isin(_NUMERIC)]}
    return {k: _numbers(v) if k.lower() in numeric else v for k, v in filters.items()}


class RnalCLI:
    """Query Turismo de Portugal's registries of tourist accommodation."""

    def __init__(
        self,
        registry: str = "al",
        log_level: str = "WARNING",
        log_file: str | None = None,
        requests_per_second: float | None = None,
        cache_dir: str | None = None,
        no_cache: bool = False,
    ) -> None:
        """Capture options shared by every subcommand and set up logging.

        Args:
            registry: ``al`` (default): Alojamento Local units; ``et``:
                tourist establishments; ``projects``: projects of tourist
                establishments with a favourable opinion; ``pip``: prior
                information requests with a favourable opinion.
            log_level: Console log threshold: ``DEBUG``, ``INFO``, ``WARNING``
                (default, quiet) or ``ERROR``. Log lines go to stderr, so
                command output on stdout stays clean.
            log_file: Append a full DEBUG log with timestamps to this file.
            requests_per_second: Request rate; by default the most allowed
                (one a second). A slower rate is fine; a faster one is an
                error.
            cache_dir: Cache answers in this directory (off by default).
            no_cache: Do not use a cache, even with ``--cache-dir``.
        """
        configure_logging(
            _log, log_level, str(log_file) if log_file else None, flag=_CLI_HANDLER_FLAG
        )
        # Stored privately so Fire does not expose them as their own subcommands.
        self._registry = registry_of(str(registry)).name
        self._requests_per_second = requests_per_second
        self._cache_dir = cache_dir
        self._no_cache = no_cache

    def _client(self) -> RnalClient:
        """Build a client configured with the shared options.

        Returns:
            A new :class:`RnalClient`.
        """
        cache_dir: CacheDir = None
        if self._cache_dir and not self._no_cache:
            cache_dir = str(self._cache_dir)
        return RnalClient(
            requests_per_second=self._requests_per_second, cache_dir=cache_dir
        )

    def fields(self) -> str:
        """Describe the registry's fields, as CSV.

        Returns:
            One CSV row per field: name, type, label, codes.
        """
        with self._client() as client:
            frame = client.fields(self._registry)
        return _csv(frame)

    def count(
        self,
        filters: Any = None,
        start: str | None = None,
        end: str | None = None,
        where: str | None = None,
    ) -> int:
        """Count the records a query selects.

        Args:
            filters: ``field=a|b;other=c``.
            start: The first day or period kept.
            end: The last day or period kept.
            where: A further condition in ArcGIS SQL.

        Returns:
            The number of records.
        """
        with self._client() as client:
            return client.count(
                _typed_filters(client, self._registry, filters),
                registry=self._registry,
                start=as_text(start),
                end=as_text(end),
                where=as_text(where),
            )

    def counts(
        self,
        by: str,
        filters: Any = None,
        start: str | None = None,
        end: str | None = None,
        where: str | None = None,
    ) -> str:
        """Count records and add up capacity by group, as CSV.

        Args:
            by: Fields to group by, joined by commas (``Concelho,Modalidade``).
            filters: ``field=a|b;other=c``.
            start: The first day or period kept.
            end: The last day or period kept.
            where: A further condition in ArcGIS SQL.

        Returns:
            One CSV row per group.
        """
        with self._client() as client:
            frame = client.counts(
                str(by),
                _typed_filters(client, self._registry, filters),
                registry=self._registry,
                start=as_text(start),
                end=as_text(end),
                where=as_text(where),
            )
        return _csv(frame)

    def records(
        self,
        filters: Any = None,
        start: str | None = None,
        end: str | None = None,
        where: str | None = None,
        fields: str | None = None,
    ) -> str:
        """Fetch records and return them as CSV text (stdout).

        Args:
            filters: ``field=a|b;other=c``.
            start: The first day or period kept.
            end: The last day or period kept.
            where: A further condition in ArcGIS SQL.
            fields: The fields to return, joined by commas (all by default).

        Returns:
            The records as CSV text.
        """
        with self._client() as client:
            frame = client.records(
                _typed_filters(client, self._registry, filters),
                registry=self._registry,
                start=as_text(start),
                end=as_text(end),
                where=as_text(where),
                fields=as_text(fields),
            )
        return _csv(frame)

    def to_file(
        self,
        output: str,
        filters: Any = None,
        start: str | None = None,
        end: str | None = None,
        where: str | None = None,
        fields: str | None = None,
    ) -> str:
        """Write records to a file (``rnal to-file PATH``).

        The format follows the extension: ``.csv``, ``.xlsx``, ``.parquet`` or
        ``.json``.

        Args:
            output: The file to write.
            filters: See ``records``.
            start: See ``records``.
            end: See ``records``.
            where: See ``records``.
            fields: See ``records``.

        Returns:
            A status line with the number of records written.
        """
        with self._client() as client:
            rows = client.to_file(
                output,
                _typed_filters(client, self._registry, filters),
                registry=self._registry,
                start=as_text(start),
                end=as_text(end),
                where=as_text(where),
                fields=as_text(fields),
            )
        return f"Wrote {rows} records to {output}"


def _text_arg(text: str) -> str:
    """Keep an argument's text as typed (Fire would read ``2024`` as a number).

    Args:
        text: The argument as typed.

    Returns:
        The same text.
    """
    return text


# Keep filters, bounds and field names as typed.
set_parse_fns(
    RnalCLI,
    dict.fromkeys(("filters", "start", "end", "where", "fields", "by"), _text_arg),
)


def main(argv: list[str] | None = None) -> Any:
    """Entry point for the ``rnal`` console script.

    Args:
        argv: Optional argument list; defaults to ``sys.argv`` when ``None``.
            Passing a list lets tests drive the CLI without touching argv.

    Returns:
        Whatever the invoked subcommand returns (also printed by Fire).

    Raises:
        SystemExit: With code 1 after printing a concise message for an expected
            error (a server failure or refusal, network failure, invalid
            arguments, an output path that cannot be written).
    """  # ruff: ignore[extraneous-docstring-exception] - raised by wrapkit's run
    return run(
        RnalCLI,
        name="rnal",
        logger=_log,
        expected=(
            RnalError,
            QuotaExhausted,
            ValueError,
            requests.RequestException,
            OSError,
        ),
        argv=argv,
        bool_flags=_BOOL_FLAGS,
    )


def _utf8_pipes() -> None:
    """Write UTF-8 to stdout and stderr when they are pipes or files.

    On Windows, Python writes to a pipe or a file in the ANSI code page
    (cp1252), so Portuguese text piped to another program or redirected to a
    file could arrive garbled. An interactive console is left alone: Python
    already writes Unicode to it.
    """
    for stream in (sys.__stdout__, sys.__stderr__):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")


def cli() -> None:
    """Run the ``rnal`` console script (and ``python -m rnal``).

    The console-script wrapper passes the entry point's return value to
    ``sys.exit``, which would print a command's output a second time, to
    stderr, and exit with status 1. Fire has already printed it, so it is
    dropped here and a successful command exits 0. Piped output is UTF-8.
    """
    _utf8_pipes()
    main()
