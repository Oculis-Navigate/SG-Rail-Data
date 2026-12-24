# Physical rail network compatibility

Station/exit/platform reference data and train timetables have different update cycles. `rail-network-v1` gives consumers a deterministic physical-network compatibility check independent of the exact schedule ZIP.

The 24 November 2026 approved archive SHA-256 `7a4f56076869e1c71d4019d34b23cec90fe0137d1a729967c66bfc8c18793d7f` and 6 December broker archive `59357f69cad7fe56a1fb9fbd78f7741d4011e357430713442cc776db6505513c` both produce `rail-network-v1:db607f634ad5447175c4dd1d216db2c71e54bf7d80191868e23e5ece3e3b98b2`. The 1,211 stop rows and 434 used stop/line pairs are identical; actual trips, route patterns, stop times and calendars changed. The approved historical release is not changed. A narrow one-time legacy binding keyed by its exact reviewed archive digest permits migration without republishing station facts. New collected inventories include the optional `network_fingerprint` field, carried through Stage 1 and its normal manifest hash. Older retained inventories replay unchanged.

## Algorithm

Same Python module in SG-Journey-Data; native Oculis has an equivalent Swift implementation and cross-language golden test. Version `rail-network-v1`:

1. Parse UTF-8 CSV with unique IDs in stops/routes/trips, exact FK joins for stop_times; malformed/unknown identities reject. No calendar filtering for fingerprint membership: use **all** trip stop calls, including future/short workings. Actual timetable parser separately validates times/calendars/sequences.
2. Stop records in fixed field order: `stop_id`, `stop_code`, `stop_name`, `parent_station`, `location_type`, `platform_code`, `stop_lat`, `stop_lon`, `wheelchair_boarding`, `level_id`. Missing fields empty. Trim ASCII space, tab, CR and LF. Canonicalize finite decimal coordinate spellings (sign, leading integer zeros, trailing fraction zeros) without rounding or tolerance; e.g. `+01.3000` becomes `1.3`. Keep labels and other values literal.
3. Membership records unique `(stop_id, route_short_name, route_type)` from a call's actual trip/route; no route or trip IDs in record. Distinguish CG/EW and raw line names; no fuzzy alias. Route order, timestamps and calendars intentionally omitted. Duplicate trip/stop calls of the same membership have no effect on physical hash.
4. Encode a row as ASCII `S` (stop) or `M` (membership) plus one decimal UTF-8 byte count, colon, and raw UTF-8 bytes for every field, then LF. Sort complete encoded stop records by byte order, separately sort membership records. Hash bytes `rail-network-v1\n` + sorted stops + sorted memberships with SHA-256. Value `rail-network-v1:<hex>`.

## 24 December 2026 · exact opening label correction

Keep both raw `rail-network-v1` hashes. The 18 December review ZIP `4597ddbe23e7c661df533f5c2c8974dc9c06ede1da0b1c1f9e07225c97bfdef0` uses both `TE` and `TEL`, topology `a68af7b2f488390d14b303f913c1a542975aab0ed5082a711106a8e923e6bddd`. The LTA train schedule retrieved through the public broker on 24 December, ZIP `372c0a1350de8ba38b5b4a0116dd6600fe3b761d5b4407551777f2b1aecc71c6`, uses `TE`, topology `86c6657248a829765aebadb9957e899b470a805b769a3a912ce23c603e79ebd2`.

All 1,233 `stops.txt` rows matched by ID and every field. Join all calls to trips and routes. Replacing only the 58 `TEL` memberships with `TE` in the older set of 496 produces exactly the current 442 tuples; 54 already also have TE membership. All 6,014 calls at the eight extension platforms match by trip, stop, arrival and departure. The six extension service calendars still start on 26 December. The additional EW8_A → EW7_B adjacency belongs only to `SERVICE_WD_EWL_XMAS_EVE`. Do not infer identical timetables, a changed physical map, or first passenger trains from this comparison.

`binding_for_reference` accepts the one-way triple of reviewed ZIP, reviewed network and corrected network only. The raw network algorithm, actual timetable digest, validity window, operating checks and station decisions remain separate. The checker reports both identities; Journey and Oculis use the reviewed identity for their join. No general `TE`/`TEL` rewrite or approval of an unrelated inventory.

## Review workflow

To check the current feed without collecting and re-reviewing SG-Rail-Data:

```sh
uv run python scripts/check_rail_network.py /path/to/verified/stage1-stations.json /path/to/current/GTFSScheduleTrain.zip
```

A match is automatic evidence that *existing reviewed physical identities* remain compatible. Consumers rebind the station alias mapping to the **actual current ZIP hash**; exact trip/date/realtime identity remains separate. Routine timetable-only changes do not need a station-data release or new station review. This is a code/validation change, not a change to the approved baseline, audit or protected publication lane. A physical identity/geometry/line change still rejects the incompatible binding; review the concrete changed facts rather than the complete timetable. No automatic acceptance of moved pins, ambiguous/new platforms or step-free access. A future affected-station-only quarantine is separate work; this initial version fails closed on actual network fingerprint changes.

Future reviewed physical data releases carry the fingerprint in `gtfs.network_fingerprint` via the normal collection and replay. This does not authorize publication, source entitlement, or bypass of existing protections/approvals. SG-Journey-Data can use the current compatible train ZIP for walking graph preparation and exclude its timetable digest from the reusable derived generation identity, with original ZIP hash still recorded as provenance. The native timetable stays current through the Oculis LTA broker, not this repo.
