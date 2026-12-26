# Usage

## Getting started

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
