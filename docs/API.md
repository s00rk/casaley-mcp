# API.md — referencia de endpoints de lectura

> Exploración del 27-nov-2026 sobre el bundle `main.bd2b31fa88f3bcd9.js` (Last-Modified 02-nov-2026).
> **API no oficial**: Casa Ley no la documenta ni la garantiza y puede cambiar sin aviso.
> Todos los ejemplos están recortados y sanitizados. Las respuestas completas de prueba están en `tests/fixtures/`.

## Panorama

| Servicio | Base | Tecnología | Auth |
|---|---|---|---|
| API principal | `https://serviciosapp.casaley.com.mx/rails/api` | Rails sobre IIS (`X-Powered-By: IIS8`), detrás de Cloudflare | Ninguna para lectura |
| Búsqueda | `https://serviciosapp2.casaley.com.mx/search` | Proxy Express (`x-powered-by: Express`) sobre Meilisearch, detrás de Cloudflare | Llave pública del frontend (`SEARCH_KEY`) |
| Archivos | `https://serviciosapp.casaley.com.mx/rails/` | IIS | Ninguna |
| Folleto | `https://www.casaley.com.mx/clientes/ofertas-autoservicio/` + `https://view.publitas.com/casa-ley/<slug>/` | WordPress (Elementor) + Publitas | Ninguna |

Hallazgos generales:

- **No se exige `Origin` ni `Referer`.** Todas las llamadas se hicieron con un `User-Agent` propio y honesto (`casaley-mcp-exploracion/0.1`), sin cookies.
- La API Rails responde `Access-Control-Allow-Origin: *`.
- **Los errores de negocio responden HTTP 200** con `{"result": "false", "message": "..."}`. Ojo: `result` es el **string** `"true"`/`"false"`, no un booleano.
- Cloudflare agrega `cf-ray` y `cf-cache-status: DYNAMIC` (no cachea la API) y pone una cookie `__cf_bm`, que **no** hace falta enviar de vuelta.
- Caché HTTP: la API Rails manda `Cache-Control: max-age=0, private, must-revalidate` con un `ETag` fuerte. La búsqueda no manda `Cache-Control`, pero sí un `etag` débil (`W/"…"`). **Ambas responden `304 Not Modified` a `If-None-Match`** (verificado).
- No hay encabezados `RateLimit-*`, `X-RateLimit-*` ni `Retry-After` (ver `LIMITS.md`).

## Identificadores

- **EAN/UPC** (`upc`, `barcode`, `source_id`): 13 dígitos, con ceros a la izquierda cuando hace falta (p. ej. `0000075062811`). Es la llave natural entre endpoints.
- **`register_no`**: id numérico de la sucursal como string (`"1086"`). En la búsqueda, `id` = `"<register_no>-<upc>"`.
- **`Articulo` / `sku`**: código interno de 8 dígitos.
- **Imágenes:** `https://serviciosapp.casaley.com.mx/rails/Images/<upc a 14 dígitos>/<upc a 14 dígitos>.1.jpg` (`.2.jpg` para la segunda). La API devuelve la ruta con `\` (`picture_name`) o con `/` (`image_url`).

## Sucursales

La sucursal **no viaja en cookie ni en encabezado**. El sitio la guarda en `localStorage.SUCURSAL` (`{"id":"1086","name":"Culiacan",...}`) y la manda como `register_no` en el cuerpo o en la query de cada petición. La predeterminada es `1086` (Culiacán). Cambiarla no requiere cuenta.

### `POST /app_stores` — sucursal por código postal o coordenadas

```json
// petición
{"location": {"lat": "", "long": ""}, "zip_code": "83000"}
// o bien
{"location": {"lat": 24.80, "long": -107.39}}
// respuesta
{"result": "true",
 "message": "  Estas comprando en Hermosillo, si deseas cambiar tu ubicación presiona aquí.",
 "sucursals": [{"sucursal": {"latitude": 29.066102, "longitude": -110.969701, "appService": 1,
   "store_id": "1093", "storename": "Hermosillo",
   "store_address": " Sucursal:  Ley Vado Del Rio\r\n Domicilio: ...", "store_phone": "Hermosillo",
   "Redirect": null}, "distance": 0}]}
