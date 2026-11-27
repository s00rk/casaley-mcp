import httpx
import pytest

from casaley_mcp import InvalidInputError, SchemaChangedError
from casaley_mcp.flyer import infer_validity

from .conftest import load_json


def test_search_returns_meta_and_products(client, router):
    result = client.search("leche", "1086", limit=5)
    assert result["store"] == {"id": "1086", "name": "Culiacán"}
    assert result["fetched_at"]
    assert result["source"] == "serviciosapp2/search"
    assert len(result["products"]) == 5
    assert result["total"] == 1982
    request = router["search"].calls.last.request
    assert request.headers["authorization"] == "Bearer fake-test-key-A"
    assert "sort" not in request.url.params  # relevance, not the site's title:asc
    assert "client_id" not in request.url.params  # no telemetry


def test_cache_avoids_requests(client):
    client.search("leche")
    before = client.requests_sent
    result = client.search("leche")
    assert client.requests_sent == before
    assert result["from_cache"] is True


def test_invalid_store_is_rejected(client):
    with pytest.raises(InvalidInputError):
        client.search("leche", "culiacan")


def test_product_detail_by_ean(client):
    result = client.product_detail("7501020500080", "1086")
    assert (result["product"]["price"], result["product"]["regular_price"]) == (88, 106.9)


def test_unknown_product_is_not_found(client):
    result = client.product_detail("0000000000001", "1086")
    assert result["product"] is None
    assert result["status"] == "not_found"


def test_related_and_suggested(client):
    result = client.related_products("7501020500080", "1086")
    assert (len(result["related"]), len(result["suggested"])) == (3, 2)


def test_offers_sorted_and_filtered(client):
    result = client.offers("1086")
    savings = [p["savings_pct"] or 0 for p in result["products"]]
    assert savings == sorted(savings, reverse=True)
    assert all(p["on_sale"] for p in result["products"])
    combos = client.offers("1086", kind="combo")
    assert combos["products"]
    assert all(any(pr["kind"] == "combo" for pr in p["promotions"]) for p in combos["products"])


def test_departments_include_search_filters(client):
    result = client.departments("1086")
    produce = next(d for d in result["departments"] if d["name"] == "FRUTAS Y VERDURAS")
    onions = next(c for c in produce["children"] if c["name"] == "CEBOLLAS")
    assert onions["filters"] == {"department": "FYV", "group_code": "017", "category_code": "13"}


def test_stores_and_zip_code(client):
    result = client.stores(zip_code="83000")
    assert len(result["stores"]) >= 14
    resolution = result["zip_code_resolution"]
    assert resolution["store"]["id"] == "1093"
    assert resolution["is_fallback"] is False


def test_zip_code_without_coverage_is_flagged_as_fallback(client):
    result = client.resolve_zip_code("63000")
    assert result["store"]["id"] == "1086"
    assert result["is_fallback"] is True
    assert "warning" in result


def test_invalid_zip_code(client):
    with pytest.raises(InvalidInputError):
        client.resolve_zip_code("123")


def test_flyer_urls_and_validity(client):
    flyer = client.flyer("ciudad uno")["flyers"][0]
    assert flyer["viewers"][0]["pages"][0].startswith("https://view.publitas.com/")
    special = flyer["specials"][0]
    assert special["url"].endswith("-scaled.jpg")
    assert special["inferred_validity"]["date"].endswith("-11-26")


def test_flyer_unknown_city(client):
    result = client.flyer("Narnia")
    assert result["status"] == "not_found"
    assert "Ciudad Uno" in result["available_cities"]


def test_search_without_hits_is_a_schema_error(client, router):
    router["search"].respond(200, json={"unexpected": True})
    with pytest.raises(SchemaChangedError):
        client.search("algo raro")


def test_offers_by_kind_keeps_paging(client, router):
    """With `kind`, more pages are requested while there are not enough matches."""
    base = load_json("search_promo.json")
    without_combo = [h for h in base["hits"] if not h.get("productscombo")]
    with_combo = [h for h in base["hits"] if h.get("productscombo")]
    offsets: list[int] = []

    def respond(request):
        offset = int(request.url.params.get("offset", 0))
        offsets.append(offset)
        hits = without_combo if offset == 0 else with_combo
        return httpx.Response(200, json={**base, "estimatedTotalHits": 500, "hits": hits})

    router["search"].mock(side_effect=respond)
    client.offers("1086", kind="percent_off", limit=50)
    assert offsets[:2] == [0, 100]
    assert len(offsets) > 2
    combos = client.offers("1086", kind="combo", limit=1)
    assert combos["products"]
    assert "combo_note" in combos


@pytest.mark.parametrize(
    ("filename", "key", "expected"),
    [
        ("ESP-FYV-CLN-26-NOV-scaled.jpg", "date", "2026-11-26"),
        ("ESP-FYV-MEXICALI-27-30-scaled.jpg", "text", "27-30"),
        ("PLANA-ESPECIALIDADES-AL-3-DE-DICIEMBRE-2026-sonora.jpg", "date", "2026-12-03"),
        ("HERMOSILLO-26NOV-scaled.jpg", "date", "2026-11-26"),
    ],
)
def test_infer_validity(filename, key, expected):
    url = "https://www.casaley.com.mx/wp-content/uploads/2026/02/" + filename
    assert infer_validity(url, 2026)[key] == expected


def test_search_pagination_block(client):
    first = client.search("leche", limit=5)
    assert first["pagination"] == {"page": 1, "limit": 5, "total_pages": 200, "has_more": True, "next_page": 2}
    assert "1000" in first["note"]  # 1982 results, only 1000 reachable: suggests narrowing with filters
    last = client.search("leche", limit=5, page=200)
    assert last["pagination"]["has_more"] is False
    assert last["pagination"]["next_page"] is None


def test_search_without_results_has_no_pages(client):
    result = client.search("nada que exista")
    assert result["pagination"]["total_pages"] == 0
    assert result["pagination"]["has_more"] is False
    assert "note" not in result
