"""Prepare, review and verify dataset candidates. Run from the repository root."""

import argparse
import json
import re
import shutil
import subprocess
import tempfile
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

from sg_rail_station_data.audit import audit_status
from sg_rail_station_data import routing_impact

BASELINES = [f"config/stage{i}-approved-baseline.json" for i in (1, 2)]
PRODUCTS = ["stage1/stations.json", "stage2/stations.json", "stage2/exits.geojson"]
SOURCES = [
    "lta-gtfs/active-stations.json",
    "lta-bus-stops/snapshot.json",
    "sgwiki/snapshot.json",
    "sgwiki-mapdata/snapshot.json",
]
GEOMETRY_BASE = "config/stage3-approved-geometry-baseline.geojson"
GEOMETRY_RELEASE = "config/stage3-release.json"
GEOMETRY_PRODUCT = "stage3/rail-lines.geojson"
RULES = [
    GEOMETRY_BASE, GEOMETRY_RELEASE,
    *BASELINES,
    "config/stations.json",
    "config/stage1-reviewed-decisions.json",
    "config/stage2-coordinate-ledger.json",
    "config/stage2-reviewed-coordinates.geojson",
    "config/stage2-trusted-onemap-baseline.geojson",
    "config/stage2-trusted-supplemental-baseline.geojson",
]
LEDGER = "audit/decision-ledger.jsonl"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", *args])


def version(value):
    require(re.fullmatch(r"\d{4}\.\d{2}\.\d{2}\.[1-9]\d*", value), "Use YYYY.MM.DD.N")
    date.fromisoformat(value[:10].replace(".", "-"))
    return tuple(map(int, value.split(".")))


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def load(path):
    return json.loads(Path(path).read_bytes())


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


# One explicit, reviewable gap, not permission to silently carry a map
# forward. The release still needs its own inventory, date and asset approval.
EAST_MAP_GAP = {
    "kind": "partial",
    "source_service_date": "2026-12-15",
    "omitted_station_ids": ["bedok-south", "sungei-bedok", "xilin"],
    "unmapped_corridors_both_directions": {
        "DTL": ["expo", "xilin", "sungei-bedok"],
        "TEL": ["bayshore", "bedok-south", "sungei-bedok"],
    },
}
EAST_MAP_NOTICE = ("Partial track map: no physical lines for Expo–Xilin–Sungei Bedok or "
                   "Bayshore–Bedok South–Sungei Bedok in either direction.")


def geometry_bytes(baseline, release):
    """Package physical ways, never a review UI, GTFS timetable or preview flags."""
    from sg_rail_station_data.network_geometry import validate_geometry_baseline
    validate_geometry_baseline(baseline)
    source = baseline["metadata"]
    partial = "coverage" in release
    if partial:
        require(release["coverage"] == EAST_MAP_GAP and source["decision_id"] == "D-062"
                and source["service_date"] == EAST_MAP_GAP["source_service_date"]
                and release["service_date"] == "2026-12-26" and release["decision_id"] != "D-063",
                "Unexpected partial geometry scope or decision")
    elif source["decision_id"] == "D-062":
        require(release["service_date"] == source["service_date"],
                "Do not relabel the December map as complete for a different service day")
    data = {"type": "FeatureCollection", "metadata": {
        "kind": "released_rail_track_geometry", "publication_allowed": True,
        "scope": "Physical track geometry only; not a directional service or routing dataset.",
        "service_date": release["service_date"], "decision_id": release["decision_id"],
        "osm_snapshot_timestamp": baseline["metadata"]["osm_snapshot_timestamp"],
        "attribution": "© OpenStreetMap contributors, https://www.openstreetmap.org/copyright",
        "license": "Open Database License 1.0, https://opendatacommons.org/licenses/odbl/1-0/",
        "baseline_sha256": release["baseline_sha256"],
    }, "features": baseline["features"]}
    if partial:
        data["metadata"]["coverage"] = release["coverage"]
        data["metadata"]["scope"] += " " + EAST_MAP_NOTICE
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def approved_geometry(source, service_date, status):
    release = load(GEOMETRY_RELEASE)
    did = release.get("decision_id")
    require(release.get("publication_allowed") is True and did in status["effective_states"]["approved"],
            "Stage 3 publication requires an effective exact-artifact approval")
    targets = load(f"audit/decisions/{did}.json")["targets"]
    require(any(t["path"] == GEOMETRY_RELEASE and t["pointer"] == "" and t["after"] == release for t in targets),
            "Stage 3 release approval differs from manifest")
    require(service_date == release["service_date"] and digest(source / SOURCES[0]) == release["inventory_sha256"],
            "Stage 3 approval does not cover this GTFS inventory/service date")
    require(digest(GEOMETRY_BASE) == release["baseline_sha256"], "Stage 3 geometry baseline changed")
    baseline = load(GEOMETRY_BASE)
    baseline_id = baseline["metadata"]["decision_id"]
    require(baseline_id in status["effective_states"]["approved"],
            "Stage 3 comparison baseline approval is not effective")
    targets = load(f"audit/decisions/{baseline_id}.json")["targets"]
    require(any(t["path"] == GEOMETRY_BASE and t["pointer"] == "" and t["after"] == baseline for t in targets),
            "Stage 3 comparison baseline differs from its approval")
    raw = geometry_bytes(baseline, release)
    require(sha256(raw).hexdigest() == release["asset_sha256"], "Stage 3 asset hash mismatch")
    return raw