```

- Devuelve **una sola** sucursal.
- ⚠️ **Un CP sin cobertura (p. ej. Tepic, Navojoa, Guaymas, SLRC) o unas coordenadas lejanas caen en silencio a `1086 Culiacan`**: `result` sigue siendo `"true"`. El cliente debe avisar de ese caso.
- `Redirect == "1"` significa que el sitio manda al usuario a Rappi.

### Lista de sucursales con catálogo

No hay un endpoint de lista. Se obtiene de la **faceta `register_no` de la búsqueda sin sucursal** (ver abajo). El 27-nov-2026 había 14:

| register_no | Ciudad (vía `app_stores`) | Tienda | CP de prueba | Productos |
|---|---|---|---|---|
| 1086 | Culiacán | Ley Tres Ríos | 80000 | 16,322 |
| 1093 | Hermosillo | Ley Vado del Río | 83000 | 16,069 |
| 1051 | Tijuana | Ley Otay | 22000 | 15,816 |
| 1079 | La Paz | Ley La Paz | 23000 | 15,621 |
| 1021 | Mazatlán | Ley Plaza Mazatlán | 82000 | 15,485 |
| 1097 | Nogales | Ley El Greco | 84000 | 15,219 |
| 1280 | *(sin CP; zona de precios Sinaloa)* | — | — | 14,946 |
| 1094 | Los Mochis | Ley Jiquilpan | 81200 | 14,783 |
| 1055 | Cd. Obregón | Ley Plaza Obregón | 85000 | 14,778 |
| 1089 | Ensenada | Ley Ensenada | 22800 | 14,622 |
| 1302 | *(sin CP; zona de precios Tijuana)* | — | — | 14,225 |
| 1096 | Mexicali | Ley Independencia | 21000 | 14,221 |
| 1346 | Playas de Rosarito | Ley Rosarito | 22700 | 13,098 |
| 1393 | Los Cabos | Ley San José Viejo | 23400 | 12,708 |

**Resolución por CP: una sucursal en línea por ciudad.** Se probaron 34 CP y 2 coordenadas. Todos los de Culiacán (80000, 80020, 80100, 80199) y Navolato dan 1086. Durango, León, la Comarca, Saltillo, Tepic, Guasave, Guamúchil, Navojoa, Guaymas, SLRC, Tecate y Cabo San Lucas también caen a 1086, porque no tienen servicio en línea.

**1280 y 1302 no salen con ningún CP probado.** Se identificó su zona comparando precios de 200 productos contra las 14 sucursales:
- 1280 comparte el 97 % de los precios normales con Culiacán;
- 1302 comparte el 100 % con Tijuana;
- ambas tienen ofertas propias.

## Variación de precios entre sucursales

Muestra del 27-nov-2026: 200 productos ("leche" y "detergente") por sucursal, comparados por UPC contra Culiacán (1086).

| Sucursal | En común | % con precio actual distinto | Mediana de la diferencia | Máx. |
|---|---|---|---|---|
| Hermosillo | 153 | 14 % | 4.2 % | 46 % |
| Obregón | 145 | 17 % | 4.4 % | 49 % |
| 1280 | 175 | 30 % | 2.9 % | 39 % |
| Los Mochis | 159 | 31 % | 3.0 % | 49 % |
| Los Cabos | 158 | 31 % | 6.2 % | 32 % |
| Mazatlán | 170 | 33 % | 3.0 % | 46 % |
| Nogales | 161 | 38 % | 6.1 % | 32 % |
| La Paz | 157 | 39 % | 6.2 % | 38 % |
| Tijuana | 161 | 44 % | 6.2 % | 61 % |
| Ensenada | 146 | 44 % | 6.5 % | 32 % |
| Rosarito | 157 | 45 % | 6.2 % | 61 % |
| Mexicali | 135 | 49 % | 6.3 % | 61 % |
| 1302 | 153 | 52 % | 7.8 % | 61 % |

- El **precio normal** coincide en 80–97 % entre sucursales.
- Casi toda la diferencia viene de **qué productos están en oferta** en cada sucursal.
- Además, entre 12 y 33 % del surtido no existe en la otra sucursal.

## Búsqueda (Meilisearch vía proxy)

### `GET https://serviciosapp2.casaley.com.mx/search`

