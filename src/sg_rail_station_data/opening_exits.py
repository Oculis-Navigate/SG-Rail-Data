"""Pinned LTA entrance points for stations whose wiki pages are still stubs.

The station page anchors identity only. Entrance numbers and positions come
from LTA; locations are the guide's Location column, not signs or POIs.
"""
from __future__ import annotations

from datetime import date
from hashlib import sha256
import json
import re
from typing import TYPE_CHECKING

from .contracts import exact_float, exact_int, exact_str, fail, require_fields
from .sources.sgwiki_parser import api_url, page_url

if TYPE_CHECKING:
    from .station_catalog import CatalogStation, StationCatalog


LTA_URL = "https://data.gov.sg/datasets/d_b39d3a0871985372d7e1637193335da5/view"
LTA_SHA256 = "d40ce16fc6998669b5e94f1be11f6acabf4109df9246ca2be051bb4aae8c62fa"
LTA_UPDATED = "20261216144738"
# Includes stops.txt entrances, unlike the active parent-station rows alone.
NETWORK = "rail-network-v1:a68af7b2f488390d14b303f913c1a542975aab0ed5082a711106a8e923e6bddd"
# Only these exact exit-only inventories may replace an otherwise mandatory
# layout parse. A new station, page, feature or location needs a new review.
OPENING_BATCH = {
    "bedok-south": "efaa3ac68f2a09f3a70875b120f9d29e7ea49d55c42ecefc5b9a74d1ad346de2",
    "sungei-bedok": "4fb7e0259d62e23f9d3de70cd1d4bc26cb283d800b8d68f7bad9c0f3851b829c",
    "xilin": "d0ae60e4d13cc95899c43badf447fa4b3201b38967a92043ca6a31d830a1cd08",
}


def validate_opening_exits(value: object, slug: str, codes: tuple[str, ...], effective: date) -> dict:
    context = f"{slug}.opening_exits"
    data = require_fields(value, {
        "page_id", "revision_id", "rendered_sha256", "guide_url", "guide_sha256",
        "lta_station", "exits",
    }, context)
    for key in ("page_id", "revision_id"):
        exact_int(data[key], f"{context}.{key}", minimum=1)
    for key in ("rendered_sha256", "guide_sha256"):
        if not re.fullmatch(r"[a-f0-9]{64}", exact_str(data[key], context)):
            fail(context, f"invalid {key}")
    if data["guide_url"] != f"https://landtransportguru.net/{slug}-station/":
        fail(context, "guide does not match station")
    if data["lta_station"] != " / ".join(codes):
        fail(context, "LTA station codes differ")
    if type(data["exits"]) is not list or not data["exits"]:
        fail(context, "expected numbered exits")
    for number, item in enumerate(data["exits"], 1):
        row = require_fields(item, {
            "label", "location", "gtfs_id", "index", "object_id", "crc", "coordinates",
        }, context)
        if row["label"] != str(number) or row["gtfs_id"] != f"{codes[0]}_E{number}":
            fail(context, "expected consecutive exit numbers and matching GTFS entrance IDs")
        exact_str(row["location"], f"{context}.location")
        exact_int(row["index"], f"{context}.index", minimum=0)
        exact_int(row["object_id"], f"{context}.object_id", minimum=1)
        if not re.fullmatch(r"[A-F0-9]{16}", exact_str(row["crc"], context)):
            fail(context, "invalid feature CRC")
        xy = row["coordinates"]
        if type(xy) is not list or len(xy) != 2:
            fail(context, "expected longitude and latitude")
        exact_float(xy[0], context, minimum=103.58, maximum=104.12)
        exact_float(xy[1], context, minimum=1.12, maximum=1.50)
    digest = sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if effective != date(2026, 12, 26) or digest != OPENING_BATCH.get(slug):
        fail(context, "opening evidence or date changed; review the exact exit batch")
    return dict(data)


