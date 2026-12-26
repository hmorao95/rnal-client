# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Require wrapkit 0.11 (`wrapkit>=0.11,<0.12`).
- With a cache, records of more than one page (10,000) are no longer kept, only
  whole answers: see the paging fix below. Repeating a download of the whole
  registry takes twelve requests again; keep it with `to_file`.
- Now a `ValueError`: a day that can be read in two ways, such as `01/11/2026`,
  or text that is no one day or period (`24-06-15`, `2024-T2`), in `start`, `end`
  and filters; an empty choice of `fields`, which returned every field; a field
  given twice in `--filters`; a missing value, or a time with a time zone or a
  fraction of a second, in a filter.
- The command line no longer prints an empty line after its CSV.
- The documentation now says that dates are in Lisbon clock time, not in UTC. The
  values have not changed; undo any conversion from UTC.
- It also says that a count of units by registration year holds only the units
  still in the registry, not all that were registered that year.
- It names the values outside the code lists, such as the reliability `Fiável`
  beside `Fiavel`. They are kept as published.

### Fixed

- A `date` in `filters` meant midnight, and a `datetime` lost its time. A filter
  on the registration date, which has a time of day, therefore found nothing on
  most days: `{"DataRegisto": date(2026, 12, 25)}` gave 0 where `start` and `end`
  gave 8. A `date` is now that whole day and a `datetime` that moment; text for a
  date field is read the same way, on the command line too
  (`--filters "DataRegisto=2024-06-15"`). Fetch again what was selected by
  `DataRegisto` in `filters`: it is too small, and mostly empty.
- A day written `01/11/2026` in `start` or `end` was read as 11 January. Fetch
  again what was selected with such a day: its dates do not fit the days meant.
- `counts` grouped by a date gave numbers such as `1733097600000`. Its group
  fields now have the types of `records`. Saved tables can be converted with
  `pd.to_datetime(column, unit="ms")`.
- `counts` grouped by a capacity field (`NrUtentes`, `NrUnidAloj`,
  `NrCamasFixas`, `NovasUnidAloj`, `NovasCamas`) always failed with
  `QueryError`. It now gives the records by number of guests, units or beds; the
  sum of that same field is left out.
- `counts` listed a group twice when the server holds its name with and without
  outer spaces, as for five values of `LOCALIDADE`. The text is now trimmed as in
  `records`, and the counts and sums of such rows are added up. In a saved table,
  trim the group fields and add up the rows, or fetch it again.
- Units were missing from `records` and `to_file` when others left the registry
  between two pages: during a download, or, with a cache, between an interrupted
  one and its repetition within six hours. As many units that had left were then
  still in the table, so its length looked right. Each page now starts after the
  last `OBJECTID` of the page before. A page without a new record, though more
  were due, is now an `RnalError`; it could end the table early. Fetch again files
  of more than 10,000 records that were made with a cache after an interrupted
  run; nothing in the file shows it.
- With a cache, an error that the server sends with HTTP 200, or an answer cut
  short, was repeated for six hours. It is no longer kept. Empty the cache folder
  once after the update, since it can still hold errors and single pages.
- A pandas column, an array or any other iterable in `filters` is now a list of
  values, and NumPy's numbers are numbers: `list(frame["NrRNAL"])` was refused.
- `latitude` and `longitude` were missing for the two hotels whose position has
  no semicolon. Hotel files made before lack these two.
- `count`, `counts`, `records` and `to_file` with a full day as `end`
  (`"2024-06-15"`, or `--end 2024-06-15`) left out that last day, and the same
  day as `start` and `end` was refused with "start is after end". The day is
  now kept, as documented, with or without a time (`"2024-06-15T18:30"`). A
  `date` or a period (`"2024-06"`) as `end` was not affected. If you saved
  records or counts fetched with a day written as text, fetch them again: they
  miss that day.
- On the command line, `--filters` on a number field (`"NrUtentes=4"`) always
  failed: the value went out as text, which the server refuses. The value is
  now sent as a number when the registry describes the field as one; digits in
  a text field (`Categoria=5`) stay text. A filter value written as a number
  costs one more request, to read the registry's fields.

## [0.1.0] - 2026-12-20

### Added

- `RnalClient`, a client of Turismo de Portugal's open data map server
  (`https://geo.turismodeportugal.pt/server/rest/services/TDP`) for four
  registries: Alojamento Local units (RNAL, `registry="al"`), the tourist
  establishments open today (RNET, `registry="et"`), and the projects
  (`registry="projects"`) and prior information requests (`registry="pip"`)
  of tourist establishments with a favourable opinion from Turismo de
  Portugal. Built on wrapkit's `BaseClient`:
  - `fields` describes a registry's fields and the codes of coded fields.
  - `count` counts records; `counts` computes records and summed capacity
    (guests, units and beds, or new units and beds) by group on the server.
  - `records`, `units`, `establishments` and `projects` fetch records page
    by page, filtered by field values, by registration, opening or decision
    date and by any
    ArcGIS SQL condition, as typed pandas or polars frames, with the
    published position also as `latitude` and `longitude`.
  - `to_file` writes CSV, Excel, Parquet or JSON.
  - One request a second, retries of transient failures, an opt-in on-disk
    cache.
- The `rnal` command line (`fields`, `count`, `counts`, `records`,
  `to-file`, with `--registry et`, `projects` or `pip`).

[Unreleased]: https://github.com/hmorao95/rnal-client/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/hmorao95/rnal-client/releases/tag/v0.1.0
