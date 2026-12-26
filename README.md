# rnal-client

[![PyPI](https://img.shields.io/pypi/v/rnal-client.svg)](https://pypi.org/project/rnal-client/)
[![CI](https://github.com/hmorao95/rnal-client/actions/workflows/ci.yml/badge.svg)](https://github.com/hmorao95/rnal-client/actions/workflows/ci.yml)
[![Docs](https://github.com/hmorao95/rnal-client/actions/workflows/docs.yml/badge.svg)](https://github.com/hmorao95/rnal-client/actions/workflows/docs.yml)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-checked-2a6db2.svg)](https://mypy-lang.org/)
[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit)](https://github.com/pre-commit/pre-commit)
[![zizmor](https://img.shields.io/badge/%F0%9F%8C%88-zizmor-white?labelColor=white)](https://zizmor.sh/)
[![Keep a Changelog](https://img.shields.io/badge/changelog-Keep%20a%20Changelog-orange.svg)](https://keepachangelog.com)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](https://opensource.org/license/mit)

A typed Python wrapper for Portugal's national registries of tourist
accommodation, published by Turismo de Portugal as open data on its ArcGIS
map server (`https://geo.turismodeportugal.pt/server/rest/services/TDP`):

- **`al`**, the Registo Nacional de Alojamento Local (RNAL): the
  short-term rental units (apartments, houses, rooms, guest houses and
  hostels) in the registry today, 111,703 on 19 December 2026, with their
  registration and opening dates, type, number of guests, address, position,
  parish, municipality, district, NUTS II and III regions and regional
  tourism body; units that have left the registry are not in it;
- **`et`**, the Registo Nacional dos Empreendimentos Turísticos (RNET):
  the tourist establishments open today (hotels, apartment hotels, tourist
  apartments and villages, rural and country houses, campsites...), 5,726
  on 19 December 2026, with type, star rating, rooms, beds, owner and
  operator, facilities and opening date;
- **`projects`**, the projects of tourist establishments with a favourable
  opinion from Turismo de Portugal: the pipeline of new hotels and of
  alterations to existing ones, 1,515 on 19 December 2026, decided from
  2006 to December 2026, with type, star rating, total and new units and
  beds, address and position;
- **`pip`**, prior information requests (pedidos de informação prévia)
  for tourist establishments with a favourable opinion, an earlier stage
  of the same pipeline, 157 on 19 December 2026, decided from 2015.

This wrapper:

- Describes each registry's fields and their codes (`fields`).
- Counts records (`count`) and computes grouped totals on the server
  (`counts`: records and guests, units and beds, or new units and beds, by
  municipality, parish, type... in one request).
- Fetches records (`records`, `units`, `establishments`, `projects`)
  filtered by field values, by registration (AL), opening (ET) or decision
  (projects, prior requests) date and by any ArcGIS SQL condition, page by
  page.
- Returns typed pandas (or polars) frames: whole numbers as `Int64`, dates
  as datetimes, text trimmed, and the published position also as
  `latitude` and `longitude`.
- Writes CSV, Excel, Parquet or JSON.
- Sends at most one request a second, retries transient failures and can
  cache answers on disk (off by default).
- Is fully typed (strict `mypy` and `ty`, PEP 561 `py.typed`).

No API key required. The data are under CC BY 4.0: see
[Data and terms](#data-and-terms).

## Installation

```bash
pip install rnal-client
# or
uv add rnal-client
```

The development version installs from GitHub:
`pip install git+https://github.com/hmorao95/rnal-client`.

For polars output, add the `polars` extra
(`pip install "rnal-client[polars]"`).
Python 3.12 or later.

## Usage

```python
from rnal import RnalClient

# Use as a context manager so the HTTP session is closed for you.
with RnalClient() as client:
    # What each registry holds, with the codes of coded fields.
    client.fields()  # Alojamento Local
    client.fields("et")  # tourist establishments

    # How many AL units registered in Lisbon in 2024 are still in the registry?
    # (Units that have left it since are not counted; see "Output".)
    client.count({"Concelho": "Lisboa"}, start="2024", end="2024")

    # AL units and guests by municipality and type in the Algarve: one request.
    algarve = client.counts(["Concelho", "Modalidade"], {"NUTSII": "Algarve"})

    # Hotel beds by region and star rating.
    beds = client.counts(
        ["NUTSII", "Categoria"], {"TipologiaET": "Hotel"}, registry="et"
    )

    # The AL units of Porto registered since 2023, a few fields.
    porto = client.units(
        {"Concelho": "Porto"},
        start="2023",
        fields=["NrRNAL", "DataRegisto", "Modalidade", "NrUtentes", "Freguesia"],
    )

    # Every five-star hotel.
    hotels = client.establishments({"TipologiaET": "Hotel", "Categoria": "5"})

    # The hotel pipeline: new units and beds approved since 2024 by region,
    # and the projects of new hotels (not alterations).
    pipeline = client.counts("NUTSII", registry="projects", start="2024")
    new_hotels = client.projects(
        {"TipologiaET": "Hotel", "AlteracoesETClass": "Não"}, start="2024"
    )

    # Any condition in ArcGIS SQL.
    large = client.units(where="NrUtentes >= 20")
```

**Filters** map a field to a value or to several (a list, a column of a frame,
an array...). Field names are those of `fields()` (`Concelho`, `Freguesia`,
`Distrito`, `NUTSII`, `NUTSIII`, `Modalidade`, `TipologiaET`, `Categoria`...);
text is compared on the server without regard to case or accents; coded fields
take the code (`Moradia`, `EstabelecimentoHospedagem`, `Hotel`, `CasaDeCampo`,
`5`), which `fields()` lists. Give a number field a number (`{"NrUtentes": 4}`):
the server refuses quoted text there. The command line does it for you
(`--filters "NrUtentes=4"`). `where` adds any further condition in ArcGIS SQL.
The values are part of the request's address. A list of 300 registration numbers
was accepted; longer ones were not tried, so give several thousand in parts.

In a filter on a date field (`DataRegisto`, `DataAberturaPublico`,
`DataTituloValAbert`, `DataDespachoSuperior`), a `date` means that whole day,
and a `datetime` or a pandas `Timestamp` that moment, in Lisbon clock time and
to the second: `pd.Timestamp("2024-06-15")` is midnight only. Text is read the
same way: `"2024-06-15"` is the day, `"2024-06"` the month, `"2024"` the year and
`"2024-06-15 09:30:05"` the moment.

**`start` and `end`** take a day (`"2024-06-15"`, a `date`) or a period
(`"2024"`, `"2024-Q2"`, `"2024-06"`); a day given as `end` is the last one
kept, and a period is kept whole. A day that can be read in two ways, such as
`"01/11/2026"`, is refused: write the year first. They select on the
registration date (`DataRegisto`) in the AL registry, on the opening date
(`DataTituloValAbert`) in the ET registry and on the date of the decision
(`DataDespachoSuperior`) for projects and prior requests; records without that
date are left out.

## Output

`records`, `units` and `establishments` return one row per record, the
fields in the server's order with the server's names:

- **whole numbers** (registration numbers, guests, rooms, beds) as `Int64`;
- **dates** as datetimes in Lisbon clock time, without a time zone
  (`DataRegisto` keeps its time of day; opening dates are at midnight). The
  server names no time zone, but registrations keep the same hours of the day
  in summer and in winter, so do not convert them;
- **text** trimmed of outer spaces; coded fields keep their codes
  (`Apartamento`, `NaoFiavel`), whose labels `fields()` gives;
- **positions**: `LatLong` as published (`"40,1234 ; -8,1234"`, with
  decimal commas or points), plus `latitude` and `longitude` as floats.
  `FiabilidadeGeo` says how reliable the geocoding is (`Fiavel`,
  `PoucoFiavel`, `NaoFiavel`): many AL positions are not reliable.

`counts` returns one row per group: the group fields, typed as above,
`records`, and the summed capacity, `NrUtentes` (guests) for AL, `NrUnidAloj`
(units) and `NrCamasFixas` (fixed beds) for ET, and `NovasUnidAloj` and
`NovasCamas` (the units and beds a project adds) for projects and prior
requests. A capacity field to group by (`counts("NrUtentes")`: units by number
of guests) is not summed as well. The server puts groups together that differ
only in case or accents, and `counts` those that differ only in outer spaces.

As published in December 2026:

- The AL registry lists the units registered now. A unit that has left the
  registry is gone from it, without a trace: at least 144 units left between
  19 and 25 December 2026. A count by registration year is therefore the number
  of units registered that year **and still in the registry**, not the number
  registered that year, and the older the year, the longer its units have had
  to leave. The registry cannot give the number registered in 2024, nor how
  many units there were at an earlier date. To follow entries and exits, keep
  dated copies of it.
- 496 AL units (on 19 December) have a registration date before 2000, the
  earliest on 1 January 1900; these are placeholders, not real dates. Drop
  them before counting units by registration year.
- Some values are not in the fields' code lists: `Modalidade` `Quartos`
  (rooms) for some units; `FiabilidadeGeo` `Fiável`, the label, instead of
  the code `Fiavel` for 583 AL units, and `Pouco Fiável` for 3 establishments;
  `Categoria` `Sem atribuição de` for 120 campsites. They are kept as
  published. The server takes `Fiavel` and `Fiável` for the same text, so a
  filter finds both and `counts` puts them together; in a frame, ask for both:
  `frame["FiabilidadeGeo"].isin(["Fiavel", "Fiável"])`.
- A few `LOCALIDADE` values start with a space. `records` and `counts` trim it,
  but a filter on the name does not find them.
- The ET registry lists the establishments open now; closed ones are not
  in it, so it gives no history of closures.
- In `projects` and `pip`, `NrUnidAloj` and `NrCamasFixas` are the
  establishment's units and beds once the project is done, and
  `NovasUnidAloj` and `NovasCamas` what the project adds. For a new
  establishment (`AlteracoesETClass` `Não`) the two are nearly always
  equal; for an alteration of an existing one (`Sim`, 124 projects) the
  new figures are the change, sometimes negative.
- The `projects` layer holds projects decided since 2006 (94 in 2009
  alone): it is a record of favourable opinions, not a list of projects
  still to be built, and a favourable opinion does not mean the hotel was
  built. `NrRNET` is often empty or `-`; 14
  projects have no decision date.

### Requests per call

`count` and `counts` send one request. `records` sends one per 10,000
records (`PAGE_SIZE`): the whole AL registry is 12 requests, about 65 MB and
some 15 seconds, also when repeated with a cache (see "Cache"); asking for
fewer `fields` makes it much smaller. `fields`
sends one request per registry and client. On the command line, a `--filters`
value written as a number adds one request, to read the registry's fields.

## Files

```python
with RnalClient() as client:
    client.to_file("al.parquet")
    client.to_file("lisbon.csv", {"Concelho": "Lisboa"})
    client.to_file("hotels.xlsx", {"TipologiaET": "Hotel"}, registry="et")
```

The format follows the extension: `.csv`, `.xlsx`, `.parquet` or `.json`.

Text is written as the server sends it. A spreadsheet reads a CSV cell that
starts with `=`, `+`, `-` or `@` as a formula, so a unit's name could run as one:
to open the data in Excel, write `.xlsx`, where text stays text.

## Cache

Answers can be kept on disk for six hours: `RnalClient(cache_dir="cache")`,
or wrapkit's `DEFAULT_CACHE_DIR` for `~/.cache/rnal`. The cache is off by
default. Errors are not kept, nor are records of more than one page (10,000):
units leave the registry, and pages of different hours would not fit together.
Keep a large download with `to_file`.

## Request limits

The map server publishes no request limit and sends no rate-limit headers.
The client sends at most one request a second (`RATE_LIMIT`; a slower
`requests_per_second` is allowed, a faster one is refused) and retries 429,
500, 502, 503 and 504 answers and dropped connections with backoff.

## Command line

```bash
# What the registries hold
rnal fields
rnal --registry et fields
rnal count --filters "Concelho=Lisboa" --start 2024 --end 2024

# Totals by group, computed on the server
rnal counts Concelho --filters "NUTSII=Algarve"
rnal --registry et counts "NUTSII,Categoria" --filters "TipologiaET=Hotel"
rnal --registry projects counts NUTSII --start 2024

# Records to stdout as CSV (values of a field joined by |, fields by ;, each
# field once)
rnal records --filters "Concelho=Porto;Modalidade=Apartamento|Moradia" --start 2025
rnal records --where "NrUtentes >= 20" --fields "NrRNAL,Concelho,NrUtentes"
rnal count --filters "DataRegisto=2024-06-15"

# Files; progress on stderr, a full debug log, a cache
rnal to-file al.parquet
rnal --registry et to-file hotels.csv --filters "TipologiaET=Hotel"
rnal records --filters "Concelho=Faro" --log-level info --log-file rnal.log
rnal --cache-dir .cache counts Distrito
```

## Logging

The package logs to the `rnal` logger (requests at DEBUG, retries at
WARNING). The command line prints warnings to stderr by default; set
`--log-level info` or `debug`, and `--log-file` for a full log.

## Errors

- `QueryError`: the server refused the query, usually for an unknown field
  name or a malformed `where` (`code`, `message`, `details`). ArcGIS sends
  these with HTTP 200.
- `RnalHTTPError`: the server answered with an error status
  (`status_code`, `url`, `detail`).
- `BlockedError`: the server answered with a web page instead of data.
- `RnalError`: the base class, also raised for an answer that is not the
  expected JSON, or records that cannot be read to the end.
- `ValueError`: a bad argument (an unknown registry, a filter key that is
  not a field name, an empty list of values or fields, a missing value in a
  filter, a date that cannot be read or can be read in two ways, `start` after
  `end`, a field given twice in `--filters`).

The command line prints these as one line and exits with status 1.

## Layout

<!-- docs-layout-start -->

```text
src/rnal/
  __init__.py     public API (re-exports) and __version__
  __main__.py     only runs cli.cli, for `python -m rnal`
  cli.py          the python-fire CLI and the console-script entry point cli()
  client.py       RnalClient; the only module that makes HTTP requests
  exceptions.py   RnalError and its subclasses
  registries.py   the two registries (REGISTRIES) and the where-clause builder
tests/
  __init__.py     makes tests a package (tests import conftest's helpers)
  conftest.py     made-up answers in ArcGIS's format; HTTP is stubbed
  test_cli.py     the command line
  test_client.py  the client
  test_exceptions.py  the exception classes
  test_live.py    one live check against the map server, deselected by default
  test_metadata.py  versions agree, the package ships typed
  test_registries.py  the registries and the where clauses
docs/             Sphinx site: index, installation, usage, layout, api, changelog
```

`client.py` imports `exceptions` and `registries`, never `cli`. The client
is built on `wrapkit.client.BaseClient`, which owns the session, the
throttle, the retries and the cache.

<!-- docs-layout-end -->

## Documentation

The full documentation (this guide and the API reference) is at
<https://hmorao95.github.io/rnal-client/>. It is built with Sphinx from `docs/`:

```bash
uv run --isolated --python 3.13 --group docs sphinx-build docs docs/_build/html
```

## Development

```bash
git clone https://github.com/hmorao95/rnal-client.git
cd rnal-client
uv sync
uv run pytest                      # never calls the server
uv run pytest -m live --no-cov     # one smoke test against the server
```

The tests serve made-up answers in ArcGIS's format; see `AGENTS.md` for
the quality gate and the conventions.

## Citation

If you use this package, please cite it (see CITATION.cff):

> Morão, H. (2026). *rnal-client* (version 0.2.0). https://github.com/hmorao95/rnal-client

Please also credit the data source, Turismo de Portugal.

## Data and terms

The MIT License covers this code only, not the data. The registries are
published by Turismo de Portugal, I.P. under the
[Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/)
licence: so say its open data portal (`dadosabertos.turismodeportugal.pt`)
and its records on dados.gov.pt ("Estabelecimentos de Alojamento Local",
"Empreendimentos Turísticos Existentes", "Projetos de Empreendimentos
Turísticos com Parecer Favorável do TdP" and "Pedidos de Informação Prévia
de Empreendimentos Turísticos com Parecer Favorável do TdP"), read on 19
December 2026.

CC BY 4.0 lets you share and adapt the data, also commercially, if you
credit the source, link the licence and say whether you changed the data.
This wrapper changes the form, not the content: it trims text, turns dates
and numbers into typed values, and adds `latitude` and `longitude` read from
`LatLong`. Say so if you publish data fetched with it.

For example: "Source: Turismo de Portugal, Registo Nacional de Alojamento
Local (geo.turismodeportugal.pt), accessed on 19 December 2026, CC BY 4.0."

**Personal data.** Many AL units are run by private persons: a unit's
`Denominacao` is sometimes a person's name, and its address and position
point at a home. A licence on the data does not lift the GDPR. For research,
prefer `counts` and the `fields` argument, which leave names and addresses
out, and do not publish records that identify people.

The package ships no data, and its tests use made-up values only. Not
affiliated with or endorsed by Turismo de Portugal.
