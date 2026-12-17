# Exit coordinates · 15 December 2026 · original first pass

**16 December · Outram Park:** The owner selected [D-058 / S-102](../audit/signoffs/2026-12-16.md) for `outram-park/MRT:2` only. Use [SgWiki 42658, feature 12](../audit/evidence/2026-12-16-outram-park-2.json), `[103.83922, 1.28153]`, instead of the November OneMap point `[103.8389348373492, 1.281675345841593]` (35.583 m). The marker was already selected in the December run. Isolated replay `20261216T110205Z-outram-2-only` removed just that fallback. All exit rows stayed identical, only the corresponding stale guard finding disappeared, and Stage 1 matched D-056. The test still had 128 stale guards and 89 unresolved exits. The live fallback file and D-051 are unchanged.

**Pending batch:** 40 other moves, four holds (Bugis E/F and Kent Ridge D/E), 89 unchanged point renewals and 162 source-only revisions. The selection including Outram 2 and Bugis D/G would give 614 distinct positions. Retire superseded fallback records and replay the approved selection before replacing D-051. No full Stage 2 sign-off or release approval. See the separate [track review](2026-12-16-stage3-first-pass.md).

**16 December · earlier Bugis update:** The owner selected November's Bugis `MRT:D` and `MRT:G` values. [D-055 / S-095, D-056 / S-097 and D-057 / S-099–100](../audit/signoffs/2026-12-16.md) restore the display destinations (Tan Quee Lan Street and Guoco Midtown II) and retain the two points as reviewed overrides. [Evidence and exact values](../audit/evidence/2026-12-16-bugis-d-g.json). The raw December rows and markers are unchanged. D-051 remains the Stage 2 comparison baseline. No other Stage 2 selection or release is approved.

`sg-rail-station-data pipeline run --run-id 20261216T105108Z-bugis-applied --service-date 2026-12-15 --replay-sources runs/20261215T122138Z-landmarks-recollect --no-progress` reproduced D-056 with no changes or findings. No D/G findings or moves remain. Stage 2 still blocks the run: 129 stale revision checks, 89 unresolved positions, and 45 shifts to review (10 over 25 m). The map groups the three selections under **Reviewed**. The original first-pass findings and recommendations below are retained.

[Street map](2026-12-15-stage2.html) · [Exit-level evidence, old and proposed values, revisions and hashes](2026-12-15-stage2-first-pass.json)

## Changes

No approved Stage 2 input changed. No station or exit was added or removed. Compare against `D-051` using the Stage 1 inventory approved in `D-054`. Distances are shifts between recorded points, not evidence of construction or relocation. Effective dates are unknown.

- Renew 89 stale revision checks without moving the points: 75 OneMap, ten reviewed and four supplemental. All match the previous page, station codes, name, exit identity, scope and destinations. Bukit Panjang A/B/D LRT bus links changed, not their identities.
- Of 47 proposed coordinate changes, take 41 current SgWiki markers (33 shifts up to 25 m and eight larger ones). Five are updated map markers. The other 36 would supersede OneMap points. Do not keep competing fallbacks active for accepted map points.
- Keep six earlier pins: Bugis `MRT:D/E/F/G` and Kent Ridge `MRT:D/E`. Renew the existing manual override at Kent Ridge E (`D-043`). Keeping the other five would require new, explicitly approved overrides, not just updated revision checks.
- 162 other mapped points changed source revision only. 316 others have no proposed position or map-revision action.

## Evidence

The [JSON](2026-12-15-stage2-first-pass.json) records coordinates as longitude, latitude. See `reviews` for the exact marker, old and current revisions, external records and review notes. `guards` contains the 131 stale checks. These sets overlap; do not add them. The three **Check first** pins represent two decisions:

