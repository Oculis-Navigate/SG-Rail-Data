# December review · 17 December 2026

## Changes

The owner approved the outstanding coordinate and track selections. [Candidate 2026.12.17.1](../changesets/2026.12.17.1/changes.md) uses the **15 December** inventory. This supersedes the pending status of the [original exit review](2026-12-15-stage2-first-pass.md) and [original track review](2026-12-16-stage3-first-pass.md). It does not change their findings. No publication or tag change.

- No stations or exits added or removed. D-056 still covers 184 stations and 614 exits. All 614 exit positions are distinct.
- D-061: 41 moves including Outram Park 2, six holds (Bugis D/E/F/G and Kent Ridge D/E), 89 unchanged renewals, 162 source-only map revisions and 316 unaffected exits. Remove the 41 competing fallbacks, not the underlying evidence. No inferred physical relocation dates.
- D-062: 19 changed shapes (9 SKLRT, 7 PGLRT, 2 NSL and 1 DTL); all 264 other ways unchanged. No changed membership. The release builder uses the separate D-063 manifest, never the comparison preview.

## Evidence

[Exit comparisons](2026-12-15-stage2-first-pass.json) · [Selected sources and guard changes](../audit/evidence/2026-12-17-stage2-selection.json) · [OSM way IDs, versions, relations and timestamps](../audit/evidence/2026-12-17-stage3-geometry.json) · [Asset and inventory digests](../audit/evidence/2026-12-17-stage3-release.json) · [Original findings across 15 runs](../changesets/2026.12.17.1/findings.json). The OSM discovery timestamp is 15 December 21:21:14 UTC; retrieval was 16 December in Singapore. © OpenStreetMap contributors, [ODbL](https://www.openstreetmap.org/copyright).

## Human decisions

[Owner instruction and scope](../audit/evidence/2026-12-17-authorization.json) · [Sign-offs](../audit/signoffs/2026-12-17.md). D-059 / S-104–105 carries forward Bugis D/G and Kent Ridge E. D-060 / S-107–108 replaces the trusted imports after retiring D-045. D-061 / S-110 replaces D-051. D-062 / S-112 replaces D-028. D-063 / S-114 replaces D-052 for the exact release asset. No sign-off on the separate passenger evidence or GitHub deployment is implied.

## Validation

- Run `20261217-december-reviewed` replayed `20261215T122138Z-landmarks-recollect` with service date `2026-12-15`. No Stage 1 or 2 changes or findings against D-056 and D-061. The earlier pre-promotion run `20261217T065127Z-dec-selection` still records the 41 moves and 203 changed map revisions.
- `network build-preview --replay-reviewed-osm` with the retained train ZIP: 26/26 relations, 434 distinct OSM stop nodes matched, 216/216 proximity checks and 427/427 physical pairs. No override, no missing stop, no geometry change against D-062. The preview remains nonpublishable. CC32 → CC33 → CC34 have reverse-order evidence only; no inference of service direction.
- `sg-rail-station-data config validate`, `sg-rail-station-data audit validate`, `python -m unittest discover -s tests -q` (206 passed), and `python scripts/dataset.py verify 2026.12.17.1` passed. No pending audit decisions. The candidate is local; admin PR review and protected promotion are separate.

## Passenger guidance · separate local changes, not part of the candidate

The [interchange report](2026-12-16-interchanges.md) retains the conflicting sources, recordings, links and limitations. The native Oculis and SG-Journey-Data working trees now handle the following cases without changing the rail input or rewriting the timetable:

| Location | Local handling and evidence still needed |
|---|---|
| Expo CG1 | Keep the physical sign headings, but don't attach EWL times to letters or give a letter in Journey. All 218 departures remain available by destination. Confirm the 05:36:59 exception and the regular boarding faces with the operator before assigning letters to trips. DTL unchanged. |
| Sam Kee and Coral Edge | Qualify only the three conflicting signs in passenger copy. Sam Kee 1 → Punggol; 2 → Teck Lee. Coral Edge 2 via Riviera, not Cove. Retain the raw source row for comparison. |
| Choa Chu Kang | Board on 1/2. Treat grouped 3/4 as alighting only. Do not infer the arrival face from a return trip’s boarding ID. The lift option and conditional re-entry advice are independent. |
| Tanah Merah EW4 | Platform A ↔ D/E requires the L1 concourse. The first local correction used two floor transitions, 120 s instead of 60 s, on four of 722 directed edges. The owner subsequently chose a **150 s planning allowance** for A ↔ D/E. No adjustment to F. Rebuild and qualify the Journey graph with a compatible reader before release. |

The app reader used the local D-056 projection and retained timetable offline. 419/434 stop–line pairs have passenger platform associations, down from 421 because of the two deliberately withheld Expo assignments. This is not a claim of 419 field-confirmed directions. Other ambiguous cases remain unresolved. See `native/Oculis/Docs/Reviews/Journey-native-transfers.md` (95 core checks and two hosted regressions) and `SG-Journey-Data/REVIEW.md` (26 tests). No live deployment, field verification, visual or VoiceOver acceptance.

### Online timing check · Tanah Merah and Expo

These are approximate elapsed times in public recordings, not operator minimums or field measurements. They exclude waiting for the next train. The Expo walks start at the arriving train’s threshold, **not** at the start of the video, and end at the last escalator landing. Starting carriage, crowds, filming and edits can affect the results. No lift route was timed.

| Route | Recording and interval (min:sec) | Elapsed | Local Journey estimate |
|---|---|---:|---:|
| Tanah Merah A → D, down to L1 and back up | [2 Jan 2026, 1:02–3:12](https://www.youtube.com/watch?v=YsYCI5WMBYw&t=62s), from the down escalator to the [D landing](https://www.youtube.com/watch?v=YsYCI5WMBYw&t=192s) | ~2:10 | 2:00 |
| Tanah Merah E → F, same island | [3:03–3:12](https://www.youtube.com/watch?v=n_4exXQUY1M&t=183s), alighting to the opposite waiting area only | ~0:09 | 1:00 |
| Expo airport branch → DTL | [Nov 2026, 0:34–4:33](https://www.youtube.com/watch?v=YJKDeWzJ9-M&t=34s) · [Sep 2025, 0:42–3:52](https://www.youtube.com/watch?v=Xv6c6O6sDUQ&t=42s) | ~3:59 · 3:10 | 4:19 |
| Expo DTL → airport branch | [Nov 2026, 0:32–4:38](https://www.youtube.com/watch?v=_lERknGZ7xk&t=32s) · [Sep 2025, 0:35–4:17](https://www.youtube.com/watch?v=PpsP-WJrdqY&t=35s) | ~4:06 · 3:42 | 4:19 |

The Tanah Merah A → D clip starts near the escalator, not at a train door. The two-minute estimate is tight for this example. It does not establish a time for D → A or A ↔ E. The short E → F crossing is not a safe minimum connection time. The four Expo walks are by the same creator; all fit the existing 259 s estimate. The owner subsequently authorized 150 s for the Tanah Merah concourse transfer in both directions. This is a planning margin, not a claim that all four routes were observed. The rail release does not contain Journey timings.

**Expo’s first train is a separate question.** [SMRT Changi Airport](https://journey.smrt.com.sg/journey/station_info/changi-airport/first-and-last-train/) and [SMRT Expo](https://journey.smrt.com.sg/journey/station_info/expo/first-and-last-train/) list 05:31 → 05:36 Monday–Saturday and 05:59 → 06:04 Sundays/public holidays for the connection via Tanah Merah, without a boarding letter. The retained GTFS first return uses `CG2_A → CG1_A → CG_A` in all four service variants; later returns use the B-suffixed sequence. [Expo signs at 4:47](https://www.youtube.com/watch?v=_lERknGZ7xk&t=287s) show A for Changi Airport and B for Tanah Merah. The [first-train video at 7:57](https://www.youtube.com/watch?v=aRwzf7qyUSo&t=477s) shows **Changi Airport** Platform B, not Expo. None establishes the physical Expo face for that first return. Keep times by destination pending operator confirmation or a time-identifiable observation at CG1.
