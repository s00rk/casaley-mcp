"""Offline tests: pytest-socket blocks every non-localhost socket and respx fakes the servers with fixtures."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from casaley_mcp import CasaLey, Config
from casaley_mcp.cache import Cache
from casaley_mcp.config import API_URL, FLYER_URL, SEARCH_URL, SITE_URL

FIXTURES = Path(__file__).parent / "fixtures"


def load_json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def load_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


# search query -> fixture file
SEARCH_FIXTURES = {
    "leche": "search_leche.json",
    "huevo": "search_huevo.json",
    "manzana": "search_manzana.json",
    "queso panela": "search_queso_panela.json",
    "7501020500080": "search_upc_1086.json",
}


def search_response(request: httpx.Request) -> httpx.Response:
    params = request.url.params
    if params.get("facets") == "register_no":
        return httpx.Response(200, json=load_json("search_facet_register_no.json"))
    if params.get("has_promo") == "true":
        return httpx.Response(200, json=load_json("search_promo.json"))
    name = SEARCH_FIXTURES.get(params.get("q", ""))
    return httpx.Response(200, json=load_json(name) if name else load_json("search_empty.json"))


def api_response(request: httpx.Request) -> httpx.Response:
    route = request.url.path.rsplit("/", 1)[-1]
    body = json.loads(request.content or b"{}")
    if route == "show_product":
        if body.get("upc") == "0000075062811":
            return httpx.Response(200, json=load_json("show_product_combo.json"))
        if body.get("upc") == "7501020500080":
            return httpx.Response(200, json=load_json("show_product.json"))
        return httpx.Response(200, json={"result": "false", "message": "No se ha encontrado el producto"})
    if route == "related_products":
        return httpx.Response(200, json=load_json("related_products.json"))
    if route == "main_menu_per_sucursal":
        return httpx.Response(200, json=load_json("main_menu_per_sucursal.json"))
    if route == "app_stores":
        fixture = "app_stores_hermosillo.json" if body.get("zip_code") == "83000" else "app_stores_fallback.json"
        return httpx.Response(200, json=load_json(fixture))
    return httpx.Response(404, json={"error": "not mocked"})


@pytest.fixture
def router() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as mock:
        html = {"content-type": "text/html"}
        mock.get(f"{SITE_URL}/", name="site_index").respond(
            200, text=load_text("site_index_synthetic.html"), headers=html
        )
        mock.get(f"{SITE_URL}/main.0123abcd.js", name="bundle").respond(200, text=load_text("bundle_synthetic_A.js"))
        mock.get(SEARCH_URL, name="search").mock(side_effect=search_response)
        mock.get(f"{SEARCH_URL}/suggested-products", name="suggested").respond(
            200, json=load_json("suggested_products.json")
        )
        mock.post(url__startswith=f"{API_URL}/", name="api").mock(side_effect=api_response)
        mock.get(FLYER_URL, name="flyer").respond(200, text=load_text("flyer_page_synthetic.html"), headers=html)
        mock.get(url__regex=r"https://view\.publitas\.com/casa-ley/[^/]+/spreads\.json", name="publitas").respond(
            200, json=load_json("publitas_spreads.json")
        )
        yield mock


@pytest.fixture
def sleeps() -> list[float]:
    """Every sleep the client asked for (tests never really sleep)."""
    return []


@pytest.fixture
def make_client(router: respx.MockRouter, sleeps: list[float]) -> Callable[..., CasaLey]:
    def _make(**overrides: Any) -> CasaLey:
        config = Config(rps=overrides.pop("rps", 1000.0), **overrides)
        return CasaLey(config, cache=Cache(None), sleep=sleeps.append)

    return _make


@pytest.fixture
def client(make_client: Callable[..., CasaLey]) -> CasaLey:
    return make_client()
