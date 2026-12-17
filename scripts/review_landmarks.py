"""Make an offline POI worklist, including when a separate station guard blocks Stage 1."""

import argparse
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from sg_rail_station_data.config import DEFAULT_CONFIG_PATH, load_config
from sg_rail_station_data.contracts import fail
from sg_rail_station_data.landmarks import proposal, validate_reviews
from sg_rail_station_data.stage1 import load_reviewed_decisions
from sg_rail_station_data.stage1_semantics import _match_entry_exit, _scopes, _snapshot_records
from sg_rail_station_data.station_catalog import load_station_catalog, station_slug
from sg_rail_station_data.storage import atomic_write_json, read_json


def worklist(records, baseline, decisions):
    """Resolve only already-known exit identities; never infer a new scope or grant approval."""
    stations = {s["id"]: s for s in baseline["stations"]}
    rules = dict(decisions.landmark_reviews)
    result = {}
    unchanged = []
    seen_cells = False
    for record in records:
        name, source = record["name"], record["source"]
        sid = station_slug(name)
        station = stations.get(sid)
        if not station or station["source"]["page_id"] != source["page_id"] or station["codes"] != record["codes"]:
            fail(sid, "review station identity before reviewing landmarks")
        grouped = defaultdict(list)
        for entry in source["entries"]:
            seen_cells |= "landmark_cell" in entry
            for label in entry["labels"]:
                scopes = _scopes(entry["scopes"], sid)
                target = _match_entry_exit(station["exits"], label=label, scopes=scopes, station=name)
                if scopes and not set(scopes) <= set(target["scopes"]):
                    fail(sid, "review changed exit scope before reviewing landmarks")
                grouped[target["id"]].append(entry)
        for exit_id, entries in grouped.items():
            key = f"{sid}/{exit_id}"
            item = proposal(sid, record["codes"], source["page_id"], exit_id, entries)
            if item is None:
                continue
            rule = rules.pop(key, None)
            legacy = decisions.review_acceptances.get(name, {}).get("nearby_landmarks")
            if legacy and exit_id == legacy["exit_id"]:
                if (not rule and source["revision_id"] == legacy["revision_id"]
                        and [e["row_verbatim"] for e in entries] == [[legacy["exit_cell"], legacy["source_cell"]]]):
                    unchanged.append(key)
                    continue
                item["issues"].append("legacy_rule_changed")
            elif rule and rule["guard"] == item["guard"] and (rule["action"] != "accept" or (
                    not item["issues"] and rule["names"] == item["names"])):
                unchanged.append(key)
                continue
            result[key] = {**item, "source": source["revision_url"],
                           "rows": [[e["table"], e["row"], e["row_verbatim"]] for e in entries],
                           "previous": rule, "action": "pending"}
    if not seen_cells:
        fail("landmarks", "snapshot lacks POI header/link evidence; collect fresh sources")
    for key, rule in rules.items():
        result[key] = {"action": "pending", "issues": ["review_retirement"], "previous": rule}
    return {"kind": "landmark_worklist", "publication_allowed": False,
            "unchanged": sorted(unchanged), "items": result}


def check_triage(draft, triage):
    """Validate exact worklist coverage; never turn suggestions into live decisions."""
    if (triage.get("publication_allowed") is not False or triage.get("kind") != "landmark_first_pass"
            or triage.get("already_covered") != draft["unchanged"]
            or triage.get("snapshot_sha256") != draft["snapshot_sha256"]):
        fail("triage", "not a first pass for this snapshot")
    rules = validate_reviews(triage["proposals"])
    holds = triage["unresolved"]
    if set(rules) & set(holds) or rules.keys() | holds.keys() != draft["items"].keys():
        fail("triage", "recommendations and holds must partition the pending identities")
    for key, candidate in draft["items"].items():
        row = rules.get(key) or holds[key]
        if "review_retirement" in candidate["issues"]:
            if key not in holds or row.get("previous") != candidate["previous"]:
                fail(key, "missing source requires review of the old rule")
            continue
        if key in holds and (row.get("status") != "needs_review" or row.get("names") != candidate["names"]):
            fail(key, "unresolved candidate differs from the worklist")
        if row["guard"] != candidate.get("guard") or candidate["source"] not in row["evidence"]:
            fail(key, "stale evidence or source")
        if key in rules and row["action"] == "accept":
            if candidate["issues"] or candidate["names"] != row["names"]:
                fail(key, "cannot accept a flagged or modified proposal verbatim")
        else:
            note = triage["notes"].get(key, {})
            if (not note.get("finding") or note.get("original") != candidate["names"]
                    or note.get("parser_flags", []) != candidate["issues"]
                    or note.get("locator") != [row[:2] for row in candidate["rows"]]):
                fail(key, "explain each exception or hold and preserve the original evidence")
    print(f"First pass: {len(rules)} recommendations, {len(holds)} unresolved. Not an approval.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="sources/sgwiki/snapshot.json from a fresh collection")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check-triage", type=Path, help="Validate an existing first pass against this snapshot")
    args = parser.parse_args()
    config = load_config(args.config)
    catalog = load_station_catalog(config.paths.station_catalog, expected_count=config.inventory.expected_station_count)
    draft = worklist(_snapshot_records(read_json(args.snapshot), catalog),
                     read_json(config.paths.stage1_approved_baseline),
                     load_reviewed_decisions(config.paths.stage1_reviewed_decisions))
    draft["snapshot_sha256"] = sha256(args.snapshot.read_bytes()).hexdigest()
    if args.check_triage:
        check_triage(draft, read_json(args.check_triage))
    atomic_write_json(args.output, draft)
    print(f"{len(draft['items'])} pending; {len(draft['unchanged'])} already covered. Draft: {args.output}")


if __name__ == "__main__":
    main()
