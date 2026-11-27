"""Reads the PUBLIC search key that the site itself ships in its JavaScript bundle.

The key is never written to the code or the repository: it is read from the bundle on first use, kept in the
user's local cache, and read again when the search answers 401/403.
"""

from __future__ import annotations

import re
import threading
import time

from .config import SITE_URL
from .errors import SearchKeyUnavailableError
from .http import HttpClient

BUNDLE_RE = re.compile(r'src="(main\.[0-9a-f]+\.js)"')
KEY_RE = re.compile(r'SEARCH_KEY\s*=\s*"([^"]+)"')
CACHE_KEY = "search_key"


def auth_headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}", "x-api-key": key}


class SearchKey:
    """Thread-safe holder of the search key. Concurrent renewals fetch the bundle only once."""

    def __init__(self, http: HttpClient, ttl: float):
        self._http = http
        self._ttl = ttl
        self._value: str | None = None
        self._lock = threading.Lock()

    def get(self) -> str:
        with self._lock:
            if self._value:
                return self._value
            entry = self._http.cache.get(CACHE_KEY)
            if entry and isinstance(entry.value, str) and time.time() - entry.saved_at < self._ttl:
                self._value = entry.value
                return self._value
            return self._fetch_locked()

    def renew(self, rejected: str | None = None) -> str:
        """Re-reads the key from the bundle.

        `rejected` is the key the caller just saw fail. If another thread already replaced it, the new key is
        returned without fetching the bundle again.
        """
        with self._lock:
            if rejected is not None and self._value and self._value != rejected:
                return self._value
            return self._fetch_locked()

    def _fetch_locked(self) -> str:
        self._value = None
        self._http.cache.delete(CACHE_KEY)
        index = self._http.get_text(f"{SITE_URL}/")
        match = BUNDLE_RE.search(index)
        if not match:
            raise SearchKeyUnavailableError("No encontré el bundle main.*.js en la página del sitio.")
        bundle = self._http.get_text(f"{SITE_URL}/{match.group(1)}")
        match = KEY_RE.search(bundle)
        if not match:
            raise SearchKeyUnavailableError("El bundle ya no contiene SEARCH_KEY: el sitio cambió.")
        self._value = match.group(1)
        self._http.cache.set(CACHE_KEY, self._value)
        return self._value
