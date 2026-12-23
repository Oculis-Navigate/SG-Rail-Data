# Station changes and timing reviews

**22 Dec 2026 local maintenance check.** Integrated the watch / timing review with upstream `c3bef82` without changing the opening policy. Config, audit (70 decisions / 354 records), watch inputs and all 244 tests passed. Initial integration failed because the routing-note fixture returned empty bytes for a baseline now read by the upstream opening check; isolated that unrelated check in the fixture, not the builder. Live `scan` on the 187-station local reference returned **review required** (55 signals, zero failed). SBS index added a Bus item about 30/51/655. [Orchard](https://sgwiki.miraheze.org/w/index.php?diff=42935&oldid=42689) and [Raffles Place](https://sgwiki.miraheze.org/w/index.php?diff=42922&oldid=42692) added map data. Compared the new `|exit=` map coordinates by exact MRT label against the stable `data-v2026.12.17.1` GeoJSON. Both cover 13/13 labels. Approximate discrepancies over 20 m: Orchard 4 (31.5 m), 8 (24.7), 1 (20.2); Raffles Place J (53.1), E (36.5), G (36.2), D (22.0). Check whether these are different street contacts, linked properties or mapping errors in a reviewed collection; page edits alone do not move entrances or change timing. No reference acknowledgement, sign-off or hosted activation. The current stable public release remains the 184-station inventory.

A page edit is a lead. A different pin is not evidence that a passage moved. Do not change a walking time, mark an exit open or claim a step-free path from a monitor result.

**23 Dec 2026 · stable inventory check.** Against the 184-station `c3bef82` baseline, the public scan received 55 signals with zero failed sources. Review Dhoby Ghaut, Orchard, Raffles Place and the SBS notice index. The separate 187-station preparation above does not change the release inputs in this branch. No review disposition or promotion implied.

## Maintenance inbox integration

After activation on `main`, the [Journey maintenance inbox](https://github.com/Oculis-Navigate/SG-Journey-Data/blob/main/MAINTENANCE.md) checks the scheduled scan and issue delivery. Rail keeps the primary issue. On a changed finding it mentions `RAIL_MAINTAINER` or `DATASET_MAINTAINER` (login or `Oculis-Navigate/team`, without `@`; default `Oculis-Navigate/dataset-admins`). Verify membership, notifications and Issues write permission. The issue links up to 25 reviewed station IDs to the [walking evidence index](https://github.com/Oculis-Navigate/SG-Journey-Data/blob/main/walking-evidence.md); see the scan summary for the full list. An absent section is a gap, not evidence that a path is safe. Unmapped notices still require triage. Names from the live web are not used as issue addresses or station IDs.

Journey separately compares the verified stable releases after publication; it lists matching directional clips for changed approaches, and all station clips for a changed layout. This is a backstop, not a substitute for checking announced changes before they take effect. Neither workflow signs off, automatically re-times walks or publishes assets.

## Daily checks

**SgWiki stays local.** Hosted HTTP 403 is expected, not a source outage. GitHub Actions never requests SgWiki in this watch. For a revision check run the full `scan` locally. It compares page IDs, revisions, titles and redirects in batches of 40. It cannot discover every new page or change. For actual dataset updates, [collect and review locally](dataset-releases.md#local-review-including-the-first-release), prepare the normalized `changesets/<version>/sources/sgwiki` and `sgwiki-mapdata` snapshots with the existing dataset tools and submit the complete changeset by PR. CI verifies those inputs offline. Never commit a raw download or upload a local run directory. Replaying a snapshot is not monitoring live wiki edits.

`Watch station infrastructure` runs at 06:17 Singapore time on upstream `main`, on relevant pushes and by manual dispatch. It checks the public operator signals and age reminders below. The read-only scan does not use DataMall or save pages, images or run directories. A separate job (Issues write, contents read) keeps an operator review thread and separate dated opening threads. It reads only the isolated notifier script at the upstream workflow commit, not code or text from a notice or PR. It never closes the issue or approves anything. A failed job means **read the summary or log**. An unchanged outstanding finding stays red, without a new daily comment. A broken scan is not a clean result.

| Signal | Checks | Limits |
|---|---|---|
| [SBS station directory](https://www.sbstransit.com.sg/Service/TrainInformation?Station=NEW&TrainLine=DTL) | Discover DTL and NEL inventories, select every station, compare exit and lift sections, other facilities and embedded map hashes | Not SMRT station plans, live lift availability or LRT directories. A new image encoding may also change a hash. |
| [LTA](https://www.lta.gov.sg/content/ltagov/en/newsroom.html), [SMRT media](https://www.smrt.com.sg/news-publications/newsroom/media-releases/), [SMRT service](https://www.smrt.com.sg/news-publications/newsroom/service-announcements/), [SBS](https://www.sbstransit.com.sg/news) | All linked headline/URL pairs on the watched indexes, including non-rail news. Recent changed headlines in local JSON. | Not every notice archive, in-place article edit or unannounced work. A rolling index can lose old links. |
| Age | Remind after 90 days from the baseline service date or public reference observation. Flag provisional layouts from their service date. | Not a live GTFS check. Never infer activation from the date alone. |

**Enable once:** merge the workflow, scripts and monitoring reference together. Enable Actions and Issues, allow the notification job to write issues, verify CODEOWNERS and required CI on `main`. Dispatch on `main`, check the run summary and the bot thread, and subscribe a named maintainer to both. Verify failure notifications too. Have an independent calendar or uptime monitor check for a completed scan within 36 hours; a job cannot report its own missing schedule. GitHub can delay or disable schedules. If there is a gap or a runner is blocked, run locally and check notices covering the entire gap. Do not add a DataMall secret to Actions.

```sh
uv run --frozen python scripts/watch_rail.py validate   # offline inputs only
uv run --frozen python scripts/watch_rail.py scan --operators-only  # same scope as Actions
uv run --frozen python scripts/watch_rail.py scan       # local: includes SgWiki revisions
```

`scope=operators_only` means zero SgWiki page requests, not zero wiki changes. `scope=full_local` includes the station revision check; only this mode can prepare a candidate monitoring reference. Exit 0 = no monitored difference within scope; 2 = inspect findings; 1 = incomplete or invalid. The workflow also reports timeouts and setup failures. The GitHub summary links to affected pages. For a remote check, `gh run view RUN_ID --log | grep '"stations_expected"'` shows the coverage counts, failed source IDs, error types and HTTP status (if any), changed keys and station IDs. An incomplete scan can still find a real change. Check every missing source separately; do not accept a partial snapshot. Untrusted headlines are not interpolated into Markdown or shell commands.

## Passenger opening reviews

Look for **[Rail] New infrastructure** in [Rail issues](https://github.com/Oculis-Navigate/SG-Rail-Data/issues). The scan checks the entire visible LTA index (headlines and synopses) and visible SMRT/SBS headlines for dated rail opening language, independently of the recent-headline list or a refreshed reference. The initial SMRT service fingerprint covers 12 items observed on 23 Dec 2026. The older reference date and every existing fingerprint remain unchanged.

- **Announcement:** one checklist per Singapore service date, even for multiple sources. Confirm the scope, exact opening time and first trains. Follow [local review](dataset-releases.md#local-review-including-the-first-release) for **all stations** using the opening service date. The public `scan` is not this collection. Pin the approved base, run both stages, then generate the [impact report](#generate-the-timing-worklist) using the same candidate code that collected the run. Do not bypass an incompatible schema.
- **Final three days:** repeat full local collection and comparison, including previously unchanged stations. A first detection during this window includes the reminder immediately. **Opening day:** confirm actual service and both release gates. Reminders catch up on the next scan through seven days after the date. An incomplete scan cannot establish withdrawal. A missing or revised lead warrants a hold and manual recheck; a new date gets its own issue. Cross-link superseded dates and close manually. No automatic approval, publishing or closing.
- **Review:** address approaches, physical transfers and service bindings separately. Submit reviewed normalized inputs and evidence by PR, verify offline, then follow [opening promotion](dataset-releases.md#prepare-a-network-opening-in-advance). Rebuild Journey against the exact promoted Rail generation; link the qualification and check effective times. Preserve the hidden first-line marker when editing tasks. The bot appends reminders and evidence changes, never resets boxes. Closing stops unchanged reminders; changed evidence can still receive a comment.
- **Limits:** detection needs an explicit day, English month, year and recognized opening phrase. Preview, ambiguous and undated announcements, article/PDF changes and postponements require human review. The general thread still reports index changes even when no opening is recognized. Escalate a missed opening manually using the same steps. Map or user reports call for targeted checks. After 90 days from the baseline service date, the general thread asks for full local collection even without news. There is no scheduled SgWiki client.

Example: the [4 November LTA notice](https://www.lta.gov.sg/content/ltagov/en/newsroom/2026/11/news-releases/tel5-dtl3e-passenger-service-26-dec-2026.html) dates TEL5/DTL3e to **26 December**. The known notice has a reviewed display label and links to the [noon minimum](dataset-releases.md#tel5-and-dtl3e-26-december-2026). Unfamiliar dates link to the publisher for scope verification rather than guessing station names. The notice does not identify Dhoby Ghaut; the full-network comparison does.

## Resolve a finding

1. Record the exact page/revision, signed exit or platform, notice date, effective window and evidence in the issue. Preserve disagreements and temporary diversions. A disappearing signal does not resolve an open finding. For operator notices that never reach SgWiki, open a named follow-up immediately; do not wait for a baseline diff.
2. Check operator plans/notices and the actual walk. If construction is announced, set a reminder before the effective date and check again after opening. Verify closures, alternate directions, fare boundaries, hours, vertical links and accessibility separately.
3. For a Rail change follow the [local collection and audit process](dataset-releases.md). Check the [latest authorized train ZIP](rail-network-fingerprint.md) locally on refresh, including before an opening. A physical mismatch needs review, not a bulk pin update. Record the base Git commit **before** replacing any baselines. Preserve original failed comparisons; fix or review their causes before using a complete pair. Do not edit finished runs.
4. For an operator-only change, compare `scan --snapshot <new-temporary-path>` with `monitoring/public-signals.json`. A review exit 2 can still produce a candidate. Inspect every changed field; no snapshot on collection failure. Only after triage, propose the compact reference and links to every disposition in a normal reviewed PR. Never copy it blindly to clear a red check. This reference is change detection, not verified station data. It cannot acknowledge a wiki revision, reset the local collection reminder or bypass release approval.
5. Re-scan. Close the thread only after all outstanding work is resolved or transferred to tracked follow-ups with owners and dates. For the general operator thread, closing with an unchanged alert will cause a new issue next run. Dated opening threads use the separate policy above.

## Generate the timing worklist

```sh
# Compare an older reviewed commit with a complete retained run or the proposed working baselines.
uv run --frozen python scripts/watch_rail.py impact --base <prior-commit> --run runs/<run-id>
uv run --frozen python scripts/watch_rail.py impact --base <prior-commit>
uv run --frozen python scripts/watch_rail.py guards --base <reviewed-commit>
```

`impact` returns review-only JSON, never a release. Exit 2 for routing work, changed service bindings, page revisions or an outstanding run review. Exit 1 for unusable stages. This supplements both normal change reports; it does not replace them. Comparing a commit to itself cannot detect an already merged change. For an existing candidate use its `candidate.json` base.

- `@network`: reconcile the physical GTFS fingerprint separately, even when no station row explains it. Do not waive the network compatibility check.
- Layout, station or platform-stop changes: compare `before` and `after`, recheck the directed stop pairs and **both ways** between affected exits and platforms, plus bus links. Include negative tests for removed, closed and infeasible links. These pairs include same-line reversals; they are test candidates, not inferred connections. Never infer a physical platform letter from a GTFS suffix.
- Exit-only change: recheck just the listed approaches. Even a sub-metre move is visible. A new destination or map coordinate may require a different outdoor attachment, not a new platform walk.
- `check_service_bindings`: verify stop, heading and line mapping and replay affected departures. A changed terminus alone does not invalidate measured walking time. Timetable trip IDs, landmark-only edits and evidence row positions do not trigger layout retiming.

For releases after `2026.12.17.1`, `dataset.py prepare` adds `Routing ...` keys to the normal explanation form. `notes` and `verify` recompute them from the immutable base and candidate, including exact change hashes. Each needs a new applicable sign-off, a locator (`https://`, `audit/`, `reports/` or `changesets/`) and one prefix:

- `Retest:` identify the old measurements to withhold, the affected directions and tracked Journey work.
- `Verified:` explain why the evidence still applies and cite the check.
- `Withdraw:` identify the obsolete path, removal and negative test.

The script checks structure, not truth. These are dispositions of **Rail facts**, not permission to ship new Journey costs. Do not sign off on behalf of a reviewer. No published package or production schema is changed by this tool.

## Calibrate in Journey, not Rail

[Interchange seed review](interchange-seeds.md) checks the external historical survey against those Rail facts, withholds ambiguous directions and identifies new stop groups lacking measurements. It does not publish the survey or apply any fitted offset. On 23 December the exact 72-row export joined to the local 26 December baseline: 44 proposals, 28 withheld, Sungei Bedok DT37 ↔ TE31 unseeded in both directions. No reviewer approval implied.

Store the exact Rail release, station ID, directed physical endpoints, layout guard and service binding guard alongside each measurement. For access use the scoped exit and its approach guard too. `guards` exports these identities; it does not install enforcement in another repository. Revalidate missing or changed guards. Separate a binding change from a changed path. A matching hash cannot overrule an operator closure or a newly reported detour.

- Time alighting threshold → target platform separately from waiting, and signed exit threshold → platform separately from outdoor walking. Record actual door, direction, fare gates, escalator/lift route, crowding and effective layout. For videos record URL and timestamps, distinguish upload date from travel date, reject cuts and unclear endpoints. Seek repeated walks from independent sources.
- Hold out an independent sample. Compare signed and absolute error by direction, first feasible train and newly too-early choices with the same boarding reserve. Test both directions, peak, last train, a slower walk and accessible variants separately. Replay full affected itineraries and nationwide controls. Do not shorten a transfer on a single fast clip or when earlier choices violate the reserve.

## First local check · 22 December 2026 SGT

Public reference: 35 DTL + 17 NEL pages (50 stations), three headline indexes. No raw footage or pages retained. These are initial fingerprints, not sign-offs. Against `a82bc71` the public scan flagged [Dhoby Ghaut](https://sgwiki.miraheze.org/index.php?oldid=42690&diff=42909), [Orchard](https://sgwiki.miraheze.org/index.php?oldid=42689&diff=42935) and [Raffles Place](https://sgwiki.miraheze.org/index.php?oldid=42692&diff=42922). The latter two still differed against the local opening candidate. Inspect new map markup and Orchard Exit 11 wording; do not assume construction.

The retained `20261217T065127Z-dec-replay` compared cleanly to `a82bc71`. `20261218T075146Z-opening-approved` (service day 26 December, **not a release**) gave a network review, Bedok South, Sungei Bedok, Xilin and Dhoby Ghaut A–G (pins moved 7.77–55.58 m). All 184 shared layout guards stayed equal; 61 service bindings changed. Recheck actual platform assignments and new access paths at opening, especially the provisional Sungei Bedok interchange. No deployment, operator confirmation or transfer-time acceptance is implied.

Local checks: 242 tests passed, config and audit validation passed, `actionlint` passed. Scans repeated against the opening working tree reproduced the initial operator/notice reference byte-for-byte; final scan returned 2 for Orchard and Raffles Place with no source failures. Tested issue create, deduplication and update with a simulated GitHub CLI; verify real runner access, schedule and notifications after merge.
