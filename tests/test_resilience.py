"""Simulated 429, persistent errors, challenges, ETag revalidation and key rotation."""

import httpx
import pytest

from casaley_mcp import ChallengeBlockedError, UpstreamHTTPError
from casaley_mcp.config import SITE_URL
from casaley_mcp.http import RateLimiter
from casaley_mcp.shopping_list import estimate_shopping_list

from .conftest import load_json, load_text, search_response

CHALLENGE_URL = "https://serviciosapp.casaley.com.mx/rails/challenge"


def test_429_waits_and_retries(client, router, sleeps):
    responses = iter(
        [
            httpx.Response(429, headers={"retry-after": "3"}),
            httpx.Response(429),
            httpx.Response(200, json=load_json("search_leche.json")),
        ]
    )
    router["search"].mock(side_effect=lambda request: next(responses))
    result = client.search("leche")
    assert len(result["products"]) == 5
    assert 3 in sleeps  # honored Retry-After
    assert client.http.rate_limiter.rps == client.config.rps / 2  # slowed down after the 429


def test_persistent_error_does_not_cascade(client, router):
    """An item that always fails with 503 is reported as not_found; the rest of the list resolves."""

    def respond(request):
        if request.url.params.get("q") == "huevo":
            return httpx.Response(503)
        return search_response(request)

    router["search"].mock(side_effect=respond)
    result = estimate_shopping_list(client, ["leche", "huevo", "queso panela"], "1086")
    status = {item["requested"]: item["status"] for item in result["items"]}
    assert status == {"leche": "found", "huevo": "not_found", "queso panela": "found"}
    assert "503" in next(i for i in result["items"] if i["requested"] == "huevo")["reason"]


def test_retries_are_bounded(client, router):
    route = router["search"].respond(503)
    with pytest.raises(UpstreamHTTPError):
        client.search("leche")
    assert route.call_count == client.config.max_retries + 1


def test_html_challenge_is_not_retried(client, router):
    route = router.post(CHALLENGE_URL).respond(
        403, text="<html>Just a moment...</html>", headers={"content-type": "text/html"}
    )
    with pytest.raises(ChallengeBlockedError):
        client.http.get_json("POST", CHALLENGE_URL, body={"upc": "1"})
    assert route.call_count == 1


def test_challenge_pauses_following_requests(client, router):
    route = router.post(CHALLENGE_URL).respond(
        403, text="<html>Just a moment...</html>", headers={"content-type": "text/html"}
    )
    with pytest.raises(ChallengeBlockedError):
        client.http.get_json("POST", CHALLENGE_URL, body={})
    before = client.requests_sent
    with pytest.raises(ChallengeBlockedError):
        client.search("leche")  # paused: not even sent
    assert client.requests_sent == before
    assert route.call_count == 1


def test_etag_revalidates_with_304(client, router):
    seen_etags: list[str | None] = []

    def respond(request):
        seen_etags.append(request.headers.get("if-none-match"))
        if request.headers.get("if-none-match") == 'W/"abc"':
            return httpx.Response(304)
        return httpx.Response(200, json=load_json("search_leche.json"), headers={"etag": 'W/"abc"'})

    router["search"].mock(side_effect=respond)
    params = {"q": "leche", "register_no": "1086"}
    client._raw_search(params, ttl=0)
    data, from_cache = client._raw_search(params, ttl=0)  # expired -> revalidates
    assert seen_etags == [None, 'W/"abc"']
    assert from_cache is True
    assert data["hits"]


def test_rotated_key_is_fetched_again(client, router):
    bundles = iter([load_text("bundle_synthetic_A.js"), load_text("bundle_synthetic_B.js")])
    router.get(f"{SITE_URL}/main.0123abcd.js").mock(side_effect=lambda request: httpx.Response(200, text=next(bundles)))

    def respond(request):
        if request.headers["x-api-key"] != "fake-test-key-B":
            return httpx.Response(401, json=load_json("search_401.json"))
        return search_response(request)

    router["search"].mock(side_effect=respond)
    assert len(client.search("leche")["products"]) == 5
    assert client.search_key.get() == "fake-test-key-B"


def test_default_rate_is_one_per_second():
    """Fake clock: the limiter waits ~1 s between requests, without busy-waiting."""
    now = [0.0]
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    limiter = RateLimiter(1.0, clock=lambda: now[0], sleep=sleep)
    for _ in range(3):
        limiter.acquire()
    assert now[0] == pytest.approx(2.0)  # 3 requests at 1/s = 2 s of waiting
    assert len(sleeps) == 2


def test_combo_detail_survives_show_product_failure(client, router):
    hits = load_json("search_promo.json")["hits"]
    combo = next(h for h in hits if h.get("productscombo"))
    router["search"].respond(200, json={**load_json("search_promo.json"), "hits": [combo]})
    router["api"].mock(return_value=httpx.Response(503))
    result = client.product_detail(combo["upc"], "1086")
    promotion = next(p for p in result["product"]["promotions"] if p["kind"] == "combo")
    assert promotion["description"] == "2 x $110.00"


def test_upstream_error_survives_pickle():
    import pickle

    error = pickle.loads(pickle.dumps(UpstreamHTTPError(503, "https://x.invalid/a", "caído")))
    assert (error.status, error.url, error.detail) == (503, "https://x.invalid/a", "caído")
    assert str(error) == "HTTP 503 en https://x.invalid/a: caído"
