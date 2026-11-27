# LIMITS.md — límites de uso y parámetros recomendados del cliente

> Prueba del 27-nov-2026, desde una sola IP residencial, con un User-Agent propio y sin cookies.

## 1. Observación pasiva

Se revisaron los encabezados de las ~60 respuestas guardadas:

- **No hay** `RateLimit-*`, `X-RateLimit-*` ni `Retry-After`, ni en la API Rails ni en la búsqueda.
- Cloudflare está presente: `Server: cloudflare`, `cf-ray` y `cf-cache-status: DYNAMIC` (la API no se cachea en el borde). Cloudflare pone la cookie `__cf_bm` (bot management), pero no hace falta devolverla.
- **No apareció ningún desafío ni captcha** en toda la exploración.
- Latencia base (mediana): búsqueda ~0.34 s, `show_product` ~0.25 s, `app_stores` ~0.35 s, `main_menu_per_sucursal` ~1.5 s (archivo de unos 140 KB).

## 2. Prueba escalonada

Se usó un script de prueba local (no incluido en el repositorio): máximo 2 en paralelo y alto inmediato ante 429/403, desafío o latencia mayor a 3 veces la base.

| Endpoint | Etapa | Peticiones | Ritmo real | Códigos | Latencia p50 / máx |
|---|---|---|---|---|---|
| `GET /search` (`limit=100`, 25 consultas distintas) | 1/s | 10 | 1.08/s | 200 | 0.351 / 0.620 s |
| | 2/s | 20 | 2.04/s | 200 | 0.347 / 0.387 s |
| | 4/s | 20 | 3.92/s | 200 | 0.340 / 0.413 s |
| `POST /show_product` (30 UPC distintos) | 1/s | 10 | 1.08/s | 200 | 0.250 / 0.434 s |
| | 2/s | 20 | 2.05/s | 200 | 0.241 / 0.278 s |
| | 4/s | 20 | 3.99/s | 200 | 0.253 / 0.638 s |

**Resultado:** ningún 429 ni 403, ningún desafío, latencia estable. No se encontró límite hasta 4 por segundo, y **no se probó más arriba a propósito**. Eso no significa que no haya límite: Cloudflare puede tener reglas por volumen sostenido o por reputación que una prueba corta no dispara.

## 3. Resultados por petición

- **Búsqueda:** máximo **100** por página (`limit` mayor se recorta) y **1000** resultados alcanzables por consulta (`offset` ≥ 1000 da 0 hits).
- **Ofertas de una sucursal:** unas 5,800, así que solo se alcanzan 1000 por consulta simple. Para verlas todas hay que partir por `department` (18 departamentos, el mayor con ~1,700 en 1086), o por `department` + `group_code` si alguno pasa de 1000.
- **Menú:** una petición trae el árbol completo (522 nodos).
- `show_product` no hace falta para precio: la búsqueda ya trae `price`, `regular_price`, `has_promo`, `discount_percent` y combo. `show_product` solo agrega `DescriptionCombo` ("2 X 110.00") y la jerarquía en texto.

## 4. Parámetros recomendados del cliente

| Parámetro | Valor | Variable de entorno |
|---|---|---|
| Ritmo | **1 petición/s sostenido**, sin ráfagas. La agenda se comparte entre hilos y entre procesos que usan la misma caché | `CASALEY_RPS=1` |
| Concurrencia | Las llamadas simultáneas se ordenan en la agenda; las idénticas salen una sola vez (single-flight) | — |
| Timeout | 10 s conexión+lectura; 20 s para el menú | — |
| Reintentos | Hasta 3 en 429, 5xx y errores de red, con espera exponencial y jitter (1 s, 2 s, 4 s, ±25 %). Si llega `Retry-After`, se respeta. En 429 además se baja el ritmo a la mitad durante 5 min | — |
| 401/403 en búsqueda | Se vuelve a leer la llave del bundle (1 vez) y se reintenta. Si persiste, error claro | — |
| Desafío de Cloudflare (HTML en lugar de JSON) | **No reintentar.** Error `ChallengeBlockedError` y pausa de 5 min para todas las consultas | — |
| User-Agent | `casaley-mcp/<versión> (cliente MCP no oficial, solo lectura)`. Honesto, sin suplantar navegador | `CASALEY_USER_AGENT` |
| Caché | SQLite local con revalidación por `ETag`/`If-None-Match` (ambos backends responden 304) | `CASALEY_CACHE_DIR` |

Duración de la caché por tipo de dato:

| Dato | TTL sugerido | Motivo |
|---|---|---|
| Llave de búsqueda (bundle) | 24 h o hasta un 401 | Cambia con cada despliegue del front |
| Sucursales (tabla y resolución por CP) | 7 días | Casi estática |
| Menú de departamentos | 24 h | Archivo estático por sucursal |
| Banners y destacados | 6 h | Cambian unas veces por semana |
| Búsqueda y precios | **2 h** | El precio vale para el día del cobro. Los documentos de Meili muestran `synced_at` de la madrugada (sincronización diaria) |
| Ofertas (`has_promo`) | 2 h | Igual |
| Ficha de producto (`show_product`) | 2 h | Igual |
| Folleto (página WP y `spreads.json`) | 6 h | Se publica 1 o 2 veces por semana |

Variables: `CASALEY_TTL_PRICES=7200`, `CASALEY_TTL_CATALOG=86400`.

## 5. Estrategia para recorrer una categoría o todas las ofertas

1. Una sola petición con `limit=100` y `facets=department,group_code` (o la faceta que corresponda) para saber el total y su reparto.
2. Si el total es ≤ 1000: paginar con `offset` de 100 en 100 (máximo 10 peticiones).
3. Si es > 1000: partir por la faceta del siguiente nivel y repetir.
4. Todo con caché: una segunda pasada dentro del TTL cuesta 0 peticiones, o una revalidación 304.

**Ejemplo de costo:** estimar una lista de 10 artículos cuesta 1 llave del bundle + 10 búsquedas (`limit=20`) 2 para la llave (`index.html` para saber el nombre del bundle, y `main.*.js`) + 10 búsquedas (`limit=20`) = **12 peticiones en frío** y **0 en caliente** (meta: ≤ 15).
