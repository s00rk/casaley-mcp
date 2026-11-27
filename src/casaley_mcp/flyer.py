"""Weekly flyer: a WordPress page with one tab per city plus Publitas viewers (images only).

casaley-mcp does NOT download or read the images: it returns their URLs. Reading them (vision) is the client's job.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

from .normalize import strip_accents

_TAB_RE = re.compile(r'id="(e-n-tab-title-\d+)"[^>]*>.*?<span class="e-n-tab-title-text">\s*([^<]+)', re.S)
_PANEL_RE = re.compile(r'aria-labelledby="(e-n-tab-title-\d+)"(.*?)(?=aria-labelledby="e-n-tab-title-|\Z)', re.S)
_VIEWER_RE = re.compile(r'<iframe[^>]*src="(https://view\.publitas\.com/casa-ley/[^"/]+/?)"')
_IMAGE_RE = re.compile(r'(https://www\.casaley\.com\.mx/wp-content/uploads/\d{4}/\d{2}/[^"\s,]+?\.jpe?g)')
_SIZE_SUFFIX_RE = re.compile(r"-(?:\d+x\d+|scaled)(?=\.jpe?g$)")
_DAY_RANGE_RE = re.compile(r"-(\d{1,2})-(\d{1,2})(?:-SCALED)?\.JPE?G$")

# Spanish month names/abbreviations as they appear in Casa Ley's file names.
_MONTHS = {
    "ENE": 1,
    "ENERO": 1,
    "FEB": 2,
    "FEBRERO": 2,
    "MAR": 3,
    "MARZO": 3,
    "ABR": 4,
    "ABRIL": 4,
    "MAY": 5,
    "MAYO": 5,
    "JUN": 6,
    "JUNIO": 6,
    "JUL": 7,
    "JULIO": 7,
    "AGO": 8,
    "AGOSTO": 8,
    "SEP": 9,
    "SEPT": 9,
    "SEPTIEMBRE": 9,
    "OCT": 10,
    "OCTUBRE": 10,
    "NOV": 11,
    "NOVIEMBRE": 11,
    "DIC": 12,
    "DICIEMBRE": 12,
}
_DATE_RE = re.compile(
    r"(?<![0-9])(\d{1,2})(?:-(\d{1,2}))?-?(?:DE-)?(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")"
    r"(?:-?(\d{4}))?(?![A-Z])"
)


@dataclass
class FlyerTab:
    city: str
    viewers: list[str] = field(default_factory=list)
    images: list[str] = field(default_factory=list)


def parse_flyer_page(page: str) -> list[FlyerTab]:
    titles = {m.group(1): html.unescape(m.group(2)).strip() for m in _TAB_RE.finditer(page)}
    tabs: list[FlyerTab] = []
    for panel in _PANEL_RE.finditer(page):
        city = titles.get(panel.group(1))
        if not city:
            continue
        segment = panel.group(2)
        viewers = list(dict.fromkeys(_VIEWER_RE.findall(segment)))
        found = _IMAGE_RE.findall(segment)
        # One entry per original file; prefer its '-scaled' rendition when the page links it.
        originals = dict.fromkeys(_SIZE_SUFFIX_RE.sub("", url) for url in found)
        scaled = set(found)
        images = []
        for original in originals:
            candidate = re.sub(r"(\.jpe?g)$", r"-scaled\1", original)
            images.append(candidate if candidate in scaled else original)
        tabs.append(FlyerTab(city=city, viewers=viewers, images=images))
    return tabs


def city_matches(query: str, city: str) -> bool:
    wanted = strip_accents(query).lower().strip()
    parts = [strip_accents(p).lower().strip() for p in re.split(r"[/,]", city)]
    return any(wanted == p or wanted in p or (len(p) > 3 and p in wanted) for p in parts if p)


def infer_validity(url: str, default_year: int) -> dict[str, str | None]:
    """Infers the validity date from the FILE NAME (e.g. ESP-FYV-CLN-26-NOV). It is a guess, not upstream data."""
    filename = url.rsplit("/", 1)[-1].upper()
    match = _DATE_RE.search(filename)
    if not match:
        days = _DAY_RANGE_RE.search(filename)
        return {"text": f"{days.group(1)}-{days.group(2)}" if days else None, "date": None}
    day, end_day, month, year = match.group(1), match.group(2), match.group(3), match.group(4)
    full_year = int(year) if year else default_year
    try:
        date = f"{full_year:04d}-{_MONTHS[month]:02d}-{int(end_day or day):02d}"
    except (KeyError, ValueError):
        date = None
    return {"text": match.group(0).strip("-"), "date": date}
