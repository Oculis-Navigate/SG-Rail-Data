"""Strict loading of the reviewed station-to-SgWiki page registry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import re

from .contracts import ContractError, exact_str, fail, require_fields, string_list
from .opening_exits import validate_opening_exits
from .opening_layout import validate_provisional_layout


STATION_CODE = re.compile(r"(?:[A-Z]{1,3}[0-9]+|STC|PTC)\Z")

# Use the familiar system-map sequence for presentation. Future MRT systems
# remain ahead of LRT systems; branch prefixes share their parent line's rank.
STATION_CODE_DISPLAY_ORDER = (
    "NSL", "EWL", "NEL", "CCL", "DTL", "TEL", "JRL", "CRL",
    "BPLRT", "SKLRT", "PGLRT",
)
_STATION_CODE_PREFIX_ORDER = (
    "NS", "EW", "CG", "NE", "CC", "CE", "DT", "TE",
    "JE", "JS", "JW", "CR", "CP", "BP",
    "SE", "SW", "STC", "PE", "PW", "PTC",
)
_STATION_CODE_DISPLAY_RANK = {
    prefix: rank for rank, prefix in enumerate(_STATION_CODE_PREFIX_ORDER)
}


def station_codes_for_display(
    codes: list[str] | tuple[str, ...],
    *,
    context: str = "station codes",
) -> list[str]:
    """Return station codes in system-map display order without mutating storage order."""

    def key(code: str) -> tuple[int, str]:
        prefix_match = re.match(r"[A-Z]+", code)
        prefix = prefix_match.group() if prefix_match else ""
        if prefix not in _STATION_CODE_DISPLAY_RANK:
            fail(context, f"unsupported station code prefix {prefix!r} in {code!r}")
        return (_STATION_CODE_DISPLAY_RANK[prefix], code)

    return sorted(codes, key=key)


@dataclass(frozen=True, slots=True)
class CatalogStation:
    name: str
    codes: tuple[str, ...]
    catalog_status: str
    sgwiki_title: str
    effective_from: date | None = None
    opening_exits: dict | None = None
    provisional_layout: list[dict] | None = None


@dataclass(frozen=True, slots=True)
class StationCatalog:
    path: Path
    stations: tuple[CatalogStation, ...]

    def for_service_date(self, day: date) -> StationCatalog:
        """Filter only after validating the complete registry, including future rows."""
        return StationCatalog(self.path, tuple(
            s for s in self.stations if s.effective_from is None or day >= s.effective_from
        ))


def station_key(name: str) -> str:
    """Return the exact canonical comparison key used for source joins."""

    normalized = " ".join(name.upper().split())
    return re.sub(r"(?: (?:MRT/LRT|MRT|LRT))? STATION$", "", normalized)


def station_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", station_key(name).lower()).strip("-")


def load_station_catalog(path: str | Path, *, expected_count: int) -> StationCatalog:
    source = Path(path).resolve()
    raw = source.read_bytes()
    try:
        document = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ContractError(f"station catalog: invalid JSON in {source}: {error}") from error
    root = require_fields(document, {"schema_version", "source", "stations"}, "station catalog")
    if root["schema_version"] != 1 or type(root["schema_version"]) is not int:
        fail("station catalog.schema_version", "expected integer 1")
    provenance = require_fields(
        root["source"], {"kind", "derived_from", "reviewed_on"}, "station catalog.source"
    )
    if exact_str(provenance["kind"], "station catalog.source.kind") != "reviewed_station_page_registry":
        fail("station catalog.source.kind", "unsupported registry kind")
    exact_str(provenance["derived_from"], "station catalog.source.derived_from")
    reviewed_on = exact_str(provenance["reviewed_on"], "station catalog.source.reviewed_on")
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", reviewed_on) is None:
        fail("station catalog.source.reviewed_on", "expected YYYY-MM-DD")
    if type(root["stations"]) is not list:
        fail("station catalog.stations", "expected array")
    if len(root["stations"]) != expected_count:
        fail(
            "station catalog.stations",
            f"expected exactly {expected_count} records, got {len(root['stations'])}",
        )

    stations: list[CatalogStation] = []
    names: set[str] = set()
    slugs: set[str] = set()
    assigned_codes: set[str] = set()
    titles: set[str] = set()
    for index, value in enumerate(root["stations"]):
        context = f"station catalog.stations[{index}]"
        fields = {"name", "codes", "catalog_status", "sgwiki_title"}
        if isinstance(value, dict):
            fields.update(value.keys() & {"effective_from", "opening_exits", "provisional_layout"})
        row = require_fields(value, fields, context)
        name = exact_str(row["name"], f"{context}.name")
        key = station_key(name)
        slug = station_slug(name)
        if key in names or slug in slugs:
            fail(context, "duplicate station identity or slug")
        names.add(key)
        slugs.add(slug)
        codes = string_list(row["codes"], f"{context}.codes", nonempty=True)
        invalid = [code for code in codes if STATION_CODE.fullmatch(code) is None]
        if invalid:
            fail(f"{context}.codes", f"invalid station codes {invalid}")
        expected_codes = station_codes_for_display(codes, context=f"{context}.codes")
        if list(codes) != expected_codes:
            fail(
                f"{context}.codes",
                f"expected system-map display order {expected_codes}",
            )
        repeated_codes = sorted(set(codes) & assigned_codes)
        if repeated_codes:
            fail(f"{context}.codes", f"codes assigned to multiple stations {repeated_codes}")
        assigned_codes.update(codes)
        catalog_status = exact_str(row["catalog_status"], f"{context}.catalog_status")
        if catalog_status not in {"v1_baseline", "operator_addition_requires_review", "provisional_opening"}:
            fail(f"{context}.catalog_status", f"unsupported value {catalog_status!r}")
        title = exact_str(row["sgwiki_title"], f"{context}.sgwiki_title")
        if title in titles or not title.endswith(" station"):
            fail(f"{context}.sgwiki_title", "must be a unique SgWiki station title")
        titles.add(title)
        if station_key(title) != key:
            fail(f"{context}.sgwiki_title", "title does not identify the configured station")
        effective = None
        if "effective_from" in row:
            stamp = exact_str(row["effective_from"], f"{context}.effective_from")
            try:
                effective = date.fromisoformat(stamp)
            except ValueError:
                fail(context, "invalid effective_from date")
            if effective.isoformat() != stamp:
                fail(context, "effective_from must use YYYY-MM-DD")
        opening = None
        if "opening_exits" in row:
            if effective is None:
                fail(context, "opening exits require an effective_from date")
            opening = validate_opening_exits(row["opening_exits"], slug, codes, effective)
        provisional = None
        if ("provisional_layout" in row) != (catalog_status == "provisional_opening"):
            fail(context, "provisional layout and provisional_opening status must appear together")
        if "provisional_layout" in row:
            if not opening:
                fail(context, "provisional layout requires a pinned opening inventory")
            provisional = validate_provisional_layout(row["provisional_layout"], slug)
        stations.append(CatalogStation(name, codes, catalog_status, title, effective, opening, provisional))
    return StationCatalog(source, tuple(stations))


__all__ = [
    "CatalogStation",
    "STATION_CODE",
    "StationCatalog",
    "STATION_CODE_DISPLAY_ORDER",
    "load_station_catalog",
    "station_codes_for_display",
    "station_key",
    "station_slug",
]