**Encabezados obligatorios:** `Authorization: Bearer <SEARCH_KEY>` y `x-api-key: <SEARCH_KEY>`. Sin ellos responde `401 {"error":"Authentication required"}`.
La llave está en el bundle público (`static{this.SEARCH_KEY="…"}` dentro de `main.*.js`). **No se copia aquí.** El cliente la lee del bundle al arrancar.

No es la API REST nativa de Meilisearch: el proxy recibe una query plana y la traduce.

| Parámetro | Significado | Observado |
|---|---|---|
| `q` | Texto. Vacío = todo | Tolera errores de dedo y tiene sinónimos (`jitomate` también trae `TOMATE …`) |
| `register_no` | Sucursal | **Si se omite, busca en TODAS las sucursales** (207,913 docs). Si es inválido, regresa 0 hits sin error |
| `limit` | Tamaño de página | Por defecto 20; **máximo 100** (valores mayores se recortan a 100); no numérico → 20 |
| `offset` | Desplazamiento | **Máximo 1000 resultados alcanzables** (`offset=1000` da 0 hits aunque `estimatedTotalHits` sea mayor) |
| `sort` | `title:asc`, `title:desc`, `price:asc`, `price:desc` | El sitio siempre manda `title:asc`, que **arruina la relevancia**. Sin `sort` se ordena por relevancia (mejor). Un valor inválido se ignora |
| `facets` | Lista separada por comas | `brand,category,subcategory,department,has_promo`; también acepta `register_no` |
| `has_promo` | `true` | Solo productos con promoción |
| `department` | Código de 3 letras (`SYL`, `ABA`, `FYV`…) | |
| `group_code`, `category_code`, `subcategory_code` | Códigos numéricos del menú | Ver "Navegación por categoría" |
| `brand`, `category`, `subcategory` | Texto exacto | Una sola marca. Para varias, el sitio cae al endpoint legacy |
| `highlight` | `false` | Si es `true`, `_formatted` trae resaltado |
| `client_id`, `source` | Analítica del sitio | **Opcionales.** El MCP no los envía |

Respuesta:

```json
{"query": "leche", "limit": 5, "offset": 0, "estimatedTotalHits": 1982, "processingTimeMs": 7,
 "facetDistribution": {"has_promo": {"false": 1115, "true": 867}, "department": {"SYL": 1507, "ABA": 397}},
 "facetStats": {},
 "hits": [{
   "id": "1086-7501020500080", "source_id": "7501020500080", "upc": "7501020500080", "barcode": "7501020500080",
   "sku": "03881759", "Articulo": "03881759",
   "title": "LECHE PREMIUM LALA  3.78 LT", "description": "LECHE PREMIUM LALA  3.78 LT",
   "price": 88, "regular_price": 106.9, "sale_price": 88, "special_price": "88",
   "has_promo": true, "discount_percent": 0,
   "productscombo": null, "promocombo": null, "descriptioncombo": null,
   "unit": "PZ", "unit_content": "4.0", "UNITCONVERT": null, "GRAMS": null, "UNITMEASURE2": null,
   "department": "ABA", "group": "Comida y Algo Mas", "group_code": "003",
   "category": "LACTEOS REFRIGERADOS", "category_code": "03", "subcategory": "", "subcategory_code": "003633",
   "brand": "Lala", "brand_code": "003633", "stock": 8, "aisle": "3",
   "status": "A", "active": true, "available": true, "register_no": "1086",
   "image_url": "Images/07501020500080/07501020500080.1.jpg", "...": "…"}]}
```

Campos clave para precios:

| Campo | Significado |
|---|---|
| `regular_price` | Precio normal (número) |
| `price` / `sale_price` | Precio actual. Igual a `regular_price` si no hay oferta. `sale_price` es `null` sin oferta |
| `special_price` | Precio de oferta como **string**, o `null` |
| `has_promo` | Booleano. ⚠️ **Los combos "N x $" sin rebaja de precio llegan con `has_promo: false`** (verificado el 27-nov: desodorantes Dove 2 x $110), así que `has_promo=true` no los lista. Se detectan por `productscombo`/`promocombo` al buscar el producto |
| `discount_percent` | Promoción por porcentaje (10, 20, 30, 40…). `price` ya lo trae aplicado |
| `productscombo` / `promocombo` / `descriptioncombo` | **Promoción "N x $"**. `productscombo` es XML: `<root><Producto upc="…" cantidad="2"/></root>`. `promocombo` = precio del combo (`"110.0"`). En la búsqueda, `descriptioncombo` es un nombre de grupo; en `show_product` es `"2 X 110.00"` |
| `unit` | `PZ`, `KG`, `PQ`, `MZ`, `LT`, `BS` |
| `unit_content` | Contenido numérico **sin unidad y no siempre fiable** (`"4.0"` para "3.78 LT"; `"360.0"` para "360 GR"). El contenido real se saca del `title` |
| `UNITCONVERT` + `GRAMS` + `UNITMEASURE2` | Productos por kilo que se pueden pedir por pieza (p. ej. manzana: 180 g por pieza) |
| `stock` | Existencias. **Puede ser negativo**: no es confiable |
| `available` / `active` / `status` | Siempre `true` / `true` / `"A"` en lo observado |
| `aisle` | Pasillo en tienda |

