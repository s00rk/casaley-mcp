"""Online stores of Tu Súper (public data, observed on 2026-11-27).

Online there is ONE price list per city: every zip code of a city resolves to the same store.
Zip codes without online service silently fall back to 1086 (Culiacán); `CasaLey.resolve_zip_code` detects it.
"""

from __future__ import annotations

STORES: dict[str, dict[str, str | None]] = {
    "1086": {
        "city": "Culiacán",
        "state": "Sinaloa",
        "store_name": "Ley Tres Ríos",
        "zip_code": "80000",
    },
    "1021": {
        "city": "Mazatlán",
        "state": "Sinaloa",
        "store_name": "Ley Plaza Mazatlán",
        "zip_code": "82000",
    },
    "1094": {
        "city": "Los Mochis",
        "state": "Sinaloa",
        "store_name": "Ley Jiquilpan",
        "zip_code": "81200",
    },
    "1093": {
        "city": "Hermosillo",
        "state": "Sonora",
        "store_name": "Ley Vado del Río",
        "zip_code": "83000",
    },
    "1055": {
        "city": "Cd. Obregón",
        "state": "Sonora",
        "store_name": "Ley Plaza Obregón",
        "zip_code": "85000",
    },
    "1097": {
        "city": "Nogales",
        "state": "Sonora",
        "store_name": "Ley El Greco",
        "zip_code": "84000",
    },
    "1051": {
        "city": "Tijuana",
        "state": "Baja California",
        "store_name": "Ley Otay",
        "zip_code": "22000",
    },
    "1346": {
        "city": "Playas de Rosarito",
        "state": "Baja California",
        "store_name": "Ley Rosarito",
        "zip_code": "22700",
    },
    "1089": {
        "city": "Ensenada",
        "state": "Baja California",
        "store_name": "Ley Ensenada",
        "zip_code": "22800",
    },
    "1096": {
        "city": "Mexicali",
        "state": "Baja California",
        "store_name": "Ley Independencia",
        "zip_code": "21000",
    },
    "1079": {
        "city": "La Paz",
        "state": "Baja California Sur",
        "store_name": "Ley La Paz",
        "zip_code": "23000",
    },
    "1393": {
        "city": "Los Cabos",
        "state": "Baja California Sur",
        "store_name": "Ley San José Viejo",
        "zip_code": "23400",
    },
    "1280": {
        "city": None,
        "state": "Sinaloa (zona de precios de Culiacán)",
        "store_name": None,
        "zip_code": None,
    },
    "1302": {
        "city": None,
        "state": "Baja California (zona de precios de Tijuana)",
        "store_name": None,
        "zip_code": None,
    },
}

# Zip code prefixes that legitimately resolve to 1086 (Culiacán and Navolato).
CULIACAN_ZIP_PREFIXES = ("800", "801", "803")


def display_name(store_id: str) -> str | None:
    store = STORES.get(str(store_id))
    if not store:
        return None
    return store["city"] or f"Sucursal {store_id} ({store['state']})"