def opening_inventory(station: CatalogStation, snapshot: object) -> dict:
    """Validate the same unmodified page on replay, then join external exits."""
    data = station.opening_exits
    title = station.sgwiki_title
    expected = {
        "status": "unavailable", "title": title, "redirects": [],
        "url": page_url("sgwiki", title), "api_url": api_url("sgwiki", title),
        "revision_url": f"https://sgwiki.miraheze.org/index.php?oldid={data['revision_id']}",
        **{key: data[key] for key in ("page_id", "revision_id", "rendered_sha256")},
    }
    if snapshot != expected:
        fail(station.name, "opening page snapshot changed; review layout and exits")
    return {
        **expected, "status": "complete", "evidence_kind": "lta_opening_exits",
        "labels": [row["label"] for row in data["exits"]], "entries": [],
        "exit_statuses": [], "exit_operating_hours": [], "reviews": [], "layout": None,
        "bus_connections": {"status": "unavailable", "rows": [], "unlinked_rows": []},
    }


def opening_contract(station: CatalogStation, matches: list[dict], gtfs: dict) -> dict:
    data = station.opening_exits
    if gtfs.get("network_fingerprint") != NETWORK:
        fail(station.name, "opening network changed; recheck GTFS entrances against LTA points")
    if (gtfs["service_date"] < station.effective_from.isoformat() or len(matches) != 1
            or matches[0]["stop_id"] != station.codes[0]
            or matches[0]["name"] != station.name
            or matches[0]["codes"] != sorted(station.codes)):
        fail(station.name, "opening exits require an active matching LTA station and service date")
    return {
        "kind": "lta_opening_exits", "effective_from": station.effective_from.isoformat(),
        "exit_source": LTA_URL, "exit_sha256": LTA_SHA256, "source_updated_at": LTA_UPDATED,
        "guide_url": data["guide_url"], "guide_sha256": data["guide_sha256"],
        "guide_column": "Exits / Location", "sgwiki_layout": "unavailable",
        "network_fingerprint": NETWORK,
        "entrances": [{k: row[k] for k in ("label", "object_id", "gtfs_id")} for row in data["exits"]],
    }


def opening_features(catalog: StationCatalog) -> list[dict]:
    """One feature per scoped identity, independent of LTA's feature ordering."""
    from .station_catalog import station_slug

    features = []
    for station in catalog.stations:
        data = station.opening_exits
        if not data:
            continue
        slug = station_slug(station.name)
        for row in data["exits"]:
            exit_id = "MRT:" + row["label"]
            features.append({
                "type": "Feature", "id": f"{slug}/{exit_id}",
                "geometry": {"type": "Point", "coordinates": row["coordinates"]},
                "properties": {
                    "station_id": slug, "station_name": station.name, "station_codes": list(station.codes),
                    "exit_id": exit_id, "label": row["label"], "location": row["location"],
                    "coordinate_source": {
                        "kind": "reviewed_lta_opening", "url": LTA_URL, "sha256": LTA_SHA256,
                        "updated_at": LTA_UPDATED, "station": data["lta_station"],
                        "effective_from": station.effective_from.isoformat(),
                        **{k: data[k] for k in ("page_id", "revision_id")},
                        **{k: row[k] for k in ("index", "object_id", "crc", "gtfs_id")},
                    },
                },
            })
    return features


def validate_opening_pin(value: dict, station: dict, exit_row: dict, context: str) -> None:
    pin = require_fields(value, {
        "kind", "url", "sha256", "updated_at", "station", "effective_from", "page_id",
        "revision_id", "index", "object_id", "crc", "gtfs_id",
    }, context)
    codes = station["codes"]
    if (station["id"] not in OPENING_BATCH or pin["station"] != " / ".join(codes)
            or pin["effective_from"] != "2026-12-26" or pin["updated_at"] != LTA_UPDATED
            or pin["url"] != LTA_URL or pin["sha256"] != LTA_SHA256
            or pin["gtfs_id"] != f"{codes[0]}_E{exit_row['label']}"
            or pin["page_id"] != station["source"]["page_id"]
            or pin["revision_id"] != station["source"]["revision_id"]
            or not re.fullmatch(r"[A-F0-9]{16}", exact_str(pin["crc"], context))):
        fail(context, "opening coordinate provenance mismatch")
    exact_int(pin["index"], context, minimum=0)
    exact_int(pin["object_id"], context, minimum=1)
