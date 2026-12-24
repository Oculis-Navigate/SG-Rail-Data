"""Provisional passenger headings pinned to a reviewed schedule and literal wiki rows."""
from __future__ import annotations

from datetime import date
import re

from .contracts import exact_int, exact_str, fail, require_fields, string_list


KIND = "platform_heading_reviews"


def validate_headings(batch: object) -> dict:
    if batch == {}:
        return {}
    require_fields(batch, {"service_date", "schedule_sha256", "network_fingerprint", "rows"}, KIND)
    day = exact_str(batch["service_date"], KIND)
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        fail(KIND, "invalid service date")
    if day != parsed.isoformat():
        fail(KIND, "use YYYY-MM-DD")
    for key, prefix in (("schedule_sha256", ""), ("network_fingerprint", "rail-network-v1:")):
        if not re.fullmatch(prefix + "[0-9a-f]{64}", exact_str(batch[key], KIND)):
            fail(KIND, f"invalid {key}")
    rows = batch["rows"]
    if type(rows) is not dict or not rows:
        fail(KIND, "expected a nonempty table of GTFS boarding IDs")
    for stop, row in rows.items():
        if not re.fullmatch(r"[A-Z]+[0-9]+_[A-Z]+", stop):
            fail(KIND, f"invalid stop ID {stop}")
        require_fields(row, {"station_id", "codes", "page_id", "revision_id", "source_row", "level",
                             "line_keys", "label", "from_heading", "to_heading"}, stop)
        for field in ("page_id", "revision_id", "source_row"):
            exact_int(row[field], stop, minimum=1)
        for field in ("station_id", "label", "level", "from_heading", "to_heading"):
            exact_str(row[field], stop)
        string_list(row["line_keys"], stop)  # Upper/lower platform captions can lack a line token.
        if stop.split("_")[0] not in string_list(row["codes"], stop, nonempty=True):
            fail(stop, "stop does not belong to the station codes")
        if row["from_heading"] == row["to_heading"] or not row["to_heading"].startswith("Provisional: "):
            fail(stop, "a new heading must be visibly provisional")
    return batch


def apply_headings(stations: list[dict], gtfs: dict, batch: dict) -> None:
    """Only edit normalized output. Never rewrite the input snapshot or infer a stop from a letter."""
    if not batch or gtfs["service_date"] < batch["service_date"]:
        return
    if (gtfs["service_date"] != batch["service_date"]
            or gtfs["source_zip_sha256"] != batch["schedule_sha256"]
            or gtfs.get("network_fingerprint") != batch["network_fingerprint"]):
        fail(KIND, "review platform headings against the changed service day or timetable")
    by_id = {s["id"]: s for s in stations}
    for stop, rule in batch["rows"].items():
        station = by_id.get(rule["station_id"])
        if (not station or station["codes"] != rule["codes"]
                or any(station["source"][k] != rule[k] for k in ("page_id", "revision_id"))
                or sum(stop in m["child_stop_ids"] for m in station["gtfs_matches"]) != 1):
            fail(stop, "platform station, revision or active stop changed")
        matches = [p for p in station["platforms"] if all(
            p[k] == rule[k] for k in ("source_row", "level", "line_keys", "label"))]
        if (len(matches) != 1 or matches[0]["heading_verbatim"] != rule["from_heading"]
                or matches[0].get("provisional") or matches[0]["source_group_label"] is not None):
            fail(stop, "expected one unchanged, ungrouped wiki platform heading")
        # Legacy consumers display heading_verbatim. It is now the literal local
        # review row; keep the original transcription alongside it for comparison.
        matches[0].update(sgwiki_heading_verbatim=rule["from_heading"], heading_verbatim=rule["to_heading"],
                          heading_source=KIND, provisional=True, gtfs_stop_id=stop)
