# Exit landmarks — first pass, 15 December 2026

**Draft only. No unresolved landmark rows.** A nearby place is not necessarily a direct exit destination or a recommended walking route. A second guide listing another exit does not invalidate a clear association in the SgWiki table. No exit labels, coordinates or accessibility classifications changed.

## Recheck of the six remaining exit records

| Source | Proposed nearby landmarks | What the evidence resolves |
|---|---|---|
| [Admiralty MRT:A / MRT:B](https://sgwiki.miraheze.org/index.php?oldid=42678) | A: Admiralty Wet Market & Foodcourt. B: Kampung Admiralty. | Both source rows are explicit. [Land Transport Guru](https://landtransportguru.net/admiralty-station/) agrees. [SMRT](https://journey.smrt.com.sg/journey/station_info/admiralty/exits/) lists D and A respectively, not exclusive access. |
| [Bukit Gombak MRT:A / MRT:B](https://sgwiki.miraheze.org/index.php?oldid=42672) | A: Bukit Gombak Sports Hall and Bukit Batok Town Park (Little Guilin). B: Bukit Gombak Stadium and Chua Chu Kang Town Council (Bukit Gombak Branch). | The stadium is also A’s destination and the hall is D’s. The nearby column is separate. [ActiveSG](https://www.activesgcircle.gov.sg/facilities/bukit-gombak-stadium) and [NParks](https://www.nparks.gov.sg/visit/parks/park-detail/bukit-batok-town-park) confirm proximity, not exit preference. Correct the [council and branch spelling](https://www.ccktc.org.sg/contact-us/). |
| [Farmway LRT:A](https://sgwiki.miraheze.org/index.php?oldid=20959) | Outram Secondary School and Sengkang Riverside Park. | The [school](https://www.outramsec.moe.edu.sg/oss-identity-contact-us/) directs visitors to the Anchorvale campus via Farmway. Its Exit B reference is under **bus services**, not LRT walking directions. |
| [Tampines West MRT:A](https://sgwiki.miraheze.org/index.php?oldid=37225) | Jamiyah Home for the Aged (Darul Takrim) and Junyuan Primary School. | [Jamiyah](https://www.jamiyah.org.sg/contact-us/) and [Junyuan](https://www.junyuanpri.moe.edu.sg/about-us/contact-us/) confirm their current addresses. [East View merged into Junyuan in 2019](https://moehc.moe.edu.sg/school-history/school-histories/east-view-pri/). Omit East View as a separate school; do not substitute [Pathlight](https://www.pathlight.org.sg/contact-us/) just because it occupies the former site. |

## Changes proposed

The [machine-readable first pass](2026-12-15-landmark-first-pass.json) covers the 15 December snapshot. Across 184 station pages, 365 nonempty POI rows map to 379 scoped exits at 161 stations. One source row can cover several exits. Tanjong Pagar MRT:D is already covered by D-038 / S-058. Of the other 378 exits:

- 343: keep the parsed names. Of these, 326 rely on SgWiki and context alone and have not been independently verified.
- 29: correct spelling, update a name or filter individual entries. Two more: split fused places. Four: withhold the entire POI cell. This gives **378 proposed records** with 597 exit–name associations, not 597 distinct places.

The 52 annotated records include all exceptions and selected cross-checks. `notes` preserves the parse, locators, findings and parser flags. `holds_before_recheck` retains the previous six holds as history only. `proposals` gives the exact guards and evidence URLs. Operator pages can be dynamic: select the named station and **Exits**. These are web checks, not site visits or proof of accessible routes.

## Evidence highlights

- **Mayflower MRT:6 — keep Mayflower Secondary School.** [SgWiki revision 33904](https://sgwiki.miraheze.org/index.php?oldid=33904) puts the school beside 6 (Blk 256). The next row, 7 (Blk 113), has an empty POI cell. The initial hold came from [Land Transport Guru](https://landtransportguru.net/mayflower-station/) listing the school under 7 (Blk 112). That disagreement does not make the source association ambiguous. The [school](https://www.mayflowersec.moe.edu.sg/contact-us/) and [SMRT](https://journey.smrt.com.sg/journey/station_info/mayflower/exits/) do not specify a preferred school exit.

- **Rechecked omissions:** retain Sri Sivan Temple at Aljunied B, VivoCity at HarbourFront C, Marina Square and the renamed [PARKROYAL COLLECTION Marina Bay](https://www.panpacific.com/en/hotels-and-resorts/pr-collection-marina-bay.html) at Esplanade C, and [Haji Muhammad Salleh Mosque](https://www.muis.gov.sg/community/mosque/mosque-directory/haji-muhammad-salleh--p/) at Prince Edward Road 2. Another exit can also serve the same place.
- **Jurong East A:** retain Science Centre as nearby. The [venue’s walking directions](https://www.science.edu.sg/visit-us/getting-here) use D via Westgate. Exclude [Snow City](https://www.snowcity.com.sg/) because it permanently closed on 30 September 2026, not because of an exit disagreement.
- **Same building, current name:** [Swissotel Merchant Court’s registration](https://www.sgpbusiness.com/company/Swissotel-Merchant-Court-Singapore) and [Paradox Singapore](https://www.paradoxhotels.com/singapore/faq) identify the same hotel at Clarke Quay B. At Telok Ayer B and C, the [PwC Building sale report](https://www.mingtiandi.com/real-estate/finance/dbs-sells-singapores-pwc-building-to-manulife-for-526-mil/) and [Manulife Tower address](https://www.sgpbusiness.com/company/Manulife-Singapore-Pte-Ltd) match at 8 Cross Street. Keep the building, not a claim about a current PwC office.
- [SMRT Tanjong Pagar B](https://journey.smrt.com.sg/journey/station_info/tanjong-pagar/exits/) lists Maxwell Chambers. [SMRT Tampines B](https://journey.smrt.com.sg/journey/station_info/tampines/exits/) lists Tampines Community Plaza. Do not copy the latter to Tanjong Pagar.
- [Jewel](https://www.jewelchangiairport.com/en/getting-to-jewel.html) lists both terminal bridges. Both Changi rows end in a comma and a Skytrain image. Keep one name on each; preserve both parser findings.
- [MOE](https://www.moe.gov.sg/schoolfinder/schooldetail/school-of-science-and-technology-singapore) spells the Dover B school **School of Science and Technology, Singapore**. The comma belongs in the name. In contrast, [SMRT Raffles Place I](https://journey.smrt.com.sg/journey/station_info/raffles-place/exits/) lists two places. [Ascott](https://www.discoverasr.com/en/ascott-the-residence/singapore/ascott-raffles-place-singapore) gives its address as **2** Finlayson Green. Keep One Finlayson Green and Ascott Raffles Place Singapore separate.
- [SMRT Caldecott 2](https://journey.smrt.com.sg/journey/station_info/caldecott/exits/) lists SAVH and Lighthouse School. Preserve the association separately from the school destination.
- The [new Outram Park revision](https://sgwiki.miraheze.org/index.php?oldid=42658) puts SGH in the exit labels at 6 and 7. Do not restore November’s campus lists as current POIs. [SGH](https://www.sgh.com.sg/patient-services/visiting-information) warns of a walkway closure from 6 and says its temporary NDCS route is not wheelchair-accessible. Do not infer an exit’s accessibility from a building name or vice versa.

## Human decisions

None recorded for this draft. It does not change `config/`, the ledger, the approved `2026.11.24.1` baselines or any release. The proposed batch still needs the [review and approval workflow](../docs/exit-landmarks.md).

## Validation and remaining blockers

- `pipeline run --service-date 2026-12-15`: `20261215T121639Z-landmarks-live` stopped at changed Kartographer presentation markup. Retained. After adding a strict second renderer shape, `20261215T122138Z-landmarks-recollect` collected all four snapshots (103 maps, 81 pages without maps). SgWiki snapshot bytes match between attempts. All 184 saved responses reparse to the same exit entries.
- The second run stopped at the Bukit Panjang reviewed bus-exit override. Stop 45009 changed from **A/B** in [36376](https://sgwiki.miraheze.org/index.php?oldid=36376) to **A/D** in [42346](https://sgwiki.miraheze.org/index.php?oldid=42346). This is not a revision-only renewal. No Stage 2 result or release was produced. Other pinned decisions and the dated Stage 3 approval still need review. The offline worklist used the existing approved station identities, not a bypassed production replay.
- `config validate`, `audit validate` and `python -m unittest discover -s tests -q` in the frozen environment passed (192 tests). After rechecking the remaining associations, `scripts/review_landmarks.py --check-triage` covered all 378 pending identities. A separate in-memory worklist check with these proposals and the existing Tanjong Pagar D rule covered all 379 identities with no unresolved items. All nine landmark tests passed. An independent comparison of the saved HTML against the normalized snapshot matched the exit badges, label text and POI cells for all 595 rows (365 nonempty). This checks extraction, not the accuracy of the source or the proposed edits.

```sh
uv run python scripts/review_landmarks.py \
  runs/20261215T122138Z-landmarks-recollect/sources/sgwiki/snapshot.json \
  --check-triage reports/2026-12-15-landmark-first-pass.json \
  --output runs/20261215T122138Z-landmark-worklist.json
```
