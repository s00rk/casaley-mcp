# DESIGN.md — diseño de `casaley-mcp`

Convención: **el código está en inglés** (módulos, clases, funciones, variables, herramientas MCP, parámetros y campos de las respuestas). **Los textos para personas o para el LLM están en español** (descripciones de herramientas, avisos, notas, mensajes de error, ayuda de la CLI y esta documentación). Los datos de Casa Ley se devuelven tal como los publica.

## Arquitectura

```
casaley-mcp/
├─ src/casaley_mcp/
│  ├─ config.py         # endpoints, variables de entorno y valores por defecto
│  ├─ http.py           # HttpClient: RateLimiter, reintentos, caché con ETag, single-flight, detección de desafíos
│  ├─ cache.py          # SQLite en la caché del usuario (nunca en el repo) + agenda de ritmo compartida
│  ├─ search_key.py     # SearchKey: index.html → main.*.js → SEARCH_KEY; se renueva ante 401/403
│  ├─ normalize.py      # contenido neto desde el título ("3.78 LT", "360 GR"), precio unitario, promociones
│  ├─ models.py         # Product, Promotion, NetContent, UnitPrice, Meta (pydantic)
│  ├─ client.py         # CasaLey: search, product_detail, related_products, offers, departments, stores, flyer
│  ├─ shopping_list.py  # estimate_shopping_list: coincidencia + confianza
│  ├─ stores.py         # tabla de sucursales
│  ├─ flyer.py          # parser de la página del folleto y vigencia inferida
│  ├─ errors.py         # CasaLeyError y subclases
│  ├─ server.py         # MCPServer (stdio), capa delgada sobre client.py
│  └─ cli.py            # `casaley search leche -s 1093` para depurar
├─ tests/ (fixtures + respx; sin red: pytest-socket)
├─ scripts/scan_secrets.py + .githooks/pre-commit
├─ .github/workflows/ci.yml
└─ docs/  README.md (es)  README.en.md  LICENSE (MIT)
```

**Stack:** Python ≥ 3.11, SDK oficial `mcp` 2.x (`MCPServer`, antes FastMCP), `httpx`, `pydantic`, `platformdirs`, `uv`. Calidad: `pytest` + `respx` + `pytest-socket`, `ruff` (reglas de flake8 y sus plugins más comunes: pep8-naming, bugbear, comprehensions, simplify, pytest-style, mccabe) y `mypy --strict`.

## Configuración (variables de entorno)

| Variable | Defecto | Nota |
|---|---|---|
| `CASALEY_STORE` | `1086` | El predeterminado del propio sitio. El usuario pone el suyo en **su** configuración del cliente MCP, no en el repo |
| `CASALEY_RPS` | `1` | Ritmo máximo, acotado a 0.1–4 |
| `CASALEY_CACHE_DIR` | `platformdirs.user_cache_dir("casaley-mcp")` | Fuera del repo |
| `CASALEY_TTL_PRICES` | `7200` | Segundos |
| `CASALEY_TTL_CATALOG` | `86400` | Menú y llave |
| `CASALEY_USER_AGENT` | `casaley-mcp/<ver> (cliente MCP no oficial, solo lectura)` | Honesto, sin suplantar navegador |

## Herramientas MCP

Toda respuesta incluye `store: {id, name}`, `fetched_at` (ISO 8601) y `source` (endpoint, sin llave), más un `disclaimer` corto ("precios informativos; API no oficial").

