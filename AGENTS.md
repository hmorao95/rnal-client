# Agent guide

Instructions for AI coding agents working in this repository. Human contributors
may find it useful too.

## What this is

`rnal-client` (import name `rnal`, command `rnal`) is a small, typed Python
wrapper for Portugal's national registries of tourist accommodation,
published by Turismo de Portugal as open data on its ArcGIS map server
(`https://geo.turismodeportugal.pt/server/rest/services/TDP`): the Registo
Nacional de Alojamento Local (RNAL, registry `al`), the tourist
establishments open today from the RNET (registry `et`), and the projects
(`projects`) and prior information requests (`pip`) of tourist
establishments with a favourable opinion from Turismo de Portugal. It
describes the
fields, counts records and computes grouped totals on the server, and
fetches records as typed pandas or polars frames, with file export, an
opt-in on-disk cache and a python-fire CLI.

Layout:

- `src/rnal/`: the package.
  - `client.py`: `RnalClient`, the whole HTTP and data layer (`fields`,
    `count`, `counts`, `records`, `units`, `establishments`, `projects`,
    `to_file`), built on wrapkit's `BaseClient`, which owns the session
    (`close`, `with`), the User-Agent, the base URL, the timeout, the
    retries, the disk cache and the throttle. Also the paging, the typing by field
    definitions (`_typed`) and the date bounds.
  - `registries.py`: the frozen dataclass `Registry`, the four registries
    (`REGISTRIES`), `registry_of`, the reading of days and periods
    (`days_of`) and the building of `where` clauses (`sql_text`,
    `where_clause`).
  - `exceptions.py`: `RnalError` and its subclasses.
  - `cli.py`: the Fire CLI (`RnalCLI`; `main`, which returns the command's
    value for callers and tests; `cli`, the console-script entry point
    (`rnal.cli:cli`), which returns `None` so a successful command exits 0
    and switches redirected stdout/stderr to UTF-8).
  - `__main__.py`: only runs `cli()`, for `python -m rnal`.
  - `__init__.py`: re-exports the public API and defines `__version__`;
    `py.typed` marks the package typed.
- `tests/`: network-mocked pytest suite, one file per module.
  `tests/conftest.py` builds every answer from **made-up** data in ArcGIS's
  format (no recorded answers are stored). `test_live.py` is the one
  optional live smoke test (marker `live`, deselected by default).
- `docs/`: the Sphinx site (built in CI, published to GitHub Pages).
- `examples/`: runnable examples (they call the live server).