**No hay campos de vigencia** de la promoción (fechas de inicio o fin) ni en la búsqueda ni en ningún otro endpoint.

Usos del mismo endpoint:

- **Autocompletar:** `limit=8`, `sort=title:asc`.
- **Ofertas:** `has_promo=true` (5,849 en la sucursal 1086).
- **Navegación por categoría:** filtros por código (ver abajo).
- **Verificar catálogo:** `q=&limit=1` (`storeHasMeiliCatalog`).
- **Buscar por EAN:** `q=<upc>` devuelve el producto exacto.

### `GET https://serviciosapp2.casaley.com.mx/search/suggested-products`

Recomendaciones "Productos sugeridos" de la ficha de producto. Mismos encabezados de auth.
Parámetros: `product_id=<register_no>-<upc>`, `register_no`, `limit` (10) y `client_id` (cualquier texto; sin historial, `personalized: false`).
Respuesta: `{"client_id","personalized":false,"signals":{…},"hits":[…mismo esquema que /search…]}`.

### Fuera de alcance (escriben datos)

`POST /search/analytics/product-views` y `POST /search/analytics/purchases` registran telemetría. **No se llaman.**

## API Rails — catálogo

Todas las peticiones llevan `Content-Type: application/json`.

### `POST /main_menu_per_sucursal` — árbol de departamentos

Cuerpo: `{"register_no": "1086"}`. Tarda ~1.5 s y pesa ~140 KB.

```json
{"result": "true", "departments": [{"MenuID": "1", "description": "DEPARTAMENTOS", "children": [
  {"MenuID": "1003", "description": "FRUTAS Y VERDURAS", "departmentid": "FYV         ",
   "picture": "\\Content\\FYV.jpg", "products": ["…10 destacados…"], "children": [
     {"MenuID": "1021", "description": "CEBOLLAS", "departmentid": "FYV01713", "children": []}]}]}]}
```

- Tiene 522 nodos y hasta 4 niveles.
- `departmentid` (con espacios al final) codifica `departamento(3) + group_code(3) + category_code(2) + subcategory_code(2)`. Por ejemplo, `FYV01713` → `department=FYV&group_code=017&category_code=13`. Así lo convierte el sitio (`parseDepartmentIdForMeili`).
- Hay nodos de "colección" con ids raros (`01708` sin departamento): conviene tolerarlos.
- **Una sucursal inválida** devuelve `{"result":"false","message":"#<Errno::ENOENT … menuPerSucursal9999.json>"}`, lo que revela que el menú es un archivo estático por sucursal.

`GET /main_menu`: menú general, sin sucursal. Es el respaldo del sitio.

### `POST /show_product` — ficha de producto

Cuerpo: `{"upc": "7501020500080", "register_no": "1086"}`.

```json
{"result": "true", "in_wishlist": false, "images": null, "product": [{
  "Articulo": "03881759", "upc": "7501020500080", "artdesc": "Leche premium lala  3.78 lt",
  "artconpie": "4 LT", "unitmeasure": "PZ", "Brand": "Lala",
  "normal_price": "106.9", "special_price": 88.0, "priv_price": null, "mixmatchcode": "",
  "grupodesc": "Comida y Algo Mas", "catdesc": "LACTEOS REFRIGERADOS", "subcatdesc": null,
  "UNITCONVERT": null, "UNITMEASURE2": null, "GRAMS": null,
  "productInfo": null, "productSpec": null, "productPictures": "",
  "combo": null, "productscombo": null, "promocombo": null, "DescriptionCombo": null,
  "Emarsyscategory": "ABA>Comida y Algo Mas>LACTEOS REFRIGERADOS>"}]}
```