| Herramienta | Endpoint(s) | Notas |
|---|---|---|
| `search_products(query?="", store?, on_sale_only?, department?, group_code?, category_code?, subcategory_code?, brand?, sort?="relevance", limit?=20, page?=1)` | `/search` | `limit` ≤ 100. Con `query` vacío y los `filters` de un nodo de `list_departments` recorre esa categoría. Devuelve `pagination` (`page`, `limit`, `total_pages`, `has_more`, `next_page`) y, si hay más de 1000 resultados, una `note` que sugiere acotar. El orden por defecto es relevancia (no el `title:asc` del sitio). Devuelve también las facetas |
| `get_product(ean, store?)` | `/search?q=<ean>` + `show_product` | Agrega `DescriptionCombo`. `status: "not_found"` si no existe en la sucursal |
| `related_products(ean, store?)` | `related_products` + `suggested-products` | Sin sesión. Separa `related` de `suggested` |
| `list_offers(store?, department?, kind?, limit?=50)` | `/search?has_promo=true` | Las mejores ofertas (`kind`: `special_price`, `percent_off`, `combo`), ordenadas por % de ahorro. Avisa en `note` si hay más de lo revisado. Para recorrer todas: `search_products(on_sale_only=true, page=…)` |
| `list_departments(store?, depth?=2)` | `main_menu_per_sucursal` | Cada nodo trae `filters` para `search_products` |
| `list_stores(city?, zip_code?)` | faceta `register_no` + `app_stores` | Tabla de 14: 12 con ciudad y 2 solo con su zona de precios (1280 Sinaloa, 1302 Tijuana). Con `zip_code` resuelve en vivo y **marca `is_fallback: true` cuando el CP cae a Culiacán sin cobertura** |
| `estimate_shopping_list(items[], store?)` | `/search` × N | Ver abajo |
| `current_flyer(city)` | Página WP + `spreads.json` | URL de las páginas de Publitas, los JPG de especiales y la **vigencia deducida del nombre del archivo** (`inferred_validity`). El MCP no descarga imágenes |

### Producto normalizado

```json
{"ean": "7501020500080", "name": "LECHE PREMIUM LALA 3.78 LT", "brand": "LALA",
 "price": 88.0, "regular_price": 106.9, "on_sale": true, "savings_pct": 17.7,
 "promotions": [{"kind": "special_price", "description": "De $106.90 a $88.00", "percent": null, "combo": null}],
 "sale_unit": "PZ", "sold_by_weight": false, "grams_per_piece": null,
 "net_content": {"quantity": 3.78, "unit": "L"}, "unit_price": {"value": 23.28, "per": "L"},
 "department": "ABA", "group": "...", "category": "...",
 "product_url": "https://tusuper.casaley.com.mx/productDetail/7501020500080",
 "image_url": "https://serviciosapp.casaley.com.mx/rails/Images/07501020500080/07501020500080.1.jpg"}
```

- Combo: `{"kind": "combo", "description": "2 X 110.00", "combo": {"quantity": 2, "price": 110.0, "price_per_unit": 55.0}}`.
- Productos por kilo: `sold_by_weight: true` y `unit_price.per = "kg"`. Si hay `GRAMS`, se agrega `grams_per_piece`.
- `stock` se omite porque no es confiable (aparece negativo).

### `estimate_shopping_list`

- Entrada: `items: [str]`, p. ej. `"leche 1 lt"`. La biblioteca también acepta `{"text", "quantity", "size", "unit"}`.
- Por cada artículo hace **una** búsqueda (`limit=20`, relevancia) y puntúa los candidatos:
  - cobertura de los términos (sin acentos);
  - el título empieza con el sustantivo principal;
  - coincidencia de contenido y unidad, si se pidieron;
  - penalización por variantes "no básicas" (p. ej. `manzana` → `REFRESCO MANZANA`).
- Entre empates elige el menor precio unitario **dentro de la unidad más común** (no compara $/pz contra $/kg).
- Sinónimos locales mínimos para lo que el índice no resuelve (`pan de caja` → `pan blanco`, …).
- Salida por artículo: `status` (`found` / `not_found`), `match`, `alternatives` (2), `confidence` (`high`, `medium`, `low`), `reason` y `fetched_at`.
- Si ningún candidato pasa el umbral, el artículo sale **`not_found`**. Nunca se inventa.
- `summary`: total estimado (solo artículos con precio), lista de `not_found` y `requests` (peticiones reales de esa llamada).
- Costo: 10 artículos = 12 peticiones en frío (incluida la llave) y 0 en caliente.

