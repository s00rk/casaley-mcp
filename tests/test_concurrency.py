"""Race conditions: the MCP SDK runs sync tools in worker threads and several server processes may share a cache."""

from __future__ import annotations

import itertools
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from casaley_mcp.cache import Cache
from casaley_mcp.config import SITE_URL
from casaley_mcp.http import RateLimiter
from casaley_mcp.shopping_list import estimate_shopping_list

from .conftest import load_json, load_text, search_response

WORKERS = 8


def _run_concurrently(fn, count: int = WORKERS) -> list:
    barrier = threading.Barrier(count)

    def task(_: int):
        barrier.wait()  # release every thread at the same instant
        return fn()

    with ThreadPoolExecutor(count) as pool:
        return list(pool.map(task, range(count)))


def test_identical_concurrent_searches_hit_the_network_once(client, router):
    results = _run_concurrently(lambda: client.search("leche"))
    assert all(len(r["products"]) == 5 for r in results)
    assert router["search"].call_count == 1
    assert sum(not r["from_cache"] for r in results) == 1


def test_concurrent_key_rotation_fetches_the_bundle_once(client, router):
    bundles = iter([load_text("bundle_synthetic_A.js"), load_text("bundle_synthetic_B.js")])
    lock = threading.Lock()

    def bundle(request):
        with lock:
            return httpx.Response(200, text=next(bundles))  # a third fetch would raise StopIteration

    bundle_route = router.get(f"{SITE_URL}/main.0123abcd.js").mock(side_effect=bundle)

    def respond(request):
        if request.headers["x-api-key"] != "fake-test-key-B":
            return httpx.Response(401, json=load_json("search_401.json"))
        return search_response(request)

    router["search"].mock(side_effect=respond)
    client.search_key.get()  # every thread starts with the soon-to-be-rejected key A
    queries = iter(["leche", "huevo", "manzana", "queso panela"] * 2)
    query_lock = threading.Lock()

    def one_search():
        with query_lock:
            query = next(queries)
        return client.search(query)

    results = _run_concurrently(one_search)
    assert all("products" in r for r in results)
    assert bundle_route.call_count == 2  # initial key A + one renewal to B, not one per thread


def test_request_tally_is_per_thread(client):
    counts = _run_concurrently(
        lambda: estimate_shopping_list(client, ["leche", "huevo"], "1086")["summary"]["requests"],
        count=4,
    )
    # Together they sent every request exactly once; each thread counted only its own.
    assert sum(counts) == client.requests_sent
    assert client.requests_sent == 4  # key (index + bundle) + 2 searches, thanks to single-flight
    assert max(counts) <= 4


def test_limiter_spaces_requests_across_threads():
    clock_lock = threading.Lock()
    now = [0.0]
    granted: list[float] = []

    def clock() -> float:
        with clock_lock:
            return now[0]

    def sleep(seconds: float) -> None:  # fake time: record the slot instead of waiting
        with clock_lock:
            granted.append(now[0] + seconds)

    limiter = RateLimiter(2.0, clock=clock, sleep=sleep)
    _run_concurrently(limiter.acquire)
    slots = sorted([0.0, *granted])
    assert len(slots) == WORKERS
    gaps = [b - a for a, b in itertools.pairwise(slots)]
    assert all(g == pytest.approx(0.5) for g in gaps)  # 2 rps -> one slot every 0.5 s, none shared


def test_two_processes_share_one_schedule(tmp_path):
    """Two limiters on the same cache file (as Claude Desktop + Claude Code would) never exceed the rate."""
    now = [100.0]
    waits: list[float] = []
    first = RateLimiter(1.0, clock=lambda: now[0], sleep=waits.append, slots=Cache(tmp_path))
    second = RateLimiter(1.0, clock=lambda: now[0], sleep=waits.append, slots=Cache(tmp_path))
    assert first.acquire() == 0.0
    assert second.acquire() == pytest.approx(1.0)
    assert first.acquire() == pytest.approx(2.0)


def test_stale_shared_slot_is_reset(tmp_path):
    cache = Cache(tmp_path)
    cache.reserve_slot("casaley", now=10_000.0, interval=1.0)  # e.g. the clock was ahead and moved back
    assert cache.reserve_slot("casaley", now=100.0, interval=1.0) == 100.0
