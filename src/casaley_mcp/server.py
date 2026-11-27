"""MCP server (stdio), a thin layer over `CasaLey`. Read-only and anonymous.

Tool and parameter names are English; their descriptions are Spanish because they are read by the LLM on behalf
of Spanish-speaking users and the data itself (product names, departments) is Spanish.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from ._version import __version__
from .client import CasaLey, SortOrder
from .errors import CasaLeyError
from .models import PromotionKind
from .shopping_list import estimate_shopping_list as _estimate_shopping_list

INSTRUCTIONS = (
    "Consulta productos, precios y ofertas de Tu Súper Casa Ley (México) en línea. Herramientas de solo lectura. "
    "Los precios dependen de la sucursal (una por ciudad); si el usuario no la indica se usa la configurada. "
    "Usa `list_stores` para conocer los ids. Nunca inventes precios: si algo sale `not_found`, dilo. "
    "Toda respuesta trae `fetched_at`: los precios valen para ese momento. API no oficial."
)

mcp = MCPServer("casaley", instructions=INSTRUCTIONS, version=__version__)
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)

StoreParam = Annotated[
    str | None,
    Field(description="Id numérico de la sucursal (ver `list_stores`). Vacío: la configurada."),
]
EanParam = Annotated[str, Field(description="EAN/UPC del producto (13 dígitos).")]
DepartmentParam = Annotated[
    str | None,
    Field(
        description="Código de 3 letras: SYL lácteos, FYV frutas y verduras, ABA abarrotes… (ver `list_departments`)."
    ),
]

_client: CasaLey | None = None
_client_lock = threading.Lock()


def get_client() -> CasaLey:
    """Lazily creates the shared client. Tools run in worker threads, so creation is guarded by a lock."""
    global _client
    with _client_lock:
        if _client is None:
            _client = CasaLey()
        return _client


def _safe_call(fn: Callable[..., dict[str, Any]], *args: Any, **kwargs: Any) -> dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except CasaLeyError as exc:
        return {"error": type(exc).__name__, "detail": str(exc)}


@mcp.tool(
    annotations=READ_ONLY,
    description=(
        "Busca productos por texto en una sucursal, o recorre una categoría del catálogo (texto vacío + los "
        "`filters` de un nodo de `list_departments`). Cada producto trae precio, precio normal, promociones "
        "(precio especial, % o combo 'N x $'), contenido neto y precio unitario. Paginado: la respuesta trae "
        "`pagination.has_more` y `pagination.next_page`; una consulta solo deja recorrer sus primeros 1000 "
        "resultados, así que para más hay que acotar con filtros."
    ),
)
def search_products(
    query: Annotated[
        str, Field(description="Texto a buscar, p. ej. 'queso panela'. Vacío para recorrer una categoría.")
    ] = "",
    store: StoreParam = None,
    on_sale_only: Annotated[bool, Field(description="Solo productos en oferta.")] = False,
    department: DepartmentParam = None,
    group_code: Annotated[str | None, Field(description="Código de grupo (de `list_departments`).")] = None,
    category_code: Annotated[str | None, Field(description="Código de categoría (de `list_departments`).")] = None,
    subcategory_code: Annotated[
        str | None, Field(description="Código de subcategoría (de `list_departments`).")
    ] = None,
    brand: Annotated[str | None, Field(description="Nombre exacto de la marca.")] = None,
    sort: Annotated[SortOrder, Field(description="relevance | price_asc | price_desc | name")] = "relevance",
    limit: Annotated[int, Field(ge=1, le=100, description="Resultados por página (1–100).")] = 20,
    page: Annotated[int, Field(ge=1, description="Página, desde 1.")] = 1,
) -> dict[str, Any]:
    filters = {"group_code": group_code, "category_code": category_code, "subcategory_code": subcategory_code}
    return _safe_call(
        get_client().search,
        query,
        store,
        on_sale_only=on_sale_only,
        department=department,
        brand=brand,
        sort=sort,
        limit=limit,
        page=page,
        filters={k: v.strip() for k, v in filters.items() if v and v.strip()},
    )


@mcp.tool(
    annotations=READ_ONLY,
    description="Ficha de un producto por su EAN/UPC en una sucursal. Devuelve `status: not_found` si no existe ahí.",
)
def get_product(ean: EanParam, store: StoreParam = None) -> dict[str, Any]:
    return _safe_call(get_client().product_detail, ean, store)


@mcp.tool(
    annotations=READ_ONLY,
    description=(
        "Productos relacionados ('Artículos recomendados') y sugeridos para un EAN, como en la ficha del sitio."
    ),
)
def related_products(ean: EanParam, store: StoreParam = None) -> dict[str, Any]:
    return _safe_call(get_client().related_products, ean, store)


@mcp.tool(
    annotations=READ_ONLY,
    description=(
        "Las mejores ofertas, ordenadas por % de ahorro (revisa hasta unas centenas). Para recorrer TODAS las "
        "ofertas página por página usa `search_products` con `on_sale_only=true` y `page`. La API no publica "
        "la vigencia de las ofertas; usa `fetched_at`."
    ),
)
def list_offers(
    store: StoreParam = None,
    department: DepartmentParam = None,
    kind: Annotated[PromotionKind | None, Field(description="special_price | percent_off | combo ('N x $').")] = None,
    limit: Annotated[int, Field(ge=1, le=300, description="Máximo de productos a devolver.")] = 50,
) -> dict[str, Any]:
    return _safe_call(get_client().offers, store, department, kind, limit)


@mcp.tool(
    annotations=READ_ONLY,
    description=(
        "Árbol de departamentos y categorías de una sucursal. Cada nodo trae `filters` "
        "(department, group_code…) para acotar búsquedas."
    ),
)
def list_departments(
    store: StoreParam = None,
    depth: Annotated[int, Field(ge=1, le=4, description="Niveles del árbol a devolver.")] = 2,
) -> dict[str, Any]:
    return _safe_call(get_client().departments, store, depth)


@mcp.tool(
    annotations=READ_ONLY,
    description=(
        "Sucursales de Tu Súper en línea (id, ciudad). Con `zip_code` indica cuál asigna el sitio a ese código "
        "postal y avisa (`is_fallback`) si no tiene servicio y cae a Culiacán por defecto."
    ),
)
def list_stores(
    city: Annotated[str | None, Field(description="Filtra por ciudad, p. ej. 'Hermosillo'.")] = None,
    zip_code: Annotated[str | None, Field(description="Código postal de 5 dígitos.")] = None,
) -> dict[str, Any]:
    return _safe_call(get_client().stores, city, zip_code)


@mcp.tool(
    annotations=READ_ONLY,
    description=(
        "Estima una lista del súper. Para cada artículo (p. ej. 'leche 1 lt', 'huevo 30 pz', 'queso panela') "
        "devuelve la mejor coincidencia con precio, precio unitario, oferta y confianza (high/medium/low), más "
        "2 alternativas. Lo que no encuentra sale `not_found`: nunca se inventa."
    ),
)
def estimate_shopping_list(
    items: Annotated[list[str], Field(min_length=1, max_length=50, description="Artículos, uno por elemento.")],
    store: StoreParam = None,
) -> dict[str, Any]:
    return _safe_call(_estimate_shopping_list, get_client(), list(items), store)


@mcp.tool(
    annotations=READ_ONLY,
    description=(
        "URLs del folleto semanal de una ciudad (páginas de Publitas y JPG de especiales) con la vigencia inferida "
        "del nombre del archivo. Las imágenes no se descargan: léelas con visión si hace falta."
    ),
)
def current_flyer(
    city: Annotated[str, Field(description="Ciudad, p. ej. 'Culiacán'.")],
) -> dict[str, Any]:
    return _safe_call(get_client().flyer, city)


def main() -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    mcp.run()


if __name__ == "__main__":
    main()
