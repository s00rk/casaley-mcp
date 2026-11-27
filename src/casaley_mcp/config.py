"""Endpoints and user configuration (read from environment variables)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from platformdirs import user_cache_dir

from ._version import __version__

SITE_URL = "https://tusuper.casaley.com.mx"
API_URL = "https://serviciosapp.casaley.com.mx/rails/api"
FILES_URL = "https://serviciosapp.casaley.com.mx/rails"
SEARCH_URL = "https://serviciosapp2.casaley.com.mx/search"
FLYER_URL = "https://www.casaley.com.mx/clientes/ofertas-autoservicio/"
PUBLITAS_URL = "https://view.publitas.com"

DEFAULT_STORE = "1086"  # the site's own default store (Culiacán)
MAX_RPS = 4.0  # hard ceiling, even if the user asks for more
MIN_RPS = 0.1


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    store: str = DEFAULT_STORE
    rps: float = 1.0
    cache_dir: Path = field(default_factory=lambda: Path(user_cache_dir("casaley-mcp")))
    ttl_prices: float = 2 * 3600
    ttl_catalog: float = 24 * 3600
    ttl_stores: float = 7 * 24 * 3600
    ttl_flyer: float = 6 * 3600
    timeout: float = 20.0
    max_retries: int = 3
    user_agent: str = f"casaley-mcp/{__version__} (cliente MCP no oficial, solo lectura)"

    @classmethod
    def from_env(cls) -> Config:
        defaults = cls()
        cache_dir = os.environ.get("CASALEY_CACHE_DIR")
        return cls(
            store=os.environ.get("CASALEY_STORE", defaults.store).strip() or defaults.store,
            rps=max(MIN_RPS, min(_env_float("CASALEY_RPS", defaults.rps), MAX_RPS)),
            cache_dir=Path(cache_dir) if cache_dir else defaults.cache_dir,
            ttl_prices=_env_float("CASALEY_TTL_PRICES", defaults.ttl_prices),
            ttl_catalog=_env_float("CASALEY_TTL_CATALOG", defaults.ttl_catalog),
            user_agent=os.environ.get("CASALEY_USER_AGENT", defaults.user_agent),
        )
