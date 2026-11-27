from casaley_mcp.normalize import parse_net_content
from casaley_mcp.shopping_list import estimate_shopping_list, score_match

TEN_ITEMS = [
    "leche",
    "huevo",
    "tortillas",
    "pechuga de pollo",
    "manzana",
    "arroz",
    "papel higienico",
    "detergente",
    "pan de caja",
    "queso panela",
]


def test_finds_what_exists_and_reports_the_rest(client):
    result = estimate_shopping_list(client, TEN_ITEMS, "1086")
    by_item = {item["requested"]: item for item in result["items"]}
    for name in ("leche", "huevo", "manzana", "queso panela"):
        item = by_item[name]
        assert item["status"] == "found", name
        assert item["match"]["name"].upper().startswith(name.split()[0].upper())
        assert item["confidence"] in {"high", "medium", "low"}
        assert item["match"]["price"] > 0
    # no fixture -> the search returns nothing -> not_found, never invented
    assert by_item["arroz"]["status"] == "not_found"
    assert "match" not in by_item["arroz"]
    assert result["summary"]["found"] == 4
    assert result["store"]["id"] == "1086"
    assert result["fetched_at"]


def test_cold_and_warm_cost(client):
    cold = estimate_shopping_list(client, TEN_ITEMS, "1086")["summary"]["requests"]
    warm = estimate_shopping_list(client, TEN_ITEMS, "1086")["summary"]["requests"]
    assert cold <= 15  # 2 (key) + 10 searches + 2 synonyms of "pan de caja"
    assert warm == 0


def test_apple_prefers_fruit_over_soda():
    fruit = {
        "name": "MANZANA GALA 1 KG",
        "net_content": {"quantity": 1, "unit": "kg"},
        "sold_by_weight": True,
    }
    soda = {
        "name": "REFRESCO MANZANA MANZANITA SOL 355 ML",
        "net_content": None,
        "sold_by_weight": False,
    }
    assert score_match("manzana", fruit, None)[0] > score_match("manzana", soda, None)[0]


def test_requested_size_adds_points():
    one_liter = {"name": "LECHE ENTERA LALA 1 LT", "net_content": {"quantity": 1, "unit": "L"}}
    gallon = {"name": "LECHE ENTERA LALA 3.78 LT", "net_content": {"quantity": 3.78, "unit": "L"}}
    wanted = parse_net_content("leche 1 lt")
    assert score_match("leche 1 lt", one_liter, wanted)[0] > score_match("leche 1 lt", gallon, wanted)[0]
