# SITE.md — mapa funcional de Tu Súper Casa Ley

> Exploración del 27-nov-2026. `tusuper.casaley.com.mx` es una SPA Angular (bundle `main.*.js`) detrás de Cloudflare.
> Las rutas vienen de la tabla de rutas del bundle. Los endpoints se describen en `API.md`.

## Funciones públicas (sin sesión)

| Función | Pantalla o ruta | Qué hace | Endpoint |
|---|---|---|---|
| Elegir sucursal | Barra superior → `/cambiar-sucursal`, `/sucursal` | Pide el CP o usa la geolocalización y guarda `localStorage.SUCURSAL`. Si no se elige, usa `1086` (Culiacán) | `POST app_stores` |
| Menú de departamentos | Barra de categorías (`app-nav-categories`) | Árbol departamento → grupo → categoría → subcategoría, con 10 productos de muestra por nodo | `POST main_menu_per_sucursal` (respaldo: `GET main_menu`) |
| Carrusel de banners | `/home` | Imágenes que llevan a `/banner/:id?type=banners` | `GET banners_index_web` → `POST show_banner` |
| Imágenes promocionales, bancarias y de pie | `/home` | Igual que los banners, con otro tipo | `GET promotional_images_index_web` / `bank_images_index_web` / `footer_images_index_web` → `show_*` |
| Secciones destacadas ("¡Brillos de Navidad!", "¡Tus favoritos!", "¡Cierra el año estrenando!") | `/home` | Grupos de productos con nombre | `POST featured_products` |
| Autocompletar | Buscador (`app-searchbar`, `/autocomplete`) | 8 sugerencias mientras se escribe | `GET serviciosapp2/search` (`limit=8`) |
| Resultados de búsqueda | `/searchProducts/:texto` | 40 por página, filtros de marca, categoría, subcategoría y "solo ofertas", orden por nombre o precio | `GET serviciosapp2/search` (respaldo: `POST search_products_web`) |
| Navegación por categoría | `/category/:id` | Igual que la búsqueda, con filtros `department/group_code/category_code/subcategory_code` derivados del `departmentid` | `GET serviciosapp2/search` (respaldo: `POST show_department`) |
| Ofertas | `/sales` | Todos los productos con `has_promo` | `GET serviciosapp2/search?has_promo=true` (respaldo: `POST sales_index`) |
| Detalle de producto | `/productDetail/:upc` (también en modal, `/modalProducto`) | Nombre, marca, contenido, precio normal y de oferta, combo, departamento y categoría | `POST show_product` (+ `combo_products` si `combo=="1"`) |
| "Artículos recomendados" | Detalle de producto | 6 productos relacionados | `POST related_products` |
| "Productos sugeridos" | Detalle de producto | 10 productos sugeridos (personalizados si hay historial) | `GET serviciosapp2/search/suggested-products` |
| Términos, privacidad y FAQ | `/terminos-y-condiciones`, `/politicas-privacidad`, `/preguntas-frecuentes` | Texto en markdown | `POST get_app_info` (`TERCO`, `AVIPR`, `PREFR`) |
| Descargar la app | `/download-app` | Enlaces a las tiendas de apps | — |
| Meses sin intereses | `/msi-details` | Promociones bancarias | `GET get_bank_promotions` (sin explorar) |
| Redirección a Rappi | Modal al elegir sucursal | Algunas zonas se atienden por Rappi | `app_stores` → `Redirect` |

## Funciones con sesión (fuera de alcance)

Login y registro, perfil y domicilios, listas del súper y favoritos, carrito y checkout, pedidos y apartados, suscripción y tarjetas. Ninguna se usa ni se llama.

Las listas del súper y los favoritos existen **solo con sesión**. El MCP no los replica en el servidor de Casa Ley: si hacen falta, se manejan como datos locales del usuario.

## Sitio corporativo y folleto

| Función | Dónde | Fuente |
|---|---|---|
| Folleto semanal por ciudad | `www.casaley.com.mx/clientes/ofertas-autoservicio/` | Pestañas con iframes de Publitas y JPG de especiales |
| Ofertas de mayoreo y de temporada | `/clientes/ofertas-mayoreo/`, `/ofertas-de-temporada/` | Sin explorar |
| Directorio de tiendas físicas | `/tiendas/` | Sin explorar (no da `register_no`) |

## Ofertas: todas las formas en que aparecen

1. **Precio especial** (`has_promo`, `special_price` < `regular_price`): la forma principal. Hay miles por sucursal.
2. **Porcentaje de descuento** (`discount_percent` = 10–40): sobre todo en farmacia y perfumería. `price` ya trae el descuento aplicado.
3. **Combo "N x $"** (`productscombo`, `promocombo`, `DescriptionCombo: "2 X 110.00"`): p. ej. desodorantes, 2 por $110. Si no hay rebaja además del combo, el producto llega con `has_promo: false` y **no aparece en `/sales` ni en el filtro de ofertas**.
4. **Banners e imágenes promocionales**: agrupan productos y no traen texto ni fechas.
5. **Secciones destacadas** (`featured_products`): colecciones temáticas.
6. **Folleto** (Publitas + JPG): ofertas por ciudad, solo en imagen. Los especiales de frutas y verduras (los "martes y miércoles" de otras cadenas) **solo aparecen aquí**, con la vigencia en el nombre del archivo (`ESP-FYV-…-26-NOV`). En la API no hay concepto de día de la semana ni de vigencia.

**Vigencia:** ningún endpoint de la API trae fechas de la promoción. Los Términos dicen que "las ofertas … aplican en base a una vigencia definida" y que se respeta el precio del día del cobro. El MCP reporta `fetched_at`, no una vigencia inventada.

## Sucursal: cómo viaja

- Se guarda en `localStorage.SUCURSAL = {"id","name","message","available"}`. No hay cookie ni encabezado.
- Se manda como `register_no` (en la query de la búsqueda y en el cuerpo de la API Rails).
- El catálogo y los precios cambian por sucursal (verificado: Leche Premium Lala 3.78 L a **$88.00 en 1086** y **$88.50 en 1096**; **no existe en 1093**).
