# LEGAL.md — revisión legal

> Revisión del 27-nov-2026. No es asesoría legal.

## Fuentes revisadas

| Documento | Dónde | Cómo se obtuvo |
|---|---|---|
| Términos y condiciones de Tu Súper | `tusuper.casaley.com.mx/terminos-y-condiciones` | El texto lo sirve `POST serviciosapp…/rails/api/get_app_info` con `data_type: "TERCO"` |
| Aviso de privacidad (clientes) | `tusuper…/politicas-privacidad` | Igual, `data_type: "AVIPR"` |
| Información legal del sitio corporativo | `www.casaley.com.mx/legal/` | HTML |
| `robots.txt` | los 4 dominios | ver abajo |

## robots.txt

- **tusuper.casaley.com.mx:** `User-agent: * / Allow: /`. Solo excluye rutas de cuenta y carrito (`/loginEmail`, `/signUp`, `/misDatos`, `/listaSuper`, `/pedidos`, `/apartados`, `/direcciones`, `/cart/...`). El catálogo, la búsqueda y el detalle de producto están permitidos.
- **serviciosapp.casaley.com.mx** (API Rails): no tiene `robots.txt` (responde 404).
- **serviciosapp2.casaley.com.mx** (búsqueda): no tiene `robots.txt` (responde con el HTML de la SPA).
- **www.casaley.com.mx:** solo excluye `/wp-admin/`.

## Términos y condiciones de Tu Súper

- Regulan **el servicio de compra** (entrega, devoluciones, pagos, apartados).
- **No mencionan** acceso automatizado, bots, scraping, propiedad intelectual ni reutilización de datos.
- Punto 4: "Los precios u ofertas … pueden variar sin previo aviso"; las ofertas tienen "una vigencia definida". → El MCP debe decir siempre que los precios son informativos y llevan fecha de consulta.
- Punto 2: "Los artículos … pertenecen al catálogo de cada tienda … sujetos a disponibilidad". → El catálogo depende de la sucursal.

## Aviso de privacidad

- Trata los datos personales de los clientes. No aplica a un MCP anónimo que no maneja datos personales.

## Información legal de www.casaley.com.mx (la cláusula relevante)

> "todo contenido, texto, gráficos, marcas registradas, … imágenes, fotografías, … y software que en él se encuentren, son propiedad intelectual de esta empresa … por lo que **se prohíbe su uso y/o reproducción total o parcial sin previa autorización** de su titular."

- Aplica a "este sitio", es decir, `www.casaley.com.mx`, donde está el folleto semanal. No aparece una cláusula equivalente en tusuper.
- Es una cláusula genérica de propiedad intelectual. **No prohíbe** el acceso automatizado. **Sí prohíbe** usar o reproducir sus contenidos (textos, imágenes, fotos) sin autorización.

## Veredicto

**Se puede, con condiciones.** El dueño del proyecto lo aprobó el 27-nov-2026. Condiciones que el MCP respeta:

1. **Consulta bajo demanda y local.** Cada usuario corre su propia instancia. No hay servidor central, no se publica ni se redistribuye un catálogo y no se recorre el sitio de forma masiva.
2. **No reproduce contenidos protegidos.** No descarga, guarda ni reenvía imágenes de producto, fotos, banners ni páginas del folleto. Solo entrega sus **URL** y datos fácticos (nombre, marca, precio, promoción, contenido).
3. **Fixtures mínimos.** Pocos productos, recortados, sin imágenes ni textos largos. El HTML del folleto en los tests es **sintético** (solo la estructura). Los textos de Términos y Privacidad **no** se incluyen en el repo.
4. **Avisos visibles** en el README y en las respuestas: no está afiliado a Casa Ley; las marcas son de sus dueños; los precios son informativos, cambian sin aviso, dependen de la sucursal y valen el día de la consulta (punto 4 de los Términos); la API no es oficial.
5. **Trato amable:** 1 petición por segundo, caché, revalidación con ETag, sin evadir Cloudflare ni desafíos y con un User-Agent honesto.
6. **Solo lectura y anónimo:** ni login, ni carrito, ni pedidos, ni pagos, ni telemetría (`/search/analytics/*`).
7. **Retiro a petición:** el README dice que el repo se retira o ajusta si Casa Ley lo solicita; el canal es un issue en el repositorio de GitHub.
8. **Secretos:** la llave de búsqueda (y la llave pública de Conekta que trae el bundle) **no** se escriben en el repo. La de búsqueda se lee del bundle en tiempo de ejecución.
