# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Require wrapkit 0.11 (`wrapkit>=0.11,<0.12`).

### Fixed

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
