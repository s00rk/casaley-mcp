"""Output models. Field names are English; values coming from Casa Ley stay as published (Spanish)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DISCLAIMER = (
    "Precios informativos de Tu Súper Casa Ley en línea; cambian sin aviso y dependen de la sucursal. "
    "API no oficial; casaley-mcp no está afiliado a Casa Ley."
)

Unit = Literal["g", "kg", "mL", "L", "pz", "m"]
UnitBasis = Literal["kg", "L", "pz", "m"]
PromotionKind = Literal["special_price", "percent_off", "combo"]


class NetContent(BaseModel):
    quantity: float
    unit: Unit


class UnitPrice(BaseModel):
    value: float
    per: UnitBasis


class Combo(BaseModel):
    quantity: int
    price: float
    price_per_unit: float


class Promotion(BaseModel):
    kind: PromotionKind
    description: str
    percent: float | None = None
    combo: Combo | None = None


class Product(BaseModel):
    ean: str
    name: str
    brand: str | None = None
    price: float | None = Field(None, description="Current price (the offer price when one applies)")
    regular_price: float | None = None
    on_sale: bool = False
    savings_pct: float | None = None
    promotions: list[Promotion] = Field(default_factory=list)
    sale_unit: str | None = Field(None, description="PZ, KG, PQ, MZ, LT...")
    sold_by_weight: bool = False
    grams_per_piece: float | None = None
    net_content: NetContent | None = None
    unit_price: UnitPrice | None = None
    department: str | None = None
    group: str | None = None
    category: str | None = None
    product_url: str
    image_url: str | None = None


class StoreRef(BaseModel):
    id: str
    name: str | None = None


class Meta(BaseModel):
    store: StoreRef
    fetched_at: str
    source: str
    from_cache: bool = False
    disclaimer: str = DISCLAIMER
