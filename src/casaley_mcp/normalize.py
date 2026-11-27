"""Product normalization: net content, unit price and promotions."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from .config import FILES_URL, SITE_URL
from .models import Combo, NetContent, Product, Promotion, Unit, UnitPrice

_UNIT_ALIASES: dict[str, Unit] = {
    "KG": "kg",
    "KGS": "kg",
    "KILO": "kg",
    "KILOS": "kg",
    "GR": "g",
    "GRS": "g",
    "G": "g",
    "GRAMOS": "g",
    "LT": "L",
    "LTS": "L",
    "L": "L",
    "LITRO": "L",
    "LITROS": "L",
    "ML": "mL",
    "MLS": "mL",
    "PZ": "pz",
    "PZA": "pz",
    "PZAS": "pz",
    "PZS": "pz",
    "PIEZAS": "pz",
    "M": "m",
    "MT": "m",
    "MTS": "m",
}
_CONTENT_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(" + "|".join(sorted(_UNIT_ALIASES, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)
_COMBO_QUANTITY_RE = re.compile(r'cantidad="(\d+)"')
_PRICE_EPSILON = 0.004


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def clean_text(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_net_content(text: str | None) -> NetContent | None:
    """Takes the LAST quantity + unit in the text ('LECHE ... 3.78 LT' -> 3.78 L)."""
    if not text:
        return None
    matches = list(_CONTENT_RE.finditer(strip_accents(text)))
    if not matches:
        return None
    last = matches[-1]
    quantity = float(last.group(1).replace(",", "."))
    if quantity <= 0:
        return None
    return NetContent(quantity=quantity, unit=_UNIT_ALIASES[last.group(2).upper()])


def unit_price(price: float | None, content: NetContent | None, sold_by_weight: bool) -> UnitPrice | None:
    if price is None:
        return None
    if sold_by_weight:
        return UnitPrice(value=round(price, 2), per="kg")
    if not content:
        return None
    quantity, unit = content.quantity, content.unit
    if unit == "g":
        return UnitPrice(value=round(price / (quantity / 1000), 2), per="kg")
    if unit == "kg":
        return UnitPrice(value=round(price / quantity, 2), per="kg")
    if unit == "mL":
        return UnitPrice(value=round(price / (quantity / 1000), 2), per="L")
    if unit == "L":
        return UnitPrice(value=round(price / quantity, 2), per="L")
    if unit == "m":
        return UnitPrice(value=round(price / quantity, 2), per="m")
    return UnitPrice(value=round(price / quantity, 2), per="pz")


def _combo(products_combo: Any, combo_price: Any) -> Combo | None:
    if not products_combo:
        return None
    quantities = [int(q) for q in _COMBO_QUANTITY_RE.findall(str(products_combo))]
    price = _to_float(combo_price)
    if not quantities or not price or price <= 0:
        return None
    total = sum(quantities) if len(quantities) > 1 else quantities[0]
    return Combo(quantity=total, price=price, price_per_unit=round(price / total, 2))


def _promotions(
    price: float | None,
    regular: float | None,
    discount: Any,
    combo: Combo | None,
    flagged_on_sale: bool,
) -> list[Promotion]:
    promotions: list[Promotion] = []
    percent = _to_float(discount)
    if percent and percent > 0:
        promotions.append(Promotion(kind="percent_off", percent=percent, description=f"{percent:g}% de descuento"))
    elif price is not None and regular and price < regular - _PRICE_EPSILON:
        promotions.append(Promotion(kind="special_price", description=f"De ${regular:,.2f} a ${price:,.2f}"))
    elif flagged_on_sale and not combo and price is not None:
        promotions.append(Promotion(kind="special_price", description="Marcado en oferta"))
    if combo:
        promotions.append(Promotion(kind="combo", combo=combo, description=f"{combo.quantity} x ${combo.price:,.2f}"))
    return promotions


def _savings_pct(price: float | None, regular: float | None) -> float | None:
    if price and regular and regular > price:
        return round((regular - price) / regular * 100, 1)
    return None


def image_url(ean: str) -> str:
    padded = ean.zfill(14)
    return f"{FILES_URL}/Images/{padded}/{padded}.1.jpg"


def product_from_search_hit(hit: dict[str, Any]) -> Product:
    """Normalizes a hit from serviciosapp2/search."""
    ean = str(hit.get("upc") or hit.get("barcode") or hit.get("source_id") or "").strip()
    name = clean_text(hit.get("title") or hit.get("artdesc"))
    price = _to_float(hit.get("price"))
    regular = _to_float(hit.get("regular_price")) or _to_float(hit.get("normal_price"))
    sale_unit = (hit.get("unit") or hit.get("unitmeasure") or "").strip() or None
    by_weight = sale_unit == "KG"
    combo = _combo(hit.get("productscombo"), hit.get("promocombo"))
    promotions = _promotions(price, regular, hit.get("discount_percent"), combo, bool(hit.get("has_promo")))
    content = parse_net_content(name)
    return Product(
        ean=ean,
        name=name,
        brand=clean_text(hit.get("brand") or hit.get("Brand")) or None,
        price=price,
        regular_price=regular,
        on_sale=bool(hit.get("has_promo")) or bool(promotions),
        savings_pct=_savings_pct(price, regular),
        promotions=promotions,
        sale_unit=sale_unit,
        sold_by_weight=by_weight,
        grams_per_piece=_to_float(hit.get("GRAMS")) if by_weight else None,
        net_content=content,
        unit_price=unit_price(price, content, by_weight),
        department=hit.get("department") or None,
        group=clean_text(hit.get("group")) or None,
        category=clean_text(hit.get("category")) or None,
        product_url=f"{SITE_URL}/productDetail/{ean}",
        image_url=image_url(ean) if ean else None,
    )


def product_from_detail(item: dict[str, Any]) -> Product:
    """Normalizes a product from show_product / related_products / featured_products."""
    ean = str(item.get("upc") or "").strip()
    name = clean_text(item.get("artdesc"))
    regular = _to_float(item.get("normal_price"))
    special = _to_float(item.get("special_price"))
    price = special if special and special > 0 else regular
    sale_unit = (item.get("unitmeasure") or "").strip() or None
    by_weight = sale_unit == "KG"
    combo = _combo(item.get("productscombo"), item.get("promocombo"))
    promotions = _promotions(price, regular, None, combo, flagged_on_sale=False)
    if combo and item.get("DescriptionCombo"):
        promotions[-1].description = clean_text(item.get("DescriptionCombo"))
    content = parse_net_content(name) or parse_net_content(item.get("artconpie"))
    return Product(
        ean=ean,
        name=name,
        brand=clean_text(item.get("Brand")) or None,
        price=price,
        regular_price=regular,
        on_sale=bool(promotions),
        savings_pct=_savings_pct(price, regular),
        promotions=promotions,
        sale_unit=sale_unit,
        sold_by_weight=by_weight,
        grams_per_piece=_to_float(item.get("GRAMS")) if by_weight else None,
        net_content=content,
        unit_price=unit_price(price, content, by_weight),
        department=(item.get("DEPARTAMENTO") or "").strip() or None,
        group=clean_text(item.get("grupodesc")) or None,
        category=clean_text(item.get("catdesc")) or None,
        product_url=f"{SITE_URL}/productDetail/{ean}",
        image_url=image_url(ean) if ean else None,
    )
