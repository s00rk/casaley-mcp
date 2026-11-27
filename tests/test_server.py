import asyncio
import json
import subprocess
import sys
from pathlib import Path

from casaley_mcp import server

TOOLS = {
    "search_products",
    "get_product",
    "related_products",
    "list_offers",
    "list_departments",
    "list_stores",
    "estimate_shopping_list",
    "current_flyer",
}


def test_tools_are_registered_and_read_only():
    tools = asyncio.run(server.mcp.list_tools())
    assert {t.name for t in tools} == TOOLS
    assert all(t.annotations.read_only_hint and not t.annotations.destructive_hint for t in tools)
    assert all(t.description for t in tools)


def test_call_through_mcp(client, monkeypatch):
    monkeypatch.setattr(server, "_client", client)
    result = asyncio.run(server.mcp.call_tool("get_product", {"ean": "7501020500080", "store": "1086"}))
    data = getattr(result, "structured_content", None) or json.loads(result.content[0].text)
    if isinstance(data.get("result"), dict):
        data = data["result"]
    assert data["product"]["price"] == 88
    assert {"store", "fetched_at", "source"} <= data.keys()


def test_concurrent_tool_calls_share_one_client(client, monkeypatch):
    monkeypatch.setattr(server, "_client", client)

    async def many():
        calls = [server.mcp.call_tool("search_products", {"query": "leche"}) for _ in range(6)]
        return await asyncio.gather(*calls)

    assert len(asyncio.run(many())) == 6


def test_errors_are_returned_readable(client, monkeypatch):
    monkeypatch.setattr(server, "_client", client)
    result = server.search_products("leche", store="not-a-number")
    assert result["error"] == "InvalidInputError"


def test_secret_scan_has_no_findings():
    root = Path(__file__).resolve().parent.parent
    scan = subprocess.run(
        [sys.executable, str(root / "scripts" / "scan_secrets.py")],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert scan.returncode == 0, scan.stdout


def test_browse_a_category_with_department_filters(client, router, monkeypatch):
    """The `filters` of a `list_departments` node can be passed straight to `search_products`."""
    monkeypatch.setattr(server, "_client", client)
    node = client.departments("1086")["departments"]
    onions = next(c for d in node if d["name"] == "FRUTAS Y VERDURAS" for c in d["children"] if c["name"] == "CEBOLLAS")
    result = server.search_products(store="1086", page=2, **onions["filters"])
    assert "pagination" in result
    params = router["search"].calls.last.request.url.params
    assert (params["q"], params["department"], params["group_code"], params["category_code"]) == (
        "",
        "FYV",
        "017",
        "13",
    )
    assert params["offset"] == "20"