- `normal_price` es string y `special_price` es número o `null` (tipos mezclados).
- Con combo: `"DescriptionCombo": "2 X 110.00"`.
- Un UPC inexistente o faltante responde 200 con `{"result":"false","message":"No se ha encontrado el producto con el id: …"}`.
- Coincide con lo que muestra la ficha web (verificado: $88.00 / $106.90).

### `POST /related_products` — "Artículos recomendados"

Cuerpo: `{"upc", "register_no"}` → `{"result":"true","related_products":[…6 productos, esquema tipo show_product…]}`. No requiere sesión.

### `POST /combo_products` — productos de un combo

Cuerpo: `{"productscombo": "<root>…</root>", "register_no"}` → `{"result":"true","products":[…]}`. El sitio solo lo llama cuando `combo == "1"`. Con `combo == "0"` (lo observado) responde `[]`.

### `POST /featured_products` — destacados del inicio

Cuerpo: `{"register_no"}` → `{"result":"true","products":{"401":[…],"402":[…],"340":[…]}}`.
Cada grupo es una sección (`DEPNOM`: "¡BRILLOS DE NAVIDAD!", "¡CIERRA EL AÑO ESTRENANDO!", "¡TUS FAVORITOS!") con 10 a 14 productos (`normal_price`, `special_price`).

### Banners e imágenes promocionales

| Endpoint | Método | Cuerpo | Respuesta |
|---|---|---|---|
| `/banners_index_web` | GET | — | `{"banners":[{"id","image","departmentid","web":true,"products_count"}]}` |
| `/promotional_images_index_web` | GET | — | `{"promotional_images":[…]}` |
| `/bank_images_index_web` | GET | — | `{"bank_images":[…]}` |
| `/footer_images_index_web` | GET | — | `{"footer_images":[…]}` |
| `/banners_index` | GET | — | Variante **app** (`"web": false`, otros ids) |
| `/show_banner` | POST | `{"banner":{"id":7813},"register_no"}` | `{"banner":{…,"promotion_name":null,"banner_products":[…]}}` |
| `/show_promotional_image` | POST | `{"promotional_image":{"id":93},"register_no"}` | `…promotional_image_products` |
| `/show_bank_image`, `/show_footer_image` | POST | mismo patrón | `bank_image_products`, `footer_products` |

- Los índices **no dependen de la sucursal**. Los productos del detalle sí.
- Los banners **no tienen título, texto ni vigencia**: solo una imagen (`/system/banners/images/…png`) y sus productos.

### `POST /get_app_info` — textos configurables

Cuerpo: `{"data_type": "<código>"}` → `{"result":"true","data":[{"paramDesc","paramValue","configType":"T"|"U"}]}`.

| Código | Contenido |
|---|---|
| `TERCO` | Términos y condiciones (markdown) |
| `AVIPR` | Aviso de privacidad |
| `PREFR` | Preguntas frecuentes |
| `AVVAR`, `MSGUB`, `MSGCA`, `MSGCK`, `VYLEX` | Avisos y mensajes del sitio |

**No** contiene versión de la app ni banderas.

### Endpoints legacy (respaldo cuando Meilisearch falla)

| Endpoint | Cuerpo | Nota |
|---|---|---|
| `POST /search_products_web` | `{"name","register_no","page","per_page", …}` | `{"total_pages","products":[…],"suggested":"<root>…"}` |
| `POST /sales_index` | `{"register_no","page","per_page"}` | Ofertas. ⚠️ El sitio pide `per_page: 10000` |
| `POST /show_department` | `{"DepartmentId", …}` | Listado por categoría (sin explorar: Meili lo cubre) |
| `POST /autocomplete` | `{"search", …}` | Sin explorar |

## Folleto semanal

### `GET https://www.casaley.com.mx/clientes/ofertas-autoservicio/`