| Question | Recommendation and evidence |
| --- | --- |
| Bugis `MRT:D` and `MRT:G` | Keep November. December D falls 0.33 m from the approved G, and December G falls 5.2 m from the OSM D entrance. LTA D is 0.37 m from November D. Neither source establishes a relabelling. See [OSM G](https://www.openstreetmap.org/node/13415193362) and [OSM D](https://www.openstreetmap.org/node/3973548847). |
| Outram Park `MRT:2` | Prefer December, 35.6 m from the approved point and 0.64 m from [OSM 2](https://www.openstreetmap.org/node/1839614173). LTA agrees with November. The [SBS locality map](https://www.sbstransit.com.sg/Service/TrainInformation?TrainLine=NEL&Station=OTP) shows 2 northeast of 1 but is not precise enough to settle the location. |

City Hall `MRT:A/B/C/D` matched Esplanade `MRT:A/B/C/D` exactly in November. This overlap was disclosed in the November review. Each December marker is within 2.5 m of its corresponding City Hall OSM entrance. LTA D differs by about 80 m. Use the corrected station positions, not a claim of surveyed basement entrances. Bugis C serves two levels; the proposed point favors the street entrance. See the [station guide](https://landtransportguru.net/bugis-station/).

The [LTA Train Station Exit dataset](https://data.gov.sg/datasets/d_b39d3a0871985372d7e1637193335da5/view) matched 46 of the 47 shifts by station and exit. © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright): 45 same-label entrance matches in the station areas checked. SgWiki and OSM may share upstream data. No field verification. The LTA record for Bugis H is not a new Stage 1 identity and is not used as an exit here.

### Bugis D/G · 16 December follow-up (not a sign-off)

The [2 December SgWiki edit](https://sgwiki.miraheze.org/w/index.php?diff=42384&oldid=37288) introduced the station map and changed the destination table at the same time. The prior page had no corresponding pair of pins to swap. Our November D came from OneMap and G from OSM. The edit moved “Guoco Midtown II” from G to D and replaced G with “Guoco Midtown (Basement 1)”. This is not evidence of a station renumbering.

- Teh C Gao Siew Dai, October 2026: the [1:00 sign](https://www.youtube.com/watch?v=5q0-yk-NXsc&t=60s) separates D (escalator) from G (ahead). At [1:11](https://www.youtube.com/watch?v=5q0-yk-NXsc&t=71s) a yellow G marks the Guoco Midtown II entrance.
- WanderWalk Tour, filmed 12 October 2026 per the description: [5:40–5:50](https://www.youtube.com/watch?v=aSfXcuP5C2M&t=340s) shows the D escalator followed by the G doorway signed “Guoco Midtown II / Midtown Modern”. These are sign observations, not surveyed coordinates. The recordings predate the December edit.
- [Google Maps](https://www.google.com/maps/search/?api=1&query=Bugis+MRT+Exit+D&query_place_id=ChIJtWnTqBkZ2jERWRPpoj-8UV0) listed D on Tan Quee Lan Street. No distinct G listing surfaced in the limited search. [OSM changeset 176563974](https://www.openstreetmap.org/changeset/176563974) added G as the Midtown Modern connection in December 2025. The LTA points in the first-pass JSON also put D northwest of G. Neither the footage nor the listings exclude a later change.

Recommendation: keep November positions and separately review `D-054` destinations for `bugis/MRT:D` and `bugis/MRT:G`. The current record is unchanged. Sources checked 16 December 2026 (SGT).

## Human decisions

Stage 1: `D-053` / `S-092` and `D-054` / `S-093`. No Stage 2 approval, guard changes, fallback retirements, coordinate edits, baseline promotion or release authorization. The map's proposed layer is not a pipeline output.

## Validation

- `sg-rail-station-data pipeline run --service-date 2026-12-15 --replay-sources runs/20261215T122138Z-landmarks-recollect --run-id 20261215T142323Z-stage1-approved`: Stage 1 identical to the approved file, no changes or findings. Retain the original Stage 2 failure: 131 stale guards and 89 unresolved exits.
- Isolated copy `20261215T142910Z-stage2-guards`: revise the 131 guards only. All 614 positions resolve, including the existing manual override for Kent Ridge E. There are 41 competing sources. `20261215T142910Z-stage2-source-priority` models retiring all 41 competing fallback records. It yields the same coordinates and still requires comparison review. Neither run applies the five additional recommended holds.
- `sg-rail-station-data config validate` and `sg-rail-station-data audit validate` passed. `uv run --offline --frozen python -m unittest discover -s tests -q`: 195 passed. The proposed selection has 614 distinct positions. Replay the exact selected changes before any Stage 2 baseline promotion.
