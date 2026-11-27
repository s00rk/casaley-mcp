# casaley-mcp

Servidor [MCP](https://modelcontextprotocol.io) **no oficial** y de **solo lectura** para consultar productos, precios y ofertas de **Tu Súper Casa Ley** (`tusuper.casaley.com.mx`) desde Claude u otro cliente MCP.

[English version](README.en.md)

> ⚠️ **Aviso.** Este proyecto **no está afiliado, patrocinado ni respaldado por Casa Ley, S.A.P.I. de C.V.** Usa la API pública que el propio sitio web consume, que **no es oficial, no está documentada y puede cambiar o dejar de funcionar sin aviso**. Los precios son **informativos**: cambian sin aviso, dependen de la sucursal y valen para el momento de la consulta (`fetched_at`). Las marcas, nombres e imágenes pertenecen a sus respectivos dueños. Si Casa Ley lo solicita, este repositorio se retira o se ajusta: basta con [abrir un issue](https://github.com/s00rk/casaley-mcp/issues).

## Qué hace

| Herramienta | Para qué sirve |
|---|---|
| `search_products` | Busca por texto o recorre una categoría del catálogo. Filtra por oferta, departamento, categoría o marca, ordena por relevancia o precio y pagina (`pagination.has_more` / `next_page`) |
| `get_product` | Ficha por EAN: precio, precio normal, promoción, contenido neto y precio unitario |
| `related_products` | "Artículos recomendados" y "Productos sugeridos", como en la ficha del sitio |
| `list_offers` | Las mejores ofertas, ordenadas por % de ahorro. Filtra por tipo: precio especial, % de descuento o combo "N x $". Para recorrer todas página por página: `search_products` con `on_sale_only` |
| `list_departments` | Árbol de departamentos y categorías. Cada nodo trae los `filters` que se pasan a `search_products` para navegarlo |
| `list_stores` | Sucursales en línea. Con un código postal dice cuál asigna el sitio y avisa si el CP no tiene servicio |
| `estimate_shopping_list` | Para cada artículo de una lista da la mejor coincidencia con precio, oferta, precio unitario y nivel de confianza. Lo que no encuentra sale `not_found`; nunca inventa |
| `current_flyer` | URL de las páginas del folleto semanal de una ciudad y de los especiales, con la vigencia **inferida** del nombre del archivo. No descarga las imágenes: el cliente puede leerlas con visión |

Toda respuesta trae `store`, `fetched_at` y `source`. Los nombres de herramientas y campos están en inglés; los textos (avisos, notas y los datos de Casa Ley) están en español.

**No hace:** login, carrito, pedidos, pagos ni listas guardadas en el sitio. Tampoco recorre el catálogo de forma masiva ni descarga imágenes.

## Antes de instalar: elige tu sucursal

Los precios dependen de la sucursal, y en línea hay **una sucursal por ciudad**: todos los códigos postales de Culiacán, por ejemplo, usan la `1086`. Busca el id de tu ciudad:

| id | Ciudad | id | Ciudad |
|---|---|---|---|
| 1086 | Culiacán | 1051 | Tijuana |
| 1021 | Mazatlán | 1346 | Playas de Rosarito |
| 1094 | Los Mochis | 1089 | Ensenada |
| 1093 | Hermosillo | 1096 | Mexicali |
| 1055 | Cd. Obregón | 1079 | La Paz |
| 1097 | Nogales | 1393 | Los Cabos |

- Ese id va en la variable `CASALEY_STORE` de los comandos de abajo. Si no la pones, se usa `1086`, la misma que usa el sitio por defecto.
- Si no sabes cuál te toca, ya instalado pregúntale a Claude "¿qué sucursal me toca con el CP 83000?" (herramienta `list_stores`).
- La sucursal es solo un valor por defecto: en cada pregunta puedes pedir otra ciudad ("¿y en Mexicali?").
- Entre ciudades cambian los precios, sobre todo qué productos están en oferta.

## Instalación

Requiere [uv](https://docs.astral.sh/uv/). No hace falta clonar nada: `uvx` descarga y ejecuta el servidor. En los ejemplos, cambia `1086` por el id de tu ciudad.

### Claude Code

```bash
claude mcp add casaley --env CASALEY_STORE=1086 -- uvx --from git+https://github.com/s00rk/casaley-mcp casaley-mcp
```

O en un `.mcp.json`:

```json
{
  "mcpServers": {
    "casaley": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/s00rk/casaley-mcp", "casaley-mcp"],
      "env": { "CASALEY_STORE": "1086" }
    }
  }
}
```

### Claude Desktop

En `claude_desktop_config.json` (Configuración → Desarrollador → Editar configuración), el mismo bloque:

```json
{
  "mcpServers": {
    "casaley": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/s00rk/casaley-mcp", "casaley-mcp"],
      "env": { "CASALEY_STORE": "1086" }
    }
  }
}
```

### Desde una copia local (desarrollo)

Clona el repositorio y apunta `--directory` a esa carpeta:

```json
{
  "mcpServers": {
    "casaley": {
      "command": "uv",
      "args": ["--directory", "/ruta/a/casaley-mcp", "run", "casaley-mcp"],
      "env": { "CASALEY_STORE": "1086" }
    }
  }
}
```

Si usas un fork, cambia `s00rk` por tu cuenta en las URL.

## Configuración

Todas las variables son opcionales.

| Variable | Por defecto | Descripción |
|---|---|---|
| `CASALEY_STORE` | `1086` | Sucursal predeterminada (ver [Antes de instalar](#antes-de-instalar-elige-tu-sucursal)) |
| `CASALEY_RPS` | `1` | Peticiones por segundo como máximo (entre 0.1 y 4) |
| `CASALEY_CACHE_DIR` | caché del usuario | Dónde se guarda la caché SQLite |
| `CASALEY_TTL_PRICES` | `7200` | Segundos que dura la caché de precios y búsquedas |
| `CASALEY_TTL_CATALOG` | `86400` | Segundos que dura la caché del menú y de la llave pública de búsqueda |

## Ejemplos

En Claude:

- "¿Cuánto cuesta el queso panela y está en oferta?"
- "Estima esta lista en Hermosillo: leche, huevo, tortillas, pechuga de pollo, manzana, arroz."
- "¿Qué lácteos tienen más descuento esta semana?"
- "¿Qué sucursal me toca con el CP 22700?"
- "Muéstrame el folleto de Mazatlán."

Desde la terminal, con la CLI de depuración (`-s` elige la sucursal):

```bash
uvx --from git+https://github.com/s00rk/casaley-mcp casaley search "queso panela" --limit 3
uvx --from git+https://github.com/s00rk/casaley-mcp casaley -s 1093 list leche huevo tortillas --requests
```

## Límites de uso y buen comportamiento

- **1 petición por segundo** como máximo, con un User-Agent propio. El ritmo se **comparte entre procesos**: si Claude Desktop y Claude Code usan el servidor a la vez, entre los dos siguen sin pasar de 1 por segundo.
- No se evaden desafíos de Cloudflare: si aparece uno, el servidor pausa todas las consultas 5 minutos y lo reporta.
- **Caché local** con revalidación por ETag. Una lista de 10 artículos cuesta unas 12 peticiones en frío y **0** dentro de las 2 horas siguientes. Si llegan varias consultas idénticas a la vez, solo una sale a la red.
- **Reintentos** con espera creciente ante 429 o 5xx. Respeta `Retry-After` y, tras un 429, baja el ritmo a la mitad durante 5 minutos.
- La búsqueda devuelve hasta 100 resultados por página y deja recorrer 1000 por consulta. Si hay más, la respuesta lo avisa y sugiere acotar por categoría.
- La **llave pública de búsqueda** que usa el sitio se lee de su bundle de JavaScript en el primer uso y se vuelve a leer si cambia. No está escrita en este repositorio.

Detalles en [`docs/LIMITS.md`](docs/LIMITS.md). Referencia de la API en [`docs/API.md`](docs/API.md) y condiciones legales en [`docs/LEGAL.md`](docs/LEGAL.md).

## Desarrollo

```bash
uv sync
uv run pytest                                        # sin internet: usa tests/fixtures
uv run ruff check . && uv run ruff format --check .  # reglas de flake8 y plugins, vía ruff
uv run flake8 src tests scripts                      # flake8 + pep8-naming, bugbear, comprehensions
uv run mypy                                          # tipado estricto
uv run python scripts/scan_secrets.py                # debe dar 0 hallazgos
git config core.hooksPath .githooks                  # escaneo de secretos antes de cada commit
```

El código (módulos, clases, funciones, variables, nombres de herramientas y campos) está en inglés. Los textos para el usuario o el LLM están en español.

## Licencia

[MIT](LICENSE) © 2026 Victor Rivera
