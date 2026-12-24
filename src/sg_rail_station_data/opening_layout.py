"""Dated floor estimates and scheduled platforms for the three reviewed stubs.

The ordered rows are from the local registry, never a simulated SgWiki table.
Keep the qualification in the display strings too: older readers ignore metadata.
"""
from __future__ import annotations

from hashlib import sha256
import json
from typing import TYPE_CHECKING

from .contracts import fail
from .stage1_layout import normalize_layout

if TYPE_CHECKING:
    from .station_catalog import CatalogStation


# Directions depend on stop order, not just the topology fingerprint. Do not
# silently reuse them for a different template, archive or station page.
SCHEDULE_SHA256 = "4597ddbe23e7c661df533f5c2c8974dc9c06ede1da0b1c1f9e07225c97bfdef0"
LAYOUT_SHA256 = {
    "bedok-south": "3234b1814b9f38b57fbe0f3d841906454308a0c9a5d29e5b21bf0c40bc56faf2",
    "sungei-bedok": "b0764e05fb8b0878551ba7442c7037bd06451497bbbe13da89a1e9bc1501c4e9",
    "xilin": "cdc3b8c57cd63516963e23b853f5bac59e4eef0ab4b5fd5fdd85f47082064215",
}


def validate_provisional_layout(rows: object, slug: str) -> list[dict]:
    digest = sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if digest != LAYOUT_SHA256.get(slug):
        fail(slug, "provisional layout changed; review levels, stop IDs and headings")
    return rows


def opening_layout(station: CatalogStation, match: dict, gtfs: dict) -> tuple[dict, dict]:
    """Normalize separately from the unavailable wiki layout, retaining row origin."""
    from .station_catalog import station_slug

    slug = station_slug(station.name)
    rows = validate_provisional_layout(station.provisional_layout, slug)
    if (gtfs["service_date"] != station.effective_from.isoformat()
            or gtfs["source_zip_sha256"] != SCHEDULE_SHA256):
        fail(station.name, "provisional platform timetable changed; review directions")
    floors = []
    stop_ids = []
    for number, row in enumerate(rows, 1):
        platforms = []
        for item in row.get("platforms", []):
            code = item["stop_id"].split("_")[0]
            if code not in station.codes:
                fail(station.name, "provisional platform belongs to another station")
            line = {"TE": "TEL", "DT": "DTL"}[code[:2]]
            # Use the reviewed stops.txt platform_code, not the stop ID suffix:
            # TE31_A and TE31_B are C and D respectively.
            platforms.append({
                "line_or_area": f"{line} Platform", "line_or_area_source": "station_code",
                "label": item["label"], "heading_verbatim": item["heading"],
            })
            stop_ids.append(item["stop_id"])
        floors.append({"row": number, "floor": row["level"], "area_verbatim": row["area"],
                       "platforms": platforms})
    if sorted(stop_ids) != sorted(match["child_stop_ids"]):
        fail(station.name, "provisional platforms do not match active GTFS stops")
    layout = normalize_layout({"floors": floors, "supplementary_tables": [], "reviews": []},
                              station=station.name, codes=list(station.codes))
    layout["coverage"]["provisional"] = True
    for area in layout["areas"]:
        area["provisional"] = True
    for platform, stop_id in zip(layout["platforms"], stop_ids, strict=True):
        platform.update(provisional=True, gtfs_stop_id=stop_id)

    contract = {
        "kind": "provisional_opening_layout", "effective_from": gtfs["service_date"],
        "row_source": "config/stations.json:provisional_layout", "row_sha256": LAYOUT_SHA256[slug],
        "level_url": station.opening_exits["guide_url"],
        "level_sha256": station.opening_exits["guide_sha256"],
        "platform_basis": "GTFS platform_code and scheduled stop order; not observed signage",
        "schedule_sha256": SCHEDULE_SHA256,
    }
    if slug == "xilin":
        contract.update(level_url="https://downtown-line.blogspot.com/p/dt36-xilin-t313.html",
                        level_sha256="a0bc76f2759f4b2d9ec77a961193d7d28c3ea25341cd28ffa563bf096d7085e7")
    return layout, contract
