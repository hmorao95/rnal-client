# Installation

Requires Python 3.12 or newer.

```bash
uv add rnal-client
# or
pip install rnal-client
```

The development version installs from GitHub:
`pip install git+https://github.com/hmorao95/rnal-client`.

To work on the package itself, clone it and let uv create the environment:

```bash
git clone https://github.com/hmorao95/rnal-client.git
cd rnal-client
uv sync
uv run rnal fields
```

## Optional extras

`as_polars=True` needs [polars](https://pola.rs/), an optional extra:

```bash
uv add "rnal-client[polars]"
# or
pip install "rnal-client[polars]"
```

`pyarrow` (Parquet export) is a regular dependency; Excel export uses
`openpyxl`, which comes with `wrapkit`.

## No API key

Turismo de Portugal's map server is public: no key or other secret is
needed, for live use or for the test suite.

## Building these docs

The docs build needs Python 3.13 or newer; uv fetches it if needed:

```bash
uv run --isolated --python 3.13 --group docs sphinx-build docs docs/_build/html
```

Then open `docs/_build/html/index.html`.
