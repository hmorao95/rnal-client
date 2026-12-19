# rnal-client

A typed Python wrapper for Portugal's national registries of tourist
accommodation, published by Turismo de Portugal as open data (CC BY 4.0) on
its [ArcGIS map server](https://geo.turismodeportugal.pt/server/rest/services/TDP).

It covers the Registo Nacional de Alojamento Local (RNAL, about 112,000
short-term rental units), the tourist establishments of the RNET (hotels,
rural houses, campsites...) and the pipeline of hotel projects and prior
information requests with a favourable opinion: field descriptions, counts and grouped totals
computed on the server, and records as typed
[pandas](https://pandas.pydata.org/) or polars DataFrames, with CSV, Excel,
Parquet and JSON export, an opt-in on-disk cache and a
[python-fire](https://github.com/google/python-fire) command line. No API key
is required.

```python
from rnal import RnalClient

with RnalClient() as client:
    client.counts("Concelho", {"NUTSII": "Algarve"})
    client.units({"Concelho": "Porto"}, start="2023")
```

The import name is `rnal`; the distribution is `rnal-client`.

```{toctree}
:maxdepth: 2
:caption: Guide

installation
usage
layout
```

```{toctree}
:maxdepth: 2
:caption: Reference

api
changelog
```