def prior(base):
    names = (
        git("ls-tree", "--name-only", base + ":changesets").decode().splitlines()
        if "changesets" in git("ls-tree", "--name-only", base).decode().splitlines()
        else []
    )
    return max(names, key=version, default=None)


def changes(base):
    """Cover all station fields (including provenance), keyed by stable identity."""
    result = []
    for stage, path in enumerate(BASELINES, 1):
        before = json.loads(git("show", f"{base}:{path}"))
        after = load(path)

        def add(label, a, b, stage=stage):
            fields = sorted(
                k
                for k in a.keys() | b.keys()
                if a.get(k) != b.get(k) or (k in a) != (k in b)
            )
            if fields:
                result.append(f"Stage {stage} {label}: " + ", ".join(fields))

        def rows(label, old, new, stage=stage):
            for key in sorted(old.keys() | new.keys()):
                name = f"{label}/{key}"
                if key not in old or key not in new:
                    result.append(
                        f"Stage {stage} {name}: "
                        + ("added" if key in new else "removed")
                    )
                else:
                    a, b = dict(old[key]), dict(new[key])
                    if "exits" in a:
                        rows(name, indexed(a.pop("exits")), indexed(b.pop("exits")))
                    add(name, a, b)

        def indexed(items):
            return {item["id"]: item for item in items}

        rows(
            "stations", indexed(before.pop("stations")), indexed(after.pop("stations"))
        )
        add("dataset metadata", before, after)
    if Path(GEOMETRY_RELEASE).exists():
        previous = (json.loads(git('show', f'{base}:{GEOMETRY_RELEASE}'))
                    if git('ls-tree', base, '--', GEOMETRY_RELEASE).strip() else None)
        if load(GEOMETRY_RELEASE) != previous:
            result.append('Stage 3 physical geometry publication approval and asset hash')
    return result


def check_exit_review_approvals(status):
    """Each nonempty exit or platform review batch needs an exact effective sign-off."""
    path = "config/stage1-reviewed-decisions.json"
    config = load(path)
    pending = {key for key in ("landmark_reviews", "lift_access_reviews", "destination_reviews", "platform_heading_reviews")
               if config.get(key)}
    if not pending:
        return
    # Only inspect standalone files referenced by validated ledger events. A
    # file named after an approved bootstrap decision is not its audit record.
    approved = set(status["effective_states"].get("approved", []))
    events = (json.loads(line) for line in Path(LEDGER).read_text().splitlines())
    decisions = {event["decision_path"] for event in events
                 if event["decision_id"] in approved and event.get("operation") == "propose"}
    for decision in sorted(decisions):
        for target in load(decision)["targets"]:
            if target["path"] != path:
                continue
            for key in pending.copy():
                if (target["pointer"] == f"/{key}" and target["after"] == config[key]) or (
                    target["pointer"] == "" and target["after"].get(key) == config[key]
                ):
                    pending.remove(key)
            if not pending:
                return
    raise ValueError(f"{sorted(pending)} need effective exact audit approval")


