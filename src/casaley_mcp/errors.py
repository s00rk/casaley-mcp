"""Exception hierarchy.

Messages are in Spanish on purpose: they are returned verbatim to the MCP client (the LLM) and to CLI users.
"""


class CasaLeyError(Exception):
    """Base class for every error raised by casaley-mcp."""


class InvalidInputError(CasaLeyError):
    """The caller passed an invalid argument (store id, zip code, ...)."""


class UpstreamHTTPError(CasaLeyError):
    """Casa Ley answered with an HTTP error, or the request failed at the network level (status 0)."""

    def __init__(self, status: int, url: str, detail: str = ""):
        # Pass every argument to Exception so that pickle/copy can rebuild the error (flake8-bugbear B042).
        super().__init__(status, url, detail)
        self.status = status
        self.url = url
        self.detail = detail

    def __str__(self) -> str:
        return f"HTTP {self.status} en {self.url}" + (f": {self.detail}" if self.detail else "")


class ChallengeBlockedError(CasaLeyError):
    """The server returned HTML instead of JSON (likely a Cloudflare challenge). Never retried nor bypassed."""


class SearchKeyUnavailableError(CasaLeyError):
    """The public search key could not be read from the site's JavaScript bundle."""


class SchemaChangedError(CasaLeyError):
    """A response does not have the expected shape: the upstream API probably changed."""
