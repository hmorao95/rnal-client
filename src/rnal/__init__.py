"""A typed Python wrapper for Portugal's registries of tourist accommodation.

The Registo Nacional de Alojamento Local (RNAL) and the tourist
establishments of the RNET, published by Turismo de Portugal.
"""

from __future__ import annotations

# Re-export the public surface so callers can do `from rnal import RnalClient`
# without reaching into the submodules.
from rnal.client import PAGE_SIZE, RATE_LIMIT, ROOT, RnalClient
from rnal.exceptions import BlockedError, QueryError, RnalError, RnalHTTPError
from rnal.registries import REGISTRIES, Registry, RegistryName

# Keep in sync with [project.version] in pyproject.toml and CITATION.cff.
__version__ = "0.1.0"

# __all__ defines the supported API and what `from rnal import *` exposes.
__all__ = [
    "PAGE_SIZE",
    "RATE_LIMIT",
    "REGISTRIES",
    "ROOT",
    "BlockedError",
    "QueryError",
    "Registry",
    "RegistryName",
    "RnalClient",
    "RnalError",
    "RnalHTTPError",
    "__version__",
]