def findings(run):
    """Keep produced reports, including runs stopped before later stages ran."""
    manifest = load(run / "manifest.json")
    rows = []
    for stage in ("collection", "stage1", "stage2"):
        state = manifest["stages"][stage]["status"]
        if state in {"pending", "deferred"}:
            continue
        if state == "failed":
            # Never copy arbitrary exception messages (local paths, URLs) into public notes.
            failure = manifest["failure"]
            rows.append({"stage": stage, "finding": {
                "reason": "stage_failed", "type": failure["type"],
                "message_sha256": sha256(failure["message"].encode()).hexdigest(),
            }})
        if stage == "collection":
            continue
        changes_path, reviews_path = (run / stage / name for name in ("changes.json", "reviews.json"))
        if changes_path.exists() or state != "failed":
            for row in load(changes_path)["items"]:
                rows.append({"stage": stage, "finding": row})
        if reviews_path.exists() or state != "failed":
            for group in load(reviews_path)["groups"]:
                for row in group["findings" if stage == "stage1" else "items"]:
                    rows.append({"stage": stage, "reason": group["reason"], "finding": row})
    return rows


def finding_history(collection, final, extra=()):
    """Follow identical dated inputs across live attempts and replays, not just the last clean run."""
    required = {p.resolve() for p in (collection, final, *extra)}
    paths = required | {f.parent for root in {collection.resolve().parent, final.resolve().parent}
                        for f in root.glob("*/manifest.json") if not f.parent.is_symlink()}
    service_date = load(collection / "manifest.json")["configuration"]["service_date"]
    expected = {name: digest(collection / "sources" / name) for name in SOURCES}
    runs = {}
    for path in sorted(paths):
        m = load(path / "manifest.json")
        # Also retain a failed map collection with the exact preceding three
        # snapshots. It contributes a failure only, never a release input.
        partial = (m.get("stages", {}).get("collection", {}).get("status") == "failed"
                   and not (path / "sources" / SOURCES[-1]).exists())
        names = SOURCES[:-1] if partial else SOURCES
        if not (m.get("pipeline_mode") == "full"
                and m["configuration"]["service_date"] == service_date
                and (partial or m["stages"]["collection"]["status"] == "complete")
                and all((path / "sources" / n).is_file() and digest(path / "sources" / n) == expected[n]
                        for n in names)):
            require(path not in required, f"Finding run does not match collection: {path.name}")
            continue
        run_id = m["run_id"]
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", run_id), "Invalid finding run ID")
        require(m["status"] in {"complete", "review_required", "failed"}, f"Unfinished run: {run_id}")
        require(run_id not in runs, f"Duplicate finding run: {run_id}")
        runs[run_id] = findings(path)
    unique = {}
    for run_id in sorted(runs):
        for row in runs[run_id]:
            key = json.dumps(row, sort_keys=True, ensure_ascii=False)
            origins = unique.setdefault(key, {**row, "run_ids": []})["run_ids"]
            if run_id not in origins:
                origins.append(run_id)
    return sorted(runs), list(unique.values())


def review_keys(base, rows, release):
    # Historical release notes remain byte-reproducible. New releases must
    # increase from the December baseline. No optional manifest bypass.
    routing = []
    if version(release) > version('2026.12.17.1'):
        before = [json.loads(git('show', f'{base}:{path}')) for path in BASELINES]
        report = routing_impact.impact(before, [load(p) for p in BASELINES])
        routing = routing_impact.review_keys(report)
    return changes(base) + routing + [
        f"Finding {i}: {row['stage']} {row.get('reason') or row['finding']['reason']}"
        for i, row in enumerate(rows, 1)
    ]


def activation(candidate, *, promotion_day=None):
    """Optional, review-bound Singapore service day; not the version or collection date."""
    if "effective_from" not in candidate:
        return None  # Historical releases and ordinary refreshes activate on publication.
    value = candidate["effective_from"]
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value),
            "Use YYYY-MM-DD for effective_from")
    day = date.fromisoformat(value)
    require(value == candidate["service_date"], "Replay the opening-day inventory for effective_from")
    require(promotion_day is None or promotion_day >= day,
            f"Cannot promote before {value} (Asia/Singapore)")
    return day


# LTA's 24 November factsheet, paragraph 2 (see docs/dataset-releases.md).
# This is a lower bound on publishing to legacy `latest` consumers, not a
# general rule about first trains, nor evidence that the opening took place.
EAST_OPENING = datetime(2026, 12, 26, 12, tzinfo=ZoneInfo("Asia/Singapore"))
EAST_STATIONS = {"bedok-south", "sungei-bedok", "xilin"}


