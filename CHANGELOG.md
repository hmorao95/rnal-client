# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
