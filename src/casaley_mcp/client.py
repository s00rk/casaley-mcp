"""High-level, read-only and anonymous client for Tu Súper Casa Ley.

Response keys are English. Human-readable values (`note`, `reason`, `warning`, ...) are Spanish because they are
read by the MCP client's LLM and by Spanish-speaking users; product data is returned as Casa Ley publishes it.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
from collections.abc import Callable
from typing import Any, Literal, TypeGuard

import httpx

from . import flyer as flyer_parser
from . import stores as store_table
from .cache import Cache
from .config import API_URL, DEFAULT_STORE, FLYER_URL, PUBLITAS_URL, SEARCH_URL, Config
from .errors import CasaLeyError, InvalidInputError, SchemaChangedError, UpstreamHTTPError
from .http import HttpClient, Sleep
from .models import Meta, PromotionKind, StoreRef
from .normalize import product_from_detail, product_from_search_hit
from .search_key import SearchKey, auth_headers

SEARCH_FACETS = "brand,department,category,has_promo"
SEARCH_PAGE_MAX = 100
SEARCH_REACHABLE_MAX = 1000  # Meilisearch only pages through the first 1000 hits of a query
OFFERS_PAGE_LIMIT = 10
COMBO_PAGE_LIMIT = 2
FLYER_STALE_DAYS = 7

SortOrder = Literal["relevance", "price_asc", "price_desc", "name"]
_SORT_PARAM = {"price_asc": "price:asc", "price_desc": "price:desc", "name": "title:asc"}


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).astimezone().isoformat(timespec="seconds")


def _cache_key(*parts: Any) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _pagination(page: int, limit: int, total: int) -> dict[str, Any]:
    """Pagination block. Only the first SEARCH_REACHABLE_MAX hits of a query can be paged through."""
    reachable = min(total, SEARCH_REACHABLE_MAX)
    total_pages = -(-reachable // limit) if reachable else 0
    has_more = page < total_pages
    return {
        "page": page,
        "limit": limit,
        "total_pages": total_pages,
        "has_more": has_more,
        "next_page": page + 1 if has_more else None,
    }


def _is_ok(data: Any) -> TypeGuard[dict[str, Any]]:
    """The Rails API reports errors as HTTP 200 with `result: "false"` (a string)."""
    return isinstance(data, dict) and str(data.get("result", "true")).lower() == "true"


class CasaLey:
    def __init__(
        self,
        config: Config | None = None,
        *,
        cache: Cache | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Sleep | None = None,
    ):
        self.config = config or Config.from_env()
        self.cache = cache or Cache(self.config.cache_dir)
        extra: dict[str, Any] = {"sleep": sleep} if sleep else {}
        self.http = HttpClient(self.config, self.cache, transport=transport, **extra)
        self.search_key = SearchKey(self.http, self.config.ttl_catalog)

    # ---------------------------------------------------------------- helpers

    @property
    def requests_sent(self) -> int:
        return self.http.requests_sent

    def resolve_store(self, store: str | None) -> str:
        store_id = str(store or self.config.store or DEFAULT_STORE).strip()
        if not store_id.isdigit():
            raise InvalidInputError(
                f"Sucursal inválida: {store!r}. Usa el id numérico (ver la herramienta `list_stores`)."
            )
        return store_id

    def meta(self, store_id: str, source: str, from_cache: bool = False) -> dict[str, Any]:
        return Meta(
            store=StoreRef(id=store_id, name=store_table.display_name(store_id)),
            fetched_at=now_iso(),
            source=source,
            from_cache=from_cache,
        ).model_dump()

    def _with_search_key(self, call: Callable[[dict[str, str]], tuple[Any, bool]]) -> tuple[Any, bool]:
        """Runs `call(headers)`; on 401/403 renews the key once (it may have rotated) and retries."""
        key = self.search_key.get()
        try:
            return call(auth_headers(key))
        except UpstreamHTTPError as exc:
            if exc.status not in (401, 403):
                raise
        return call(auth_headers(self.search_key.renew(rejected=key)))

    def _raw_search(self, params: dict[str, Any], ttl: float) -> tuple[dict[str, Any], bool]:
        cache_key = "search:" + _cache_key(params)
        data, from_cache = self._with_search_key(
            lambda headers: self.http.get_json(
                "GET", SEARCH_URL, params=params, headers=headers, cache_key=cache_key, ttl=ttl
            )
        )
        if not isinstance(data, dict) or not isinstance(data.get("hits"), list):
            raise SchemaChangedError("La búsqueda no devolvió 'hits': la API pudo cambiar.")
        return data, from_cache

    def _api(self, route: str, body: dict[str, Any] | None, ttl: float, method: str = "POST") -> tuple[Any, bool]:
        return self.http.get_json(
            method,
            f"{API_URL}/{route}",
            body=body,
            cache_key=f"api:{route}:" + _cache_key(body),
            ttl=ttl,
        )

    # ---------------------------------------------------------------- search

    def search(
        self,
        query: str = "",
        store: str | None = None,
        *,
        on_sale_only: bool = False,
        department: str | None = None,
        brand: str | None = None,
        sort: SortOrder = "relevance",
        limit: int = 20,
        page: int = 1,
        filters: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        store_id = self.resolve_store(store)
        limit = max(1, min(int(limit), SEARCH_PAGE_MAX))
        page = max(1, int(page))
        params: dict[str, Any] = {
            "q": (query or "").strip(),
            "register_no": store_id,
            "limit": limit,
            "offset": (page - 1) * limit,
            "facets": SEARCH_FACETS,
        }
        if sort in _SORT_PARAM:
            params["sort"] = _SORT_PARAM[sort]
        if on_sale_only:
            params["has_promo"] = "true"
        if department:
            params["department"] = department.strip().upper()
        if brand:
            params["brand"] = brand.strip()
        for name, value in (filters or {}).items():
            if value:
                params[name] = value
        data, from_cache = self._raw_search(params, self.config.ttl_prices)
        facets = data.get("facetDistribution") or {}
        total = int(data.get("estimatedTotalHits") or 0)
        response: dict[str, Any] = {
            **self.meta(store_id, "serviciosapp2/search", from_cache),
            "query": params["q"],
            "total": total,
            "reachable": min(total, SEARCH_REACHABLE_MAX),
            "pagination": _pagination(page, limit, total),
            "products": [product_from_search_hit(hit).model_dump() for hit in data["hits"]],
            "facets": {
                "brands": dict(list((facets.get("brand") or {}).items())[:20]),
                "departments": facets.get("department") or {},
                "on_sale": (facets.get("has_promo") or {}).get("true", 0),
            },
        }
        if total > SEARCH_REACHABLE_MAX:
            response["note"] = (
                f"Hay {total} resultados, pero la búsqueda solo deja recorrer los primeros {SEARCH_REACHABLE_MAX}. "
                "Para ver el resto, acota con `department`, `group_code`, `category_code` o `subcategory_code` "
                "(ver `list_departments`) o con un texto más específico."
            )
        return response

    def product_detail(self, ean: str, store: str | None = None) -> dict[str, Any]:
        store_id = self.resolve_store(store)
        ean = str(ean).strip()
        data, from_cache = self._raw_search({"q": ean, "register_no": store_id, "limit": 5}, self.config.ttl_prices)
        hit = next(
            (h for h in data["hits"] if str(h.get("upc") or h.get("barcode")).lstrip("0") == ean.lstrip("0")),
            None,
        )
        if hit:
            product = product_from_search_hit(hit)
            source = "serviciosapp2/search"
            if any(p.kind == "combo" for p in product.promotions):
                # Only for the official combo text ("2 X 110.00"); on failure the computed one stays.
                detail = None
                with contextlib.suppress(CasaLeyError):
                    detail, _ = self._api(
                        "show_product",
                        {"upc": hit.get("upc"), "register_no": store_id},
                        self.config.ttl_prices,
                    )
                if _is_ok(detail) and detail.get("product") and detail["product"][0].get("DescriptionCombo"):
                    for promotion in product.promotions:
                        if promotion.kind == "combo":
                            promotion.description = str(detail["product"][0]["DescriptionCombo"]).strip()
                    source += " + rails/api/show_product"
            return {**self.meta(store_id, source, from_cache), "product": product.model_dump()}
        detail, from_cache = self._api("show_product", {"upc": ean, "register_no": store_id}, self.config.ttl_prices)
        if _is_ok(detail) and detail.get("product"):
            return {
                **self.meta(store_id, "rails/api/show_product", from_cache),
                "product": product_from_detail(detail["product"][0]).model_dump(),
            }
        return {
            **self.meta(store_id, "serviciosapp2/search + rails/api/show_product", from_cache),
            "product": None,
            "status": "not_found",
            "reason": f"El EAN {ean} no existe en la sucursal {store_id}.",
        }

    def related_products(self, ean: str, store: str | None = None, limit: int = 10) -> dict[str, Any]:
        store_id = self.resolve_store(store)
        related_data, from_cache = self._api(
            "related_products", {"upc": str(ean), "register_no": store_id}, self.config.ttl_prices
        )
        related = (
            [product_from_detail(p).model_dump() for p in (related_data.get("related_products") or [])]
            if _is_ok(related_data)
            else []
        )
        params = {
            "client_id": "casaley-mcp",
            "product_id": f"{store_id}-{ean}",
            "register_no": store_id,
            "limit": limit,
        }
        suggested: list[dict[str, Any]] = []
        try:
            data, _ = self._with_search_key(
                lambda headers: self.http.get_json(
                    "GET",
                    f"{SEARCH_URL}/suggested-products",
                    params=params,
                    headers=headers,
                    cache_key="suggested:" + _cache_key(params),
                    ttl=self.config.ttl_prices,
                )
            )
            suggested = [product_from_search_hit(h).model_dump() for h in (data.get("hits") or [])]
        except UpstreamHTTPError:
            pass  # suggestions are optional: without them only the related products are returned
        return {
            **self.meta(
                store_id,
                "rails/api/related_products + serviciosapp2/search/suggested-products",
                from_cache,
            ),
            "related": related,
            "suggested": suggested[:limit],
        }

    def offers(
        self,
        store: str | None = None,
        department: str | None = None,
        kind: PromotionKind | None = None,
        limit: int = 50,
        pages: int = 2,
    ) -> dict[str, Any]:
        """Products on sale, sorted by savings percentage.

        Without `kind` it scans `pages` x 100 results. With `kind` it keeps paging (up to the search's 1000-hit
        ceiling) until `limit` matches are found, because the kind filter runs client-side.
        """
        store_id = self.resolve_store(store)
        limit = max(1, min(int(limit), 300))
        # "N x $" combos without a price drop arrive with has_promo=false, so the on-sale filter never returns
        # them. For `combo` only a little is scanned (it finds just the combos that are also discounted).
        if kind:
            max_pages = COMBO_PAGE_LIMIT if kind == "combo" else OFFERS_PAGE_LIMIT
        else:
            max_pages = max(1, min(pages, OFFERS_PAGE_LIMIT))
        scanned = 0
        total = 0
        all_from_cache = True
        selected: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            result = self.search(
                "",
                store_id,
                on_sale_only=True,
                department=department,
                limit=SEARCH_PAGE_MAX,
                page=page,
            )
            total = result["total"]
            all_from_cache &= result["from_cache"]
            scanned += len(result["products"])
            if kind:
                selected += [p for p in result["products"] if any(pr["kind"] == kind for pr in p["promotions"])]
            else:
                selected += result["products"]
            reached_end = page * SEARCH_PAGE_MAX >= min(total, SEARCH_REACHABLE_MAX)
            if reached_end or (kind and len(selected) >= limit):
                break
        selected.sort(key=lambda p: p.get("savings_pct") or 0, reverse=True)
        response = {
            **self.meta(store_id, "serviciosapp2/search?has_promo=true", all_from_cache),
            "total_on_sale": total,
            "scanned": scanned,
            "products": selected[:limit],
        }
        if total > scanned:
            response["note"] = (
                f"Hay {total} productos en oferta; se revisaron {scanned}. Filtra por `department` para ver otros."
            )
        if kind and not selected:
            response["note"] = f"No se encontraron ofertas de tipo '{kind}' entre {scanned} revisadas. " + response.get(
                "note", ""
            )
        if kind == "combo":
            response["combo_note"] = (
                "Los combos 'N x $' sin rebaja no vienen marcados como oferta en la API, así que no se pueden "
                "listar todos. Usa `search_products` con el producto (p. ej. 'desodorante'): cada resultado trae "
                "sus promociones, combos incluidos."
            )
        return response

    # ---------------------------------------------------------------- catalog

    def departments(self, store: str | None = None, depth: int = 2) -> dict[str, Any]:
        store_id = self.resolve_store(store)
        data, from_cache = self._api("main_menu_per_sucursal", {"register_no": store_id}, self.config.ttl_catalog)
        if not _is_ok(data) or not data.get("departments"):
            raise SchemaChangedError(f"No hay menú para la sucursal {store_id}.")

        def node(item: dict[str, Any], level: int) -> dict[str, Any]:
            code = (item.get("departmentid") or "").strip()
            filters: dict[str, str] = {}
            if len(code) >= 3 and code[:3].isalpha():
                parts = {
                    "department": code[:3],
                    "group_code": code[3:6],
                    "category_code": code[6:8],
                    "subcategory_code": code[8:10],
                }
                filters = {k: v for k, v in parts.items() if v}
            out: dict[str, Any] = {
                "name": (item.get("description") or "").strip(),
                "code": code,
                "filters": filters,
            }
            children = item.get("children") or []
            if children and level < depth:
                out["children"] = [node(child, level + 1) for child in children]
            elif children:
                out["child_count"] = len(children)
            return out

        root = data["departments"][0]
        return {
            **self.meta(store_id, "rails/api/main_menu_per_sucursal", from_cache),
            "departments": [node(child, 1) for child in root.get("children") or []],
        }

    def stores(self, city: str | None = None, zip_code: str | None = None) -> dict[str, Any]:
        table: list[dict[str, Any]] = [{"id": k, **v} for k, v in store_table.STORES.items()]
        source = "tabla interna (2026-11-27)"
        # Live catalog size per store (1 request, cached for 7 days).
        try:
            data, _ = self._raw_search({"q": "", "limit": 1, "facets": "register_no"}, self.config.ttl_stores)
            live = (data.get("facetDistribution") or {}).get("register_no") or {}
            for row in table:
                row["product_count"] = live.get(row["id"])
            for store_id, count in live.items():
                if store_id not in store_table.STORES:
                    table.append(
                        {
                            "id": store_id,
                            "city": None,
                            "state": "desconocido (sucursal nueva)",
                            "store_name": None,
                            "zip_code": None,
                            "product_count": count,
                        }
                    )
            source += " + faceta register_no"
        except CasaLeyError:
            pass
        if city:
            table = [r for r in table if r.get("city") and flyer_parser.city_matches(city, str(r["city"]))]
        response: dict[str, Any] = {
            "fetched_at": now_iso(),
            "source": source,
            "stores": table,
            "note": "En línea hay una lista de precios por ciudad (todos los CP de una ciudad usan la misma sucursal).",
        }
        if zip_code:
            response["zip_code_resolution"] = self.resolve_zip_code(zip_code)
        return response

    def resolve_zip_code(self, zip_code: str) -> dict[str, Any]:
        digits = "".join(ch for ch in str(zip_code) if ch.isdigit())
        if len(digits) != 5:
            raise InvalidInputError("El código postal debe tener 5 dígitos.")
        data, from_cache = self._api(
            "app_stores",
            {"location": {"lat": "", "long": ""}, "zip_code": digits},
            self.config.ttl_stores,
        )
        if not _is_ok(data) or not data.get("sucursals"):
            return {"zip_code": digits, "store": None, "reason": (data or {}).get("message")}
        store = data["sucursals"][0]["sucursal"]
        store_id = str(store.get("store_id"))
        is_fallback = store_id == DEFAULT_STORE and not digits.startswith(store_table.CULIACAN_ZIP_PREFIXES)
        out: dict[str, Any] = {
            "zip_code": digits,
            "store": {
                "id": store_id,
                "name": store_table.display_name(store_id) or store.get("storename"),
            },
            "is_fallback": is_fallback,
            "from_cache": from_cache,
        }
        if is_fallback:
            out["warning"] = (
                "Este CP no tiene servicio en línea: el sitio lo asigna a Culiacán (1086) por defecto. "
                "Los precios no corresponden a tu ciudad."
            )
        if str(store.get("Redirect") or "") == "1":
            out["rappi_notice"] = "El sitio atiende esta zona por Rappi."
        return out

    # ---------------------------------------------------------------- flyer

    def flyer(self, city: str) -> dict[str, Any]:
        page = self.http.get_text(FLYER_URL, cache_key="flyer:page", ttl=self.config.ttl_flyer)
        tabs = flyer_parser.parse_flyer_page(page)
        if not tabs:
            raise SchemaChangedError("La página del folleto ya no tiene pestañas por ciudad: el sitio cambió.")
        matching = [t for t in tabs if flyer_parser.city_matches(city, t.city)]
        base = {
            "fetched_at": now_iso(),
            "source": FLYER_URL,
            "disclaimer": "Imágenes propiedad de Casa Ley: se entregan solo sus URL. La vigencia es inferida del "
            "nombre del archivo y puede no ser exacta.",
            "city": city,
        }
        if not matching:
            return {**base, "status": "not_found", "available_cities": [t.city for t in tabs]}
        today = dt.date.today()
        flyers = []
        for tab in matching:
            viewers = [self._flyer_viewer(url) for url in tab.viewers]
            specials: list[dict[str, Any]] = []
            for url in tab.images:
                validity = flyer_parser.infer_validity(url, today.year)
                possibly_expired = False
                if validity.get("date"):
                    with contextlib.suppress(ValueError):
                        age = today - dt.date.fromisoformat(str(validity["date"]))
                        possibly_expired = age.days > FLYER_STALE_DAYS
                specials.append(
                    {
                        "url": url,
                        "inferred_validity": validity,
                        "possibly_expired": possibly_expired,
                    }
                )
            specials.sort(key=lambda s: s["possibly_expired"])  # current ones first
            flyers.append({"city": tab.city, "viewers": viewers, "specials": specials})
        return {**base, "flyers": flyers}

    def _flyer_viewer(self, viewer_url: str) -> dict[str, Any]:
        slug = viewer_url.rstrip("/").rsplit("/", 1)[-1]
        item: dict[str, Any] = {"viewer_url": viewer_url, "slug": slug, "pages": []}
        try:
            spreads, _ = self.http.get_json(
                "GET",
                f"{viewer_url.rstrip('/')}/spreads.json",
                cache_key=f"publitas:{slug}",
                ttl=self.config.ttl_flyer,
            )
            for spread in spreads or []:
                for page in spread.get("pages") or []:
                    images = page.get("images") or {}
                    path = images.get("at1600") or images.get("at1200") or next(iter(images.values()), None)
                    if path:
                        item["pages"].append(f"{PUBLITAS_URL}{path}")
        except CasaLeyError as exc:
            item["error"] = str(exc)
        return item

    def close(self) -> None:
        self.http.close()