def check_opening(base, effective, *, now=None):
    """Apply the additional gate only when first adding the opening inventory."""
    def station_ids(doc):
        return {s["id"] for s in doc["stations"]}

    current = station_ids(load(BASELINES[0]))
    if not current & EAST_STATIONS:
        return False
    previous = station_ids(json.loads(git("show", f"{base}:{BASELINES[0]}")))
    if not (current - previous) & EAST_STATIONS:
        return False
    require(EAST_STATIONS <= current, "Incomplete TEL5 / DTL3e opening inventory")
    require(effective is not None and effective >= EAST_OPENING.date(),
            "TEL5 / DTL3e requires an effective_from on or after 2026-12-26")
    require(now is None or now >= EAST_OPENING,
            "Cannot promote TEL5 / DTL3e before 2026-12-26 12:00 (Asia/Singapore)")
    return True


def prepare(v, run, base, collection, finding_runs=(), *, effective_from=None):
    root = Path("changesets") / v
    manifest = load(run / "manifest.json")
    timing = {} if effective_from is None else {"effective_from": effective_from}
    start = activation({**timing, "service_date": manifest["configuration"]["service_date"]})
    require(
        manifest["status"] == "complete" and manifest["data_release_created"] is True,
        "Need a completed final replay after review",
    )
    for baseline, product in zip(BASELINES, PRODUCTS):
        require(
            digest(baseline) == digest(run / product),
            f"{product} differs from reviewed baseline",
        )
    source = run / "sources"
    audit = audit_status(Path.cwd())
    require(audit["status"] == "valid", "Pending audit decision")
    check_exit_review_approvals(audit)
    base = git("rev-parse", "--verify", base + "^{commit}").decode().strip()
    check_opening(base, start)
    previous = prior(base)
    require(not previous or version(v) > version(previous), "Version must increase")
    live = load(collection / "manifest.json")
    require(
        live["configuration"]["source_mode"] == "live"
        and live["stages"]["collection"]["status"] == "complete",
        "Need a complete live collection",
    )
    require(
        live["configuration"]["service_date"]
        == manifest["configuration"]["service_date"]
        and all(
            digest(collection / "sources" / n) == digest(source / n) for n in SOURCES
        ),
        "Final run must replay the reviewed live inputs",
    )
    geometry = approved_geometry(source, manifest["configuration"]["service_date"], audit)
    history, rows = finding_history(collection, run, finding_runs)
    root.mkdir(parents=True, exist_ok=False)
    write(root / "findings.json", rows)
    for name in SOURCES:
        dest = root / "sources" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, dest)
    write(
        root / "candidate.json",
        {
            "version": v,
            "previous": previous,
            "base": base,
            "run_id": manifest["run_id"],
            "service_date": manifest["configuration"]["service_date"],
            **timing,
            "ledger_head": audit["ledger_head"],
            "collection_run": live["run_id"],
            "finding_runs": history,
            "findings_sha256": digest(root / "findings.json"),
            "sources": {n: digest(source / n) for n in SOURCES},
            "products": {**{n: digest(run / n) for n in PRODUCTS}, GEOMETRY_PRODUCT: sha256(geometry).hexdigest()},
        },
    )
    write(
        root / "review.json",
        {
            "reviewer": "",
            "summary": "",
            "evidence": "",
            "signoffs": [],
            "explanations": {key: "" for key in review_keys(base, rows, v)},
        },
    )
    print(f"Complete {root}/review.json, then run notes {v}.")