Shared plumbing comes from [`wrapkit`](https://github.com/hmorao95/wrapkit),
from PyPI (`wrapkit>=0.11,<0.12` in `pyproject.toml`): the client base class
(`wrapkit.client.BaseClient`), the package logger and CLI logging, the CLI
runner (`wrapkit.cli.run`) with `as_text` and `set_parse_fns`, the period
bounds (`wrapkit.frames.period_start`, `period_end`, behind `days_of`), the
disk cache,
retries, the throttle and the User-Agent, polars conversion and every file
write (`wrapkit.io.write_frame`; write files only through it). Fix shared
bugs there, release it to PyPI, then raise the bound here. These stay here:
the server's address and request rate, the registries, the `where`
building, the paging and the typing. wrapkit has no ArcGIS builder yet; if
one is added, this client is a candidate to move onto it.

## Setup

Managed with [uv](https://docs.astral.sh/uv/). One command:

```bash
uv sync
```

`.python-version` pins the local environment to Python 3.12, the minimum
supported version. CI sets `UV_PYTHON` for each job (3.12 for the checks,
3.12 and 3.13 for the tests). Keep that variable.

On Windows, deep checkout paths break mypy and deptry ("filename too long"):
run `git config core.longpaths true`, and if needed point uv at a short
environment path with `UV_PROJECT_ENVIRONMENT`.

Run anything through `uv run`:

```bash
uv run rnal fields
uv run python -m rnal --help
```

The map server is public: no API key or other secret is needed, for live
use or for the tests.

## Quality gate (must pass before every commit)

CI runs exactly these; run them locally first:

```bash
uv run ruff check .
uv run ruff format --check .
uv run codespell src tests docs README.md CHANGELOG.md
uv run deptry src
uv run interrogate -c pyproject.toml src tests         # docstring coverage >= 95%
uv run mypy                                             # strict
uv run ty check
uv run pytest                                           # also checks pyproject == CITATION == README
uv run python -m wrapkit.layout check                   # the shared wrapper layout
uv run --isolated --python 3.13 --group docs sphinx-build -W --keep-going -b html docs docs/_build/html   # docs build, warnings are errors
uv lock --check
```

`uv run pytest` also enforces test coverage >= 95% (`fail_under` in
`[tool.coverage.report]`) and deselects the live test (`-m 'not live'` in
`addopts`; run it with `uv run pytest -m live --no-cov`, five requests, a few
seconds). The docs build runs in its own workflow
(`.github/workflows/docs.yml`), on Python 3.13: the `docs` group needs it
(`[tool.uv.dependency-groups]`), because Sphinx for 3.12 holds docutils at a
version with known vulnerabilities. `docs/usage.md` mirrors the README from
"Usage" to "Errors": keep them in step when a feature changes.

`uvx pre-commit run --all-files` runs the hooks in `.pre-commit-config.yaml`
(install them once with `uvx pre-commit install`). Besides ruff, codespell,
mypy, ty and the whitespace checks, they validate `pyproject.toml`
(validate-pyproject), keep `uv.lock` in step with it (uv-lock), and check the
workflows with zizmor, actionlint and check-github-workflows. Every hook is
pinned to a commit SHA; the ruff and codespell hooks match the versions in
`uv.lock`.

Do not weaken the gate to make it pass. Fix the code, or if a rule is genuinely
wrong for a case, add a narrowly-scoped ignore with a comment explaining why.

## The map server, as found

Checked live on 19 December 2026 (the four layers' descriptions, counts,
grouped statistics, where clauses, every page of the AL layer).

### Limits and terms

- **No published limit:** no rate-limit headers (an `AGS_ROLES` cookie is
  set; ignore it). `RATE_LIMIT = RateLimit(requests_per_second=1.0)` is the
  client's choice; keep every request behind the throttle and never raise
  it. 429, 500, 502, 503 and 504 are retried with backoff.
- **Refused queries** come back with HTTP 200 and `{"error": {"code": 400,
  "message": "Failed to execute query.", "details": []}}` (an unknown field
  in `where`, for example); `_get` raises `QueryError`. A grouped query with
  a sum named as one of its group fields is refused too ("Unable to complete
  operation."), so `counts` leaves that sum out.
- `BlockedError` is raised for an HTML answer; none was seen. Never add code
  that tries to get past a block. The client sends only the requests a user
  asks for; do not add crawling (fetching other layers unprompted).
- **Licence:** CC BY 4.0. The ArcGIS item of the AL layer
  (`4e62eb1977564991bd01e61d7aa8266f`, `licenseInfo` "CC by 4.0") and the
  dados.gov.pt records of Turismo de Portugal ("Estabelecimentos de
  Alojamento Local", "Empreendimentos Turísticos Existentes", "Projetos de
  Empreendimentos Turísticos com Parecer Favorável do TdP", "Pedidos de
  Informação Prévia de Empreendimentos Turísticos com Parecer Favorável do
  TdP", all `cc-by`) say so. The README asks for credit and says what the
  client changes.
- **Personal data:** AL records name the unit (`Denominacao`, sometimes a
  person's name) and give its street address and position; ET records name
  owner and operator companies and give e-mail addresses and websites. The
  README warns about the GDPR. Never commit any record: the tests use
  made-up data, as in every wrapper.

### Layers

- **AL:** `OpenData_AL/MapServer/6` ("Alojamento Local"), 111,703 records,
  point geometry in Web Mercator (`wkid` 102100), not asked for. Fields:
  `OBJECTID`, `NrRNAL` (integer), `Denominacao`, `DataRegisto` (date with a
  time of day), `DataAberturaPublico` (date), `Modalidade` (coded:
  `Moradia`, `Apartamento`, `EstabelecimentoHospedagem`,
  `EstabelecimentoHospedagemHostel`; the data also hold `Quartos`, not in
  the code list), `NrUtentes`, `Endereco` (trailing spaces), `CodigoPostal`,
  `LOCALIDADE`, `LatLong` (`"40,1234 ; -8,1234"`, decimal commas in old
  records and points in new ones), `FiabilidadeGeo` (coded: `Fiavel`,
  `PoucoFiavel`, `NaoFiavel`; 583 records hold the label `Fiável`), `DTMNFR` (six-digit parish code, text),
  `Freguesia`, `Concelho`, `Distrito`, `NUTSIII`, `NUTSII`, `ERT`,
  `SeloCleanSafe` (`Sim`/`Não`).
- **ET:** `OpenData_ETExistentes/MapServer/0` ("ET Existentes"), 5,726
  records: `NrRNET` (text), `Denominacao`, `EntProprietaria`,
  `EntExploradora`, `TipologiaET` (coded: `Hotel`, `HotelApartamento`,
  `HotelRural`, `Pousada`, `ApartamentosTuristicos`, `AldeamentoTuristico`,
  `TurismoDeHabitacao`, `CasaDeCampo`, `Agroturismo`,
  `ParqueCampismo/Caravanismo`, `EdAutCarUnifCT`), `Categoria` (`0` to
  `5`), counts of units, beds, rooms, suites, apartments, houses and
  campers, facilities (`CampoGolfe`, `SPA`, `SalasReunioes`...),
  `DataTituloValAbert` (a date, though labelled "Ano de abertura"),
  `Website`, `Email`, and the same address and area fields as AL. Two
  positions have no semicolon (`"40,1234-8,1234"`); `Categoria` is `Sem
  atribuição de ` for 120 campsites, and `FiabilidadeGeo` `Pouco Fiável` for
  3 establishments.
- **Projects** (`registry="projects"`): `OpenData_ET_PF/MapServer/1`
  ("Projetos de ET com Parecer Favorável do TdP"), 1,515 records, polygon
  geometry, not asked for; **prior requests** (`registry="pip"`):
  `OpenData_ET_PIP_PF/MapServer/2`, 157 records, the same fields. Fields:
  the ET ones without owner, operator, e-mail or website, plus
  `AlteracoesETClass` (`Sim`/`Não`/`Buffer`: an alteration of an existing
  establishment), `NovasUnidAloj` and `NovasCamas` (units and beds the
  project adds; negative for some alterations), `DataDespachoSuperior`
  (the decision, nearly always at midnight; 2006-03-28 to 2026-12-14 for projects,
  from 2015 for prior requests; 14 projects without one), `IntegraCT` and
  `DesignacaoCT` (a tourist complex). `NrRNET` is often null or `-`. The
  layer holds decisions back to 2006 (94 projects decided in 2009), so it
  is a record of favourable opinions, not of projects still to be built.
- Each layer's description is at `{layer}?f=json` (`fields` with types,
  aliases and coded-value domains; `maxRecordCount` 200,000; pagination,
  statistics and `orderByFields` supported; standardized SQL).
- **Query:** `{layer}/query` with `where`, `outFields`,
  `returnGeometry=false`, `orderByFields=OBJECTID`, `resultOffset`,
  `resultRecordCount`, `f=json`. An answer cut short by the server's limit
  carries `exceededTransferLimit: true`. A page of 20,000 AL records with
  all fields was 11.5 MB and took under two seconds. `returnCountOnly=true`
  gives `{"count": n}`. `groupByFieldsForStatistics` with `outStatistics`
  (JSON list of `count`/`sum`...) gives grouped totals in one request.
- **Where clauses:** string equality ignores case and accents (`Concelho =
  'lisboa'` matches `Lisboa`, `FiabilidadeGeo = 'Fiavel'` also `Fiável`), and
  so does grouping, but a leading space makes another value; `IN (...)`,
  `DATE 'YYYY-MM-DD'` literals (midnight) and quotes doubled inside strings
  work, and so do `TIMESTAMP 'YYYY-MM-DD hh:mm:ss'` and `OBJECTID > n` with
  `orderByFields=OBJECTID` (checked on 26 December 2026: two pages of a query
  with `OR` in brackets, a moment, and a day in summer gave the records of the
  whole layer read the day before).
- **Dates** are milliseconds since 1970 that give Lisbon clock time when read
  as UTC. The layers name no time zone (`dateFieldsTimeReference` is null),
  but the AL registrations since 2019 (read on 25 December 2026) keep the same
  hours in summer and in winter: the nightly batch starts at 00:00, and those
  of office hours are made at about 13:40 on average. `DataRegisto` has a time
  of day, to the second; only 10,818 of 111,681 are at midnight. The earliest
  is 1900-01-01: 495 AL records are dated before 2000, placeholders.
- **Units leave the AL layer** without a trace: 111,703 records on 19 December
  2026, 111,681 on 25 December, 122 of them registered since the 20th, so at
  least 144 left. Counts by registration year hold only units still there.

## Conventions

- **Docstrings**: Google style: a summary line, an explanatory paragraph where
  useful, then `Args:` / `Returns:` / `Raises:`. `interrogate` and the ruff
  `D`/`DOC` rules enforce this. Comment non-obvious lines.
- **Typing**: `mypy --strict` and `ty check` must pass; annotate everything.
  `from __future__ import annotations` is on. `records` is overloaded on
  `as_polars` so callers get `pd.DataFrame` or `pl.DataFrame`.
- **Exceptions**: assign the message to a `msg` variable, then `raise` (ruff
  `EM`). Package errors derive from `RnalError`; bad arguments (an unknown
  registry, a filter key that is not a field name, a bound that cannot be
  read, a reversed range) are `ValueError`.
- **HTTP**: every request goes through `RnalClient._get`, which hands it to
  `BaseClient._send` (cache lookup, except for the later pages of `records`,
  retries, the throttle), adds `f=json`, decodes the JSON and raises
  `QueryError` for an ArcGIS error object. `_check` maps a web page or an error status to the
  package's errors. The User-Agent is `BaseClient`'s (`distribution =
  "rnal-client"` and its installed version), sent even through a caller's
  session (`force_user_agent`). Do not name a method `_url`: `BaseClient`
  has one.
- **Queries**: filters become `field = 'value'` or `field IN (...)` through
  `sql_text`, which doubles quotes; filter keys must be plain names. In a
  filter, a day is the range from its midnight to the next (`_condition`), and
  a time a `TIMESTAMP`; `sql_text` alone writes a date as midnight, which is
  what `start` and `end` need. `_DATE_FIELDS` names the fields whose text is
  read as a date. `where` is
  the caller's own SQL, added in parentheses. The command line's `--filters`
  values are text: `_typed_filters` turns those of the registry's number fields
  into numbers, by the field's type, never by the value alone. Records are
  paged by `PAGE_SIZE` in `OBJECTID` order, each page after the last
  `OBJECTID` of the one before, until a short page without
  `exceededTransferLimit`. Never page by `resultOffset`: units that leave the
  registry between two pages would move others out of sight.
- **Types**: `_typed` types each column by the answer's field definitions
  (integers `Int64`, decimals `float64`, dates as datetimes, text trimmed)
  and adds `latitude` and `longitude` from `LatLong`; `counts` types its group
  fields the same way (`_typed_column`). Keep the server's field names, order
  and codes, also those outside the code lists (`Fiável`); do not translate
  or decode them.
- **Bounds**: `start` and `end` take days or periods and select on
  `Registry.date_field`. `days_of` reads them, with wrapkit's `period_start`
  and `period_end`, and refuses text with two readings (`01/11/2026`, which
  pandas takes for 11 January). wrapkit from 0.11.10 on refuses more than
  before, so `days_of` hands it a day such as `10:00 30/11/2026` with its year
  first, and gives one message of its own for every refusal: every wrapkit
  version allowed here must read and refuse the same text.
- **Cache**: off by default (`cache_dir=None`). A caller opts in with a folder
  or wrapkit's `DEFAULT_CACHE_DIR` (`~/.cache/rnal`); six-hour TTL. Keep
  the default off. `_cacheable` keeps errors and pages that others follow out
  of it (grouped totals are one answer of any length), and `records` never
  caches a later page, so no result mixes pages of different hours.
- **Secrets**: none are needed.
- **Line length**: formatter targets 88; `E501` allows up to 150.
- **Imports**: fire is imported lazily (inside wrapkit's `run`) on purpose.

## Writing for human readers

Code comments, docstrings, docs, changelog entries, commit messages and PR
descriptions are read later by people who were not in the session that wrote
them. Write for those readers.

- Base public text on the final code and on facts you have checked. Describe
  the behaviour a user sees, or the problem being fixed, before the
  implementation, and use the real names of functions, files and parameters.
- Leave out abandoned approaches, intermediate edits, tool use, the local
  commands you ran, branch or draft status and the history of the session,
  unless the reader needs them to understand the change.
- A PR description says what changed and why. Do not list the checks CI
  already runs; do mention what CI cannot show, such as a run against the live
  service or a decision about the data terms.
- Keep existing comments that are still useful; change them only when the
  change makes them wrong.
- Before finishing, reread every text you changed as someone who has none of
  the session's context.

## Code review

- Be thorough: report bugs, regressions, weak or missing tests, unclear code,
  needless complexity and departures from this guide.
- Number the findings and order them by severity. Give the file and line for
  each, and mark it blocking or non-blocking.
- Review the change, not the codebase: do not report unrelated issues that
  were there before it. Do not hold human authors to rules meant only for
  agent sessions.

## Tests

- Never hit the network. HTTP is stubbed with `responses`. Register answers
  through `tests/conftest.py` (`add`, `add_layer`, `add_query`) and read the
  queries sent with `sent`; unregistered requests fail the test.
- **Test data must be made up.** `conftest.py` builds field definitions
  with a few of the real field names (`al_fields`) and records with
  invented names, places and numbers from simple formulas (`al_record`,
  `query_answer`). Never store or paste real records in the repository,
  even trimmed: the package ships no data, and the records hold personal
  data.
- CLI tests drive `rnal.cli.main([...])` with an argv list.
- `tests/conftest.py` loads `wrapkit.testing` (`pytest_plugins`); its autouse
  fixtures turn on `wrapkit_sleeps` (sleeps recorded, not slept; the
  `sleeps` fixture returns them), `wrapkit_fresh_throttles` and
  `isolated_home` (the default cache lands in a temporary folder), and reset
  the CLI's log handlers after each test. Never patch `wrapkit.http`
  internals.
- Add tests for every new behaviour; keep coverage healthy.

## Dependencies

- Add runtime deps with `uv add <pkg>`; dev/typing deps go in the `dev`/`typing`
  groups in `pyproject.toml`.
- A dependency used only at runtime by pandas (e.g. `pyarrow`) must be added to
  `[tool.deptry.per_rule_ignores] DEP002`, since it is not imported directly.

## Citation and data terms

Keep `CITATION.cff` and the README citation in step with each release (the
author e-mail is the GitHub no-reply address), and keep the README "Data and
terms" section true: the MIT License covers the code only; the registries
are Turismo de Portugal's under CC BY 4.0 (credit the source, link the
licence, say what the client changed: trimmed text, typed values, the added
`latitude` and `longitude`); the records hold personal data; no data is
shipped in the package, and the tests use made-up values only.

## Git and releases

- Work on a branch (`feature/…`, `fix/…`, `chore/…`), open a PR, and squash-merge
  once CI is green. Reference issues with `Closes #N`.
- **Commit as the repo owner.** Do not skip hooks or bypass signing.
- **Releasing** (SemVer): after merging to `main`,
  1. move the `[Unreleased]` changelog items under a new `## [X.Y.Z] - <date>`
     section and update the compare links at the bottom;
  2. bump the version in **`pyproject.toml`**, **`CITATION.cff`** (`version` and
     `date-released`), **`src/rnal/__init__.py`** (`__version__`), the README
     citation line, and **`uv.lock`** (`uv lock`);
  3. commit, push, wait for CI;
  4. `git tag -a vX.Y.Z` and `gh release create vX.Y.Z`.
- Releases publish to PyPI as `rnal-client`: publishing a GitHub release runs
  `.github/workflows/publish.yml` (there is no manual trigger), which checks
  that the tag, `pyproject`, `CITATION` and `__version__` agree, then builds
  with the locked `build` group. A second job, the only one that can get a
  PyPI upload token, publishes the built files through Trusted Publishing
  (needs the Trusted Publisher and the `pypi` environment). Never build or
  run repository code in that job. Release tags (`v*`) cannot be moved or
  deleted. Actions are pinned to commit SHAs; Dependabot keeps them current.
