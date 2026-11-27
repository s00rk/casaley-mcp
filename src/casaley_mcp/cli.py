"""Small debugging CLI: `casaley search leche --store 1093`. Help texts are Spanish (user-facing)."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .client import CasaLey
from .errors import CasaLeyError
from .shopping_list import estimate_shopping_list


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="casaley", description="Consulta Tu Súper Casa Ley (no oficial).")
    parser.add_argument("--store", "-s", help="id de sucursal (por defecto CASALEY_STORE o 1086)")
    parser.add_argument("--requests", action="store_true", help="muestra cuántas peticiones HTTP se hicieron")
    sub = parser.add_subparsers(dest="command", required=True)

    search = sub.add_parser("search", help="busca productos")
    search.add_argument("query")
    search.add_argument("--on-sale", action="store_true", help="solo ofertas")
    search.add_argument("--limit", type=int, default=10)
    search.add_argument("--department", help="código de 3 letras, p. ej. SYL")

    product = sub.add_parser("product", help="ficha de un producto por EAN")
    product.add_argument("ean")

    related = sub.add_parser("related", help="productos relacionados y sugeridos")
    related.add_argument("ean")

    offers = sub.add_parser("offers", help="productos en oferta")
    offers.add_argument("--department")
    offers.add_argument("--kind", choices=["special_price", "percent_off", "combo"])
    offers.add_argument("--limit", type=int, default=20)

    sub.add_parser("departments", help="árbol de departamentos")

    stores = sub.add_parser("stores", help="sucursales")
    stores.add_argument("--city")
    stores.add_argument("--zip", dest="zip_code", help="código postal")

    shopping = sub.add_parser("list", help="estima una lista del súper")
    shopping.add_argument("items", nargs="+")

    flyer = sub.add_parser("flyer", help="folleto vigente de una ciudad")
    flyer.add_argument("city")
    return parser


def run(client: CasaLey, args: argparse.Namespace) -> dict[str, Any]:
    if args.command == "search":
        return client.search(
            args.query,
            args.store,
            on_sale_only=args.on_sale,
            limit=args.limit,
            department=args.department,
        )
    if args.command == "product":
        return client.product_detail(args.ean, args.store)
    if args.command == "related":
        return client.related_products(args.ean, args.store)
    if args.command == "offers":
        return client.offers(args.store, args.department, args.kind, args.limit)
    if args.command == "departments":
        return client.departments(args.store)
    if args.command == "stores":
        return client.stores(args.city, args.zip_code)
    if args.command == "list":
        return estimate_shopping_list(client, args.items, args.store)
    return client.flyer(args.city)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    client = CasaLey()
    try:
        result = run(client, args)
    except CasaLeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        client.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.requests:
        print(f"peticiones HTTP: {client.requests_sent}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
