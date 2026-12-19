# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `RnalClient`, a client of Turismo de Portugal's open data map server
  (`https://geo.turismodeportugal.pt/server/rest/services/TDP`) for two
  registries: Alojamento Local units (RNAL, `registry="al"`) and the tourist
  establishments open today (RNET, `registry="et"`). Built on wrapkit's
  `BaseClient`:
  - `fields` describes a registry's fields and the codes of coded fields.
  - `count` counts records; `counts` computes records and summed capacity
    (guests, or units and beds) by group on the server.
  - `records`, `units` and `establishments` fetch records page by page,
    filtered by field values, by registration or opening date and by any
    ArcGIS SQL condition, as typed pandas or polars frames, with the
    published position also as `latitude` and `longitude`.
  - `to_file` writes CSV, Excel, Parquet or JSON.
  - One request a second, retries of transient failures, an opt-in on-disk
    cache.
- The `rnal` command line (`fields`, `count`, `counts`, `records`,
  `to-file`, with `--registry et`).

[Unreleased]: https://github.com/hmorao95/rnal-client/commits/main
