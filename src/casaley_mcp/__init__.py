"""casaley-mcp: unofficial, read-only MCP server and client for Tu Súper Casa Ley."""

from ._version import __version__
from .client import CasaLey
from .config import Config
from .errors import (
    CasaLeyError,
    ChallengeBlockedError,
    InvalidInputError,
    SchemaChangedError,
    SearchKeyUnavailableError,
    UpstreamHTTPError,
)

__all__ = [
    "CasaLey",
    "CasaLeyError",
    "ChallengeBlockedError",
    "Config",
    "InvalidInputError",
    "SchemaChangedError",
    "SearchKeyUnavailableError",
    "UpstreamHTTPError",
    "__version__",
]