def notes(root, m):
    start = activation(m)
    opening = check_opening(m["base"], start)
    r = load(root / "review.json")

    def prose(text):
        require(
            isinstance(text, str)
            and text.strip()
            and not re.search(r"\b(TODO|TBD)\b", text, re.IGNORECASE),
            "Missing review text or placeholder",
        )
        return text.strip()

    require(
        digest(root / "findings.json") == m["findings_sha256"],
        "Original findings changed",
    )
    rows = load(root / "findings.json")
    if "finding_runs" in m:
        runs = m["finding_runs"]
        require(runs == sorted(set(runs)) and {m["collection_run"], m["run_id"]} <= set(runs),
                "Incomplete run history")
        for row in rows:
            origins = row.get("run_ids", [])
            require(origins and origins == sorted(set(origins)) and set(origins) <= set(runs),
                    "Missing or unknown finding origin")
    keys = review_keys(m["base"], rows, m['version'])
    require(
        set(r["explanations"]) == set(keys),
        "Review identities differ from baseline diff",
    )
    old = git("show", m["base"] + ":" + LEDGER)
    ledger = Path(LEDGER).read_bytes()
    require(ledger.startswith(old), "Ledger history changed")
    events = [json.loads(line) for line in ledger[len(old) :].splitlines()]
    signoffs = [
        e["event_id"]
        for e in events
        if e["disposition"] in ("approved", "retired", "replaced")
    ]
    require(r["signoffs"] == signoffs, f"Expected new sign-offs: {signoffs}")
    human_events = {
        e["event_id"]
        for e in events
        if e.get("operation") in ("approve", "revalidate", "replace", "retire")
    }
    if keys or any(
        Path(p).read_bytes() != git("show", m["base"] + ":" + p) for p in RULES
    ):
        require(
            human_events,
            "Changed inputs require a new audit sign-off, not just application of an old decision",
        )
    for key in keys:
        reason = prose(r["explanations"][key])
        if key.startswith('Routing '):
            require(re.match(r'^(Retest|Verified|Withdraw):\s+\S', reason)
                    and re.search(r'\b(?:https://|audit/|reports/|changesets/)\S+', reason),
                    f'{key}: start with Retest:, Verified: or Withdraw: and cite evidence or follow-up')
        require(
            set(re.findall(r"\bS-\d+\b", reason)) & human_events,
            f"{key}: cite the applicable new sign-off in the explanation",
        )
    evidence = prose(r["evidence"])
    if "coverage" in load(GEOMETRY_RELEASE):
        # A long changes.md is truncated to the summary on GitHub.
        require(EAST_MAP_NOTICE in prose(r["summary"]), "Disclose the missing lines: " + EAST_MAP_NOTICE)
    decisions = []
    for event in events:
        if event["event_id"] not in signoffs:
            continue
        identity = event["decision_id"]
        # Replacement events are recorded against the superseded ID. Name
        # both sides in the new format; keep prior releases byte-reproducible.
        if "finding_runs" in m and event.get("operation") == "replace":
            identity += f" → {event['related_decision_id']}"
        decisions.append(f"{event['event_id']} / {identity}: {event['note']}")
    return "\n".join(
        [
            f"# Dataset {m['version']}",
            "",
            prose(r["summary"]),
            "",
            *([f"Effective from: {start} (Asia/Singapore).", ""] if start else []),
            *(["TEL5 / DTL3e: not before 26 December 2026, 12:00 (Asia/Singapore). "
               "Check operator notices for first passenger trains.", ""] if opening else []),
            "## Changes",
            *(
                [f"- {key} — {prose(r['explanations'][key])}" for key in keys]
                or ["No baseline data changed."]
            ),
            "",
            "## Evidence",
            evidence,
            "",
            "## Human decisions",
            f"Reviewed by: {prose(r['reviewer'])}",
            *(decisions or ["No new intervention sign-offs."]),
            "",
            "## Validation",
            f"Run: {m['run_id']}; service date: {m['service_date']}; prior version: {m['previous'] or 'initial baseline'}.",
            "",
        ]
    )


def verify(v, out=None, *, for_promotion=False):
    root = Path("changesets") / v
    m = load(root / "candidate.json")
    now = datetime.now(ZoneInfo("Asia/Singapore")) if for_promotion else None
    start = activation(m, promotion_day=now.date() if now else None)
    require(
        m["version"] == v and re.fullmatch("[0-9a-f]{40}", m["base"]),
        "Invalid candidate identity",
    )
    require(
        prior(m["base"]) == m["previous"]
        and (not m["previous"] or version(v) > version(m["previous"])),
        "Invalid predecessor",
    )
    require(
        re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", m["run_id"]), "Invalid run ID"
    )
    check_opening(m["base"], start, now=now)
    status = audit_status(Path.cwd())
    require(
        status["status"] == "valid" and status["ledger_head"] == m["ledger_head"],
        "Audit head mismatch or pending decisions",
    )
    check_exit_review_approvals(status)
    expected = {
        "candidate.json",
        "review.json",
        "findings.json",
        "changes.md",
        *("sources/" + s for s in SOURCES),
    }
    require(
        not root.is_symlink()
        and not any(p.is_symlink() for p in root.rglob("*"))
        and {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        == expected,
        "Unexpected candidate files; include only the four normalized snapshots and review records",
    )
    require(
        (root / "changes.md").read_text() == notes(root, m),
        "Run notes again; published notes must match review",
    )
    require(
        {n: digest(root / "sources" / n) for n in SOURCES} == m["sources"],
        "Source digest mismatch",
    )
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [
                "sg-rail-station-data",
                "pipeline",
                "run",
                "--replay-sources",
                str(root / "sources"),
                "--service-date",
                m["service_date"],
                "--runs-dir",
                tmp,
                "--run-id",
                "verify",
            ],
            check=True,
        )
        run = Path(tmp) / "verify"
        geometry = approved_geometry(root / 'sources', m['service_date'], status)
        (run / 'stage3').mkdir(exist_ok=True)
        (run / GEOMETRY_PRODUCT).write_bytes(geometry)
        products = [*PRODUCTS, GEOMETRY_PRODUCT]
        require(
            {n: digest(run / n) for n in products} == m["products"],
            "Replay product mismatch",
        )
        for p, n in zip(BASELINES, PRODUCTS):
            require(digest(p) == digest(run / n), "Baseline differs from replay")
        if out:
            out.mkdir(exist_ok=False)
            for n in products:
                shutil.copyfile(run / n, out / n.replace("/", "-"))
            write(
                out / "manifest.json",
                {
                    **m,
                    "release_commit": git("rev-parse", "HEAD").decode().strip(),
                    "review_sha256": digest(root / "review.json"),
                    "notes_sha256": digest(root / "changes.md"),
                    "asset_sha256": {
                        n.replace("/", "-"): digest(run / n) for n in products
                    },
                },
            )
            shutil.copyfile(root / "changes.md", out / "changes.md")


