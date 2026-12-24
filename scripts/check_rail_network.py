#!/usr/bin/env python3
"""Compare a current train ZIP with the already reviewed physical network.

No collection, review decision, baseline mutation or release publication.
Use the reviewed Stage 1 asset from a verified release (or the checked-in
baseline for local comparison). Exact timetable validation remains separate.
"""
import argparse
import hashlib
import json
from pathlib import Path

from sg_rail_station_data.rail_network import LEGACY_BINDINGS, binding_for_reference, fingerprint_archive, fingerprint_valid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage1", type=Path)
    parser.add_argument("candidate_zip", type=Path)
    args = parser.parse_args()
    inventory = json.loads(args.stage1.read_bytes())
    if inventory.get("status") != "complete" or inventory.get("publication_allowed") is not True:
        parser.exit(1, "Reviewed Stage 1 input required\n")
    reviewed = inventory["gtfs"]
    exact = reviewed.get("source_zip_sha256")
    legacy = LEGACY_BINDINGS.get(exact)
    expected = reviewed.get("network_fingerprint") or legacy
    if expected is not None and (not fingerprint_valid(expected) or (legacy is not None and expected != legacy)):
        parser.exit(1, "Invalid reviewed fingerprint\n")
    raw = args.candidate_zip.read_bytes()
    fingerprint = fingerprint_archive(raw)
    digest = hashlib.sha256(raw).hexdigest()
    binding = binding_for_reference(exact, expected, fingerprint)
    compatible = binding == expected if expected else digest == exact
    print(json.dumps({"compatible": compatible, "reviewed_archive_sha256": exact,
                      "candidate_archive_sha256": digest, "reviewed_network_fingerprint": expected,
                      "candidate_network_fingerprint": fingerprint, "reference_binding": binding,
                      "te_label_correction": binding != fingerprint,
                      "action": "no station-data review for timetable-only update" if compatible else "review changed physical topology"}, indent=2))
    return 0 if compatible else 1


if __name__ == "__main__":
    raise SystemExit(main())
