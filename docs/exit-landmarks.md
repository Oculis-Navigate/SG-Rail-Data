# Reviewing exit landmarks

`destinations` identifies the exit label or destination. `nearby_landmarks` is a separate Stage 1 list of reviewed nearby places. Neither proves a walking connection, step-free access or the best exit. Stage 2 remains a coordinate product. The existing Tanjong Pagar D decision retains its exact revision/row checks and legacy destinations. Old snapshots without POI markup replay without creating new fields.

## First pass

Collect as described in [dataset releases](dataset-releases.md). Retain the raw run locally. Even when another Stage 1 rule blocks the pipeline, a complete SgWiki snapshot can be inspected against **existing** approved station and exit identities:

```sh
uv run python scripts/review_landmarks.py runs/<id>/sources/sgwiki/snapshot.json \
  --output runs/<id>-landmark-worklist.json
```

Use a new output path each time. The tool does not fetch webpages, write decisions, or edit the run. It reads only the POI column selected by header. The snapshot records a cell digest, visible fragments, linked fragment indices and unexpected markup, not executable HTML. Commas inside links, balanced groups and quotes stay in the name. Blank cells are not names. Empty list entries, malformed delimiters, suspicious separators and unexpected markup need review. Keep the original row and flags even if the suggested answer is clear.

Use the SgWiki row for the nearby association. Check questionable names with the organisation itself and compare exit guidance with the operator. A guide recommending another exit, or a school naming only the station, does not by itself invalidate a nearby association. Do not drop or move a landmark on that basis. Check specific evidence of a closure, merger, relocation or mistaken identity separately. Leave a case unresolved if the row or place still cannot be identified. Record the evidence and recommendation separately. See the [first pass](../reports/2026-12-15-landmark-first-pass.md) and its JSON. To check that a first pass accounts for the whole worklist, add `--check-triage reports/<first-pass>.json`. This checks coverage and guards, **not** truth or authorization.

## Decisions and later updates

- Review by `station-id/MRT:label`, `station-id/LRT:label` or `station-id/SHARED:label`. The guard covers codes, station/page and scoped exit identity, source labels and scopes, verbatim rows, header, linked fragments and markup. Page revision alone and table row numbering do not change the guard. Other revision-pinned rules still apply.
- A proposed `landmark_reviews` object in `config/stage1-reviewed-decisions.json` maps keys to `{guard, action, names, evidence}`. `accept` requires the exact unflagged parse. Use `merge` for a legitimate comma in a name, `split` for fused names, `correct` for other reviewed changes and `exclude` for a reviewed empty list. Cite source revisions, independent checks, limitations and original findings in the audit evidence. Do not copy unresolved cases into the decisions.
- Follow the [audit runbook](../audit/README.md). For the first addition, target the whole existing decisions document (empty JSON pointer) with the proposed new field. Later batches can target `/landmark_reviews` as a whole. Packaging checks for an effective approval of that exact batch. A draft, a passing parse or an unrelated sign-off is insufficient.
- An empty nearby cell does not carry earlier place names forward. A place that moves into the exit label remains a direct destination. Keep nearby names that the new source still lists.
- Unchanged reviewed rows need no new landmark decision. New, changed, removed or no-longer-matching rows block publication. Retire old rules explicitly when an exit or cell disappears. Never silently migrate an exception. If Stage 1 requires semantic review, the pipeline retains the reports and defers coordinate resolution.
- Keep failed attempts and replays. `scripts/dataset.py prepare` groups identical original findings with their run IDs for matching dated snapshots in both run roots. It also retains failed map collection attempts matching the first three snapshots. Use `--finding-run <path>` for matching runs archived elsewhere. Private exception text stays local; the candidate includes the error type and message digest. Explain the actual issue with public-safe evidence in the review. Follow the ordinary baseline, replay and protected promotion procedure.