- Es HTML de WordPress/Elementor, con `Last-Modified` (se actualiza a diario) y `Cache-Control: max-age=0`.
- Hay una **pestaña por ciudad** (`e-n-tab-title-*` → `aria-labelledby`). Cada pestaña trae:
  - uno o dos `iframe` a `https://view.publitas.com/casa-ley/<slug>/`, el volante;
  - imágenes JPG `wp-content/uploads/AAAA/MM/<NOMBRE>-scaled.jpg` con los especiales de frutas y verduras, carnes o especialidades. **La vigencia solo aparece en el nombre del archivo** (`ESP-FYV-CLN-26-NOV`, `ESP-FYV-MEXICALI-27-30`, `PLANA-ESPECIALIDADES-AL-3-DE-DICIEMBRE-2026`).
- Hay 18 pestañas: La Paz, Durango, Guaymas, León, Mochis, Tepic, Culiacán, Hermosillo, Obregón, Nogales, Navojoa, Ensenada, Mexicali / San Luis, Tijuana, Comarca, Mazatlán, Guasave y Guamúchil.
- Varios slugs llevan fechas viejas (`vol-nogales-08ago2024`, `volante-tijuana-28nov-2023`): el slug se reutiliza y **no indica la vigencia**.

### `GET https://view.publitas.com/casa-ley/<slug>/spreads.json`

```json
[{"pages": [{"number": 1, "id": 142993064, "text": "", "backgroundType": "image",
   "images": {"at200": "/89081/1784065/pages/<uuid>-at200.jpg", "at1600": "…", "at2400": "…"}}],
  "originalPageNumbers": [1]}]
```

- Las páginas son **solo imágenes**: `text` viene vacío.
- `hotspots_data.json` responde 404: no hay productos enlazados.
- El HTML del visor trae `downloadPdfUrl`, el título ("Casa Ley - Ofertas Culiacán") y `Cache-Control: max-age=60`.
- **No hay precios estructurados en el folleto.** Leerlos requiere visión, del lado del cliente.

## Recomendaciones: Emarsys / Scarab

- El sitio carga `cdn.scarabresearch.com/js/<merchant>/scarab-v2.js` para tracking y llama `emarsysView(…)`.
- En la navegación observada **no hubo llamadas a `recommender.scarabresearch.com`**. Los bloques "Artículos recomendados" y "Productos sugeridos" salen de `related_products` y de `suggested-products`.
- Conclusión: Scarab no se necesita y no se usa (es tracking de terceros).

## App móvil

- No se instaló la app.
- Hay variantes sin sufijo `_web` (`banners_index` con `web:false`, `main_menu`) y varios endpoints con sufijo `_web`. Eso sugiere que la app usa **la misma API Rails** con endpoints hermanos.
- `get_app_info` no expone versión ni banderas.
- No verificado.

## Inventario completo del bundle

Estados: ✅ explorado · ⏸ sin explorar (motivo). Solo se listan endpoints públicos de lectura.

| Endpoint | Método | Estado | Nota |
|---|---|---|---|
| `/search` (serviciosapp2) | GET | ✅ | búsqueda, ofertas, categorías, autocompletar |
| `/search/suggested-products` | GET | ✅ | sugeridos |
| `main_menu_per_sucursal` | POST | ✅ | |
| `main_menu` | GET | ✅ | menú general |
| `show_product` | POST | ✅ | |
| `related_products` | POST | ✅ | |
| `combo_products` | POST | ✅ | |
| `featured_products` | POST | ✅ | |
| `banners_index_web`, `promotional_images_index_web`, `bank_images_index_web`, `footer_images_index_web` | GET | ✅ | |
| `banners_index` | GET | ✅ | variante app |
| `show_banner`, `show_promotional_image` | POST | ✅ | |
| `show_bank_image`, `show_footer_image` | POST | ⏸ | mismo patrón que `show_banner`; no hizo falta |
| `get_app_info` | POST | ✅ | TERCO, AVIPR |
| `app_stores` | POST | ✅ | sucursal por CP o coordenadas |
| `search_products_web`, `sales_index` | POST | ✅ | legacy |
| `show_department`, `autocomplete` | POST | ⏸ | legacy; Meili los cubre |
| `get_bank_promotions` | GET | ⏸ | meses sin intereses; no relevante para precios |
| `plans_index` | GET | ⏸ | planes de suscripción; no relevante |
| `get_store_from_zipcode` | POST | ⏸ | validación de domicilio en el checkout |

Los endpoints de **cuenta, sesión, domicilios, carrito, pedidos, pagos, suscripción, listas del usuario y telemetría** están fuera de alcance: **no se llamaron** y no se documentan aquí.