## Robustez y concurrencia

El SDK de MCP ejecuta las herramientas síncronas en un **pool de hilos**, así que varias llamadas pueden correr a la vez sobre el mismo cliente; además, Claude Desktop y Claude Code pueden lanzar un proceso cada uno.

- **Ritmo compartido entre hilos y procesos.** `RateLimiter` reserva "turnos" separados `1/rps` segundos en una tabla de la caché SQLite (`BEGIN IMMEDIATE`, atómico). Todos los procesos que usan la misma caché comparten una sola agenda, así que juntos no pasan de 1 req/s. Si la caché no está disponible, usa una agenda local del proceso. Un turno guardado más de 60 s en el futuro se descarta (reloj movido).
- **Single-flight.** Las peticiones con la misma clave de caché se serializan: si llegan varias consultas idénticas a la vez, solo una sale a la red y las demás leen la caché.
- **Llave de búsqueda.** `SearchKey` tiene su propio lock. Ante 401/403 el llamador pasa la llave rechazada; si otro hilo ya la renovó, se usa la nueva sin volver a pedir el bundle.
- **Contadores.** El total de peticiones es atómico, y `HttpClient.tally()` cuenta por hilo, así que el `requests` de una lista no incluye peticiones de otras llamadas simultáneas.
- **Creación del cliente.** El cliente compartido del servidor se crea una sola vez, con lock.
- **Reintentos** exponenciales con jitter en 429, 5xx y errores de red (3 reintentos). Respeta `Retry-After` (tope 60 s). Después de un 429 baja el ritmo a la mitad durante 5 min. No hay cascada: un artículo que falla sale `not_found` con el motivo y los demás siguen.
- **Desafío de Cloudflare** (HTML en lugar de JSON): no se reintenta; `ChallengeBlockedError` y pausa de 5 min para todas las consultas.
- `result: "false"` se traduce a `not_found` o a un error legible, nunca a una excepción cruda.
- Si cambia el esquema (falta un campo clave), `SchemaChangedError` lo dice. Así se detecta pronto que la API cambió.

## Calidad y seguridad

- **Tests sin red** (`pytest-socket` solo permite localhost) y `respx` sobre `tests/fixtures/`. Incluyen pruebas de concurrencia: búsquedas idénticas simultáneas, rotación de llave con 8 hilos, ritmo entre hilos y entre dos "procesos" que comparten la caché.
- **CI** (GitHub Actions, Ubuntu y Windows, Python 3.11 y 3.13): `ruff check`, `ruff format --check`, `mypy --strict`, escaneo de secretos y `pytest`.
- **Escaneo de secretos** (`scripts/scan_secrets.py`, en el pre-commit y en CI). Busca:
  - patrones de llaves y tokens (`Bearer …`, `key_…`, cadenas de alta entropía de 32 o más caracteres);
  - cookies (`__cf_bm`, `set-cookie`);
  - `token_web` y correos;
  - y, si el usuario tiene una caché local de la llave, la llave literal.

  Debe dar cero hallazgos.
- **Licencia:** MIT.

## Descartado: `comparar_sucursales`

Se descartó el 27-nov-2026 por análisis de datos (ver `API.md` → "Variación de precios entre sucursales"):

- en línea hay una sola lista de precios por ciudad, así que dentro de una ciudad no hay nada que comparar;
- entre regiones sí cambia, pero solo le sirve a quien viaja o vive entre regiones;
- para ese caso basta el parámetro `store` que ya tienen todas las herramientas.

## Fuera de alcance

Login, carrito, pedidos, pagos, listas del servidor, telemetría, Scarab/Emarsys, descarga u OCR de imágenes del folleto (la visión la hace el cliente) y recorridos masivos o exportación del catálogo.
