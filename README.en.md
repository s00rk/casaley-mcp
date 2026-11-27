# casaley-mcp

An **unofficial**, **read-only** [MCP](https://modelcontextprotocol.io) server for products, prices and deals at **Tu Súper Casa Ley** (`tusuper.casaley.com.mx`), a supermarket chain in northwestern Mexico.

[Versión en español](README.md)

> ⚠️ **Disclaimer.** This project is **not affiliated with, sponsored or endorsed by Casa Ley, S.A.P.I. de C.V.** It uses the public API that the store's own website calls. That API is **unofficial, undocumented, and may change or break without notice**. Prices are **informational**: they change without notice, depend on the store, and are valid at query time (`fetched_at`). Trademarks, names and images belong to their owners. If Casa Ley asks, this repository will be removed or adjusted: just [open an issue](https://github.com/s00rk/casaley-mcp/issues).

## Tools

| Tool | Purpose |
|---|---|
| `search_products` | Text search or category browsing, with deal, department, category and brand filters; sort by relevance or price; paginated (`pagination.has_more` / `next_page`) |
| `get_product` | Product by EAN: price, regular price, promotion, net content, unit price |
| `related_products` | Related and suggested products, as on the product page |
| `list_offers` | Top deals sorted by % saved. Filter by kind: special price, % off, or "N for $" bundle. To page through every deal, use `search_products` with `on_sale_only` |
| `list_departments` | Department and category tree. Each node carries the `filters` to pass to `search_products` to browse it |
| `list_stores` | Online stores. With a postal code, says which store the site assigns and flags codes with no coverage |
| `estimate_shopping_list` | Best match per shopping-list item, with price, deal, unit price and a confidence level. Items it can't find come back as `not_found`; nothing is made up |
| `current_flyer` | URLs of a city's weekly flyer pages and specials, with validity **inferred** from file names. Images are not downloaded |

Every response includes `store`, `fetched_at` and `source`. Tool and field names are English; human-readable text (notes, warnings and Casa Ley's own data) is Spanish.

**Out of scope:** login, cart, orders, payments, saved lists, bulk crawling, image downloads.

## Before installing: pick your store

Prices depend on the store, and online there is **one store per city** (every Culiacán postal code uses `1086`, for example). Find your city's id:

| id | City | id | City |
|---|---|---|---|
| 1086 | Culiacán | 1051 | Tijuana |
| 1021 | Mazatlán | 1346 | Playas de Rosarito |
| 1094 | Los Mochis | 1089 | Ensenada |
| 1093 | Hermosillo | 1096 | Mexicali |
| 1055 | Cd. Obregón | 1079 | La Paz |
| 1097 | Nogales | 1393 | Los Cabos |

- That id goes into `CASALEY_STORE` in the commands below. If you leave it out, `1086` is used (the website's own default).
- Not sure? Once installed, ask Claude "which store serves postal code 83000?" (the `list_stores` tool).
- It is only a default: any question can ask for another city.

## Install

Requires [uv](https://docs.astral.sh/uv/); `uvx` downloads and runs the server, no clone needed. Replace `1086` with your city's id.

**Claude Code**

```bash
claude mcp add casaley --env CASALEY_STORE=1086 -- uvx --from git+https://github.com/s00rk/casaley-mcp casaley-mcp
```

**Claude Desktop** (`claude_desktop_config.json`)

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

## Configuration

All variables are optional.

| Variable | Default | Description |
|---|---|---|
| `CASALEY_STORE` | `1086` | Default store id (see [Before installing](#before-installing-pick-your-store)) |
| `CASALEY_RPS` | `1` | Max requests per second (between 0.1 and 4) |
| `CASALEY_CACHE_DIR` | user cache dir | SQLite cache location |
| `CASALEY_TTL_PRICES` | `7200` | Price and search cache TTL, in seconds |
| `CASALEY_TTL_CATALOG` | `86400` | Menu and search-key cache TTL, in seconds |

## Good citizenship

- At most **1 request per second**, with an honest User-Agent. The rate is **shared across processes**: Claude Desktop and Claude Code running the server at the same time still stay at 1 request per second combined.
- No bypassing of Cloudflare challenges: on a challenge, every query pauses for 5 minutes and the error is reported.
- Local cache with ETag revalidation. A 10-item list costs about 12 requests cold and **0** warm. Identical concurrent queries hit the network once.
- Exponential backoff on 429 and 5xx, honoring `Retry-After`; after a 429 the rate is halved for 5 minutes.
- The site's **public** search key is read from its JavaScript bundle at runtime. It is not stored in this repository.

See [`docs/`](docs/) (Spanish) for the API reference, rate-limit findings and legal notes.

## Development

```bash
uv sync
uv run pytest                                        # offline: uses tests/fixtures
uv run ruff check . && uv run ruff format --check .  # flake8 rules and plugins, via ruff
uv run flake8 src tests scripts                      # flake8 + pep8-naming, bugbear, comprehensions
uv run mypy                                          # strict typing
uv run python scripts/scan_secrets.py                # must report 0 findings
git config core.hooksPath .githooks                  # secret scan before every commit
```

## License

[MIT](LICENSE) © 2026 Victor Rivera
