"""estimate_shopping_list: best match per item with a confidence level. Items not found are reported, never guessed."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal

from .client import CasaLey, now_iso
from .errors import CasaLeyError
from .models import NetContent
from .normalize import parse_net_content, strip_accents

# Common Spanish names that the index resolves poorly -> variants to try, in order.
SYNONYMS: dict[str, list[str]] = {
    "pan de caja": ["pan blanco", "pan de caja", "pan integral"],
    "pan bimbo": ["pan blanco bimbo"],
    "papel de bano": ["papel higienico"],
    "jitomate": ["jitomate", "tomate"],
    "refresco de cola": ["refresco cola"],
    "huevos": ["huevo"],
}
STOP_WORDS = {"de", "del", "la", "el", "los", "las", "en", "con", "para", "y", "a", "al", "por"}
# Words that usually signal a "non-basic" variant when the user did not ask for it.
MODIFIERS = {
    "evaporada",
    "condensada",
    "saborizada",
    "sabor",
    "light",
    "organico",
    "organica",
    "infantil",
    "mini",
    "snack",
    "rellena",
    "rellenas",
    "deshidratada",
    "cereal",
}
NOT_FOUND_THRESHOLD = 0.55
GOOD_ENOUGH_SCORE = 0.85
TIE_MARGIN = 0.05
CANDIDATES_PER_QUERY = 20

Confidence = Literal["high", "medium", "low"]
_QUANTITY_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(kg|kgs|gr|grs|g|lt|lts|l|ml|pz|pza|pzas|piezas|litros?|kilos?)\b",
    re.IGNORECASE,
)


@dataclass
class _Candidate:
    score: float
    product: dict[str, Any]
    reason: str


@dataclass
class _Best:
    candidate: _Candidate
    alternatives: list[dict[str, Any]]
    query: str


def _tokens(text: str) -> list[str]:
    text = re.sub(r"[^a-z0-9ñ.]+", " ", strip_accents(text).lower())
    return [w for w in text.split() if w and w not in STOP_WORDS]


def _stem(word: str) -> str:
    for suffix in ("es", "s"):
        if len(word) > 4 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _is_number(word: str) -> bool:
    return word.replace(".", "").isdigit()


def _strip_quantity(text: str) -> str:
    return _QUANTITY_RE.sub(" ", strip_accents(text)).strip()


def _unit_family(unit: str) -> str:
    return {"g": "mass", "kg": "mass", "mL": "volume", "L": "volume", "pz": "piece", "m": "length"}[unit]


def _base_quantity(content: NetContent) -> float:
    return content.quantity / 1000 if content.unit in ("g", "mL") else content.quantity


def score_match(query: str, product: dict[str, Any], wanted: NetContent | None) -> tuple[float, str]:
    """Scores how well `product` answers `query`, in [0, 1], with a short Spanish explanation."""
    terms = [_stem(w) for w in _tokens(_strip_quantity(query)) if not _is_number(w)]
    title = [_stem(w) for w in _tokens(product["name"])]
    if not terms:
        return 0.0, "consulta vacía"
    present = sum(1 for w in terms if w in title)
    coverage = present / len(terms)
    words = [w for w in title if len(w) > 2 and not _is_number(w)]
    starts_with = 1.0 if words and words[0] == terms[0] else 0.0
    extra = [w for w in words if w not in terms]
    modifier_penalty = 0.12 if any(w in MODIFIERS for w in extra) else 0.0
    length_penalty = min(0.1, 0.02 * max(0, len(extra) - 2))
    score = 0.6 * coverage + 0.3 * starts_with + 0.1 - modifier_penalty - length_penalty
    reasons = [f"{present}/{len(terms)} términos"]
    if wanted:
        content = product.get("net_content")
        if content and _unit_family(content["unit"]) == _unit_family(wanted.unit):
            ratio = _base_quantity(NetContent(**content)) / max(_base_quantity(wanted), 1e-9)
            if 0.85 <= ratio <= 1.15:
                score += 0.15
                reasons.append("contenido coincide")
            else:
                score -= 0.1
                reasons.append("contenido distinto")
        elif product.get("sold_by_weight") and _unit_family(wanted.unit) == "mass":
            score += 0.1
            reasons.append("se vende por kilo")
    if not starts_with:
        reasons.append("el nombre empieza distinto")
    if modifier_penalty:
        reasons.append("variante no básica")
    return round(max(0.0, min(score, 1.0)), 3), ", ".join(reasons)


def _confidence(score: float, full_coverage: bool) -> Confidence:
    if score >= GOOD_ENOUGH_SCORE and full_coverage:
        return "high"
    if score >= 0.7:
        return "medium"
    return "low"


def _unit_basis(product: dict[str, Any]) -> str:
    return (product.get("unit_price") or {}).get("per") or "?"


def _unit_price_value(product: dict[str, Any]) -> float:
    unit_price = product.get("unit_price") or {}
    return unit_price.get("value") or product.get("price") or float("inf")


def _pick(candidates: list[_Candidate]) -> tuple[_Candidate, list[dict[str, Any]]]:
    """Among near-ties (within TIE_MARGIN) picks the lowest unit price, comparing only within the most common
    unit basis (kg, L or pz): comparing $/pz against $/kg makes no sense."""
    top = max(c.score for c in candidates)
    tied = [c for c in candidates if c.score >= top - TIE_MARGIN]
    common_basis = Counter(_unit_basis(c.product) for c in tied).most_common(1)[0][0]
    tied = [c for c in tied if _unit_basis(c.product) == common_basis] or tied
    tied.sort(key=lambda c: (-round(c.score, 1), _unit_price_value(c.product)))
    chosen = tied[0]
    ranked = sorted(candidates, key=lambda c: -c.score)
    alternatives = [c.product for c in ranked if c.product["ean"] != chosen.product["ean"]][:2]
    return chosen, alternatives


def _parse_item(item: str | dict[str, Any]) -> tuple[str, float, NetContent | None]:
    if isinstance(item, str):
        return item, 1.0, parse_net_content(item)
    text = str(item.get("text", ""))
    quantity = float(item.get("quantity") or 1)
    wanted = parse_net_content(text)
    if item.get("size") and item.get("unit"):
        wanted = parse_net_content(f"{item['size']} {item['unit']}") or wanted
    return text, quantity, wanted


def estimate_shopping_list(
    client: CasaLey, items: list[str | dict[str, Any]], store: str | None = None
) -> dict[str, Any]:
    store_id = client.resolve_store(store)
    rows: list[dict[str, Any]] = []
    total = 0.0
    with client.http.tally() as tally:
        for item in items:
            text, quantity, wanted = _parse_item(item)
            base = _strip_quantity(text).lower().strip()
            queries = SYNONYMS.get(strip_accents(base), [base]) if base else []
            best: _Best | None = None
            error: str | None = None
            for query in queries:
                try:
                    result = client.search(query, store_id, limit=CANDIDATES_PER_QUERY)
                except CasaLeyError as exc:  # one failing item does not bring down the whole list
                    error = str(exc)
                    break
                candidates = []
                for product in result["products"]:
                    if product.get("price") is None:
                        continue
                    score, reason = score_match(query, product, wanted)
                    candidates.append(_Candidate(score=score, product=product, reason=reason))
                if not candidates:
                    continue
                chosen, alternatives = _pick(candidates)
                if best is None or chosen.score > best.candidate.score:
                    best = _Best(chosen, alternatives, query)
                if chosen.score >= GOOD_ENOUGH_SCORE:
                    break
            row: dict[str, Any] = {"requested": text, "quantity": quantity, "fetched_at": now_iso()}
            if error:
                row.update(status="not_found", confidence=None, reason=f"error al consultar: {error}")
            elif best is None or best.candidate.score < NOT_FOUND_THRESHOLD:
                closest = f" (la más cercana: {best.candidate.product['name']})" if best else ""
                row.update(
                    status="not_found",
                    confidence=None,
                    reason="sin coincidencia suficiente" + closest,
                )
            else:
                product = best.candidate.product
                terms = [_stem(w) for w in _tokens(best.query) if not _is_number(w)]
                title = [_stem(w) for w in _tokens(product["name"])]
                subtotal = round((product["price"] or 0) * quantity, 2)
                total += subtotal
                row.update(
                    status="found",
                    confidence=_confidence(best.candidate.score, all(w in title for w in terms)),
                    score=best.candidate.score,
                    reason=best.candidate.reason,
                    query_used=best.query,
                    match=product,
                    subtotal=subtotal,
                    alternatives=best.alternatives,
                )
            rows.append(row)
    found = [r for r in rows if r["status"] == "found"]
    return {
        **client.meta(store_id, "serviciosapp2/search"),
        "items": rows,
        "summary": {
            "found": len(found),
            "not_found": [r["requested"] for r in rows if r["status"] == "not_found"],
            "estimated_total": round(total, 2),
            "note": "El total solo suma los artículos encontrados (precio × cantidad). "
            "Los productos por kilo usan el precio por kg.",
            "requests": tally.count,
        },
    }
