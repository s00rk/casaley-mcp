import pytest

from casaley_mcp.normalize import (
    image_url,
    parse_net_content,
    product_from_detail,
    product_from_search_hit,
)

from .conftest import load_json


@pytest.mark.parametrize(
    ("text", "quantity", "unit"),
    [
        ("LECHE PREMIUM LALA  3.78 LT", 3.78, "L"),
        ("QUESO PANELA CANASTA SELLO DE ORO 1000 GR", 1000, "g"),
        ("HUEVO BLANCO BACHOCO 18 PZ", 18, "pz"),
        ("LECHE EVAPORADA DESLACTOSADA CLAVEL 360 ML", 360, "mL"),
        ("MANZANA GALA 1 KG", 1, "kg"),
    ],
)
def test_parse_net_content(text, quantity, unit):
    content = parse_net_content(text)
    assert content is not None
    assert (content.quantity, content.unit) == (quantity, unit)


def test_parse_net_content_without_unit():
    assert parse_net_content("ARNESS PARA PERRO") is None


def test_offer_price_and_unit_price_from_search_hit():
    hit = next(h for h in load_json("search_leche.json")["hits"] if h["upc"] == "7501020500080")
    product = product_from_search_hit(hit)
    assert (product.price, product.regular_price, product.on_sale) == (88, 106.9, True)
    assert product.savings_pct == 17.7
    assert product.promotions[0].kind == "special_price"
    assert product.unit_price is not None
    assert product.unit_price.per == "L"
    assert product.unit_price.value == pytest.approx(23.28, abs=0.01)
    assert product.image_url is not None
    assert product.image_url.endswith("/Images/07501020500080/07501020500080.1.jpg")


def test_percent_combo_and_by_weight_promotions():
    products = [product_from_search_hit(h) for h in load_json("search_promo.json")["hits"]]
    kinds = {promo.kind for p in products for promo in p.promotions}
    assert {"special_price", "percent_off", "combo"} <= kinds
    with_combo = next(p for p in products if any(promo.kind == "combo" for promo in p.promotions))
    combo = next(promo for promo in with_combo.promotions if promo.kind == "combo").combo
    assert combo is not None
    assert (combo.quantity, combo.price, combo.price_per_unit) == (2, 110.0, 55.0)
    by_weight = next(p for p in products if p.sold_by_weight)
    assert by_weight.unit_price is not None
    assert by_weight.unit_price.per == "kg"
    assert by_weight.unit_price.value == by_weight.price


def test_detail_combo_uses_site_description():
    product = product_from_detail(load_json("show_product_combo.json")["product"][0])
    combo = next(promo for promo in product.promotions if promo.kind == "combo")
    assert combo.description == "2 X 110.00"
    assert (product.price, product.regular_price) == (59.9, 77.5)


def test_image_url_pads_ean_to_14_digits():
    assert image_url("0000075062811").endswith("/Images/00000075062811/00000075062811.1.jpg")