def gate(base, staged):
    args = [
        "diff",
        "--name-only",
        "--no-renames",
        "-z",
        *(["--cached"] if staged else []),
        base,
    ]
    paths = set(git(*args).decode().strip("\0").split("\0"))
    if LEDGER in paths:
        current = git("show", ":" + LEDGER) if staged else Path(LEDGER).read_bytes()
        require(
            current.startswith(git("show", base + ":" + LEDGER)),
            "Audit history is append-only",
        )
    candidates = {p.split("/")[1] for p in paths if p.startswith("changesets/")}
    if not candidates and not paths.intersection(RULES):
        return
    if staged:
        # Never validate unstaged bytes instead of the snapshot about to be committed.
        require(
            not git(
                "diff",
                "--name-only",
                "--",
                "changesets",
                "config",
                "audit",
                "src",
                "scripts",
            )
            and not git(
                "ls-files",
                "--others",
                "--exclude-standard",
                "--",
                "changesets",
                "config",
                "audit",
                "src",
                "scripts",
            ),
            "Stage review inputs and code before validating",
        )
    require(
        len(candidates) == 1, "Data changes need exactly one new reviewed changeset"
    )
    v = candidates.pop()
    version(v)
    m = load(Path("changesets") / v / "candidate.json")
    require(
        git("ls-tree", base, "--", f"changesets/{v}") == b"",
        "Historical changesets are immutable",
    )
    ancestor = m["base"]
    require(re.fullmatch("[0-9a-f]{40}", ancestor), "Invalid review base")
    subprocess.run(["git", "merge-base", "--is-ancestor", ancestor, base], check=True)
    require(
        not git(
            "diff", "--name-only", ancestor, base, "--", "changesets", "config", "audit"
        ),
        "Review base is stale",
    )
    verify(v)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("prepare", "notes", "verify"):
        p = sub.add_parser(cmd)
        p.add_argument("version")
        if cmd == "prepare":
            p.add_argument("--collection", type=Path, required=True)
            p.add_argument("--finding-run", type=Path, action="append", default=[],
                           help="Additional matching evidence outside the collection/replay runs directories")
            p.add_argument("--run-dir", type=Path, required=True)
            p.add_argument("--base", default="HEAD")
            p.add_argument("--effective-from", help="First Singapore service day (YYYY-MM-DD); must match replay")
        if cmd == "verify":
            p.add_argument("--out", type=Path)
            p.add_argument("--for-promotion", action="store_true", help="Reject a future effective_from before tagging")
    p = sub.add_parser("gate")
    p.add_argument("base")
    p.add_argument("--staged", action="store_true")
    args = parser.parse_args()
    if args.cmd == "gate":
        return gate(args.base, args.staged)
    v = args.version
    version(v)
    if args.cmd == "prepare":
        return prepare(v, args.run_dir, args.base, args.collection, args.finding_run,
                       effective_from=args.effective_from)
    root = Path("changesets") / v
    if args.cmd == "notes":
        (root / "changes.md").write_text(notes(root, load(root / "candidate.json")))
    else:
        verify(v, args.out, for_promotion=args.for_promotion)


if __name__ == "__main__":
    main()
