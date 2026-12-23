# Review a directed interchange seed

Use a lawfully held, unchanged CSV export of the [community spreadsheet](https://docs.google.com/spreadsheets/d/1e-Tuf6rHBFsgsuFN7XqbFL8ec_vdRjQw/edit).
The [2022–23 survey protocol](https://www.reddit.com/r/singapore/comments/10wkygf/mrt_map_with_transfer_timing/) describes fast unobstructed walks rounded to ten seconds.
**Private research only.** Production and redistribution rights are unconfirmed. Keep the CSV and any reports outside the checkout. Never upload them or use them as release inputs.

From the Rail root with the project dependencies installed, set `SURVEY` to the external file path.
The tool reads the working Stage 1 and 2 comparison baselines and prints JSON to stdout. It fetches and saves nothing.

```sh
PYTHONPATH=src python3.13 -B -m scripts.vet_interchanges "$SURVEY"
# Compare against an earlier private stdout capture, keeping the original intact.
PYTHONPATH=src python3.13 -B -m scripts.vet_interchanges "$SURVEY" --previous "$PRIOR"
PYTHONPATH=src python3.13 -B -m unittest tests.test_vet_interchanges
```

The SHA-256 pin, six columns and 72 directions follow Oculis `Tools/Research/StationTransferCalibration.py`. Invalid inputs fail. A successful run only means a report was generated.
Keys are `station/from/to`. CE1 and CE2 map to CC34 and CC33. Each binding identifies the CSV record (header is 1) and full candidate stop groups. Suffixes cannot establish physical platform letters or individual walks.

- **unseeded_review** lists additional directed pairs of used GTFS stop groups with no spreadsheet timing. Review these when an interchange opens or changes. It is not a list of proven passenger connections. Keep structural estimates until separately vetted.
- **proposed** gives a historical movement seed for human review. Verify both directions independently, including fare boundaries, current detours and platform-specific walks.
- **withhold** covers unjoined or ambiguous identities, grouped platforms, split levels, known island or layout changes, cross-platform cases and Expo/Woodlands controls.
- **re_review** suppresses a previously comparable timing on network, layout, service, stop group, survey or experiment drift. Earlier flags stay open. Stage digests and service date give context. Exit-only and timetable-only changes do not reset walks. See [Rail timing guards](infrastructure-watch.md#generate-the-timing-worklist).

By default there is no adjustment. Optional `--experimental-offset-s` accepts 35, 40, 45 or 50 for sensitivity checks from Oculis `Docs/Reviews/Journey-station-calibration.md`. These small-sample offsets can lead to early departures. No universal correction is supported. The separate 60-second boarding margin and wait are excluded from both walks. No result approves a route, weight or release.
