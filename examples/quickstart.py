"""Quickstart: Portugal's registries of tourist accommodation (calls the server).

Run with ``uv run python examples/quickstart.py``. It sends four requests.
"""

from __future__ import annotations

from rnal import RnalClient


def main() -> None:
    """Print a few counts and records."""
    with RnalClient() as client:
        print(client.count({"Concelho": "Lisboa"}, start="2024", end="2024"))
        print(client.counts("Modalidade", {"NUTSII": "Algarve"}))
        print(client.counts("Categoria", {"TipologiaET": "Hotel"}, registry="et"))
        porto = client.units(
            {"Concelho": "Porto"},
            start="2025",
            fields=["NrRNAL", "DataRegisto", "Modalidade", "NrUtentes"],
        )
        print(porto.groupby(porto["DataRegisto"].dt.to_period("M")).size())


if __name__ == "__main__":
    main()
