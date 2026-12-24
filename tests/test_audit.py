from copy import deepcopy
import contextlib
from datetime import date
import io
import json
from hashlib import sha256
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sg_rail_station_data.audit import (
    apply_decision,
    audit_status,
    content_hash,
    promote_coordinate_draft,
    propose_decision,
    record_decision_action,
    render_signoffs,
    validate_initial_ledger,
)
from sg_rail_station_data.cli import main
from sg_rail_station_data.contracts import ContractError
from sg_rail_station_data.pipeline import run_pipeline
from sg_rail_station_data.review_bundle import write_review_bundle
from sg_rail_station_data.review_server import ReviewStore
from sg_rail_station_data.stage1_semantics import compare_stage1
from sg_rail_station_data.stage2 import compare_stage2
from tests.helpers import SERVICE_DATE, write_replay_bundle, write_test_project


ROOT = Path(__file__).resolve().parents[1]


class AuditFixture:
    def copy_package(self, root):
        shutil.copytree(ROOT / "audit", root / "audit")
        package = json.loads((ROOT / "audit/initial-package.json").read_text())
        evidence = [item for path in (ROOT / "audit/decisions").glob("*.json")
                    for item in json.loads(path.read_bytes())["evidence"]
                    if not item["path"].startswith("audit/")]
        for item in package["files"] + evidence:
            dest = root / item["path"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / item["path"], dest)


class InitialAuditTests(AuditFixture, unittest.TestCase):

    def test_current_audit_has_all_signoffs_and_covers_all_records(self):
        result = validate_initial_ledger(ROOT)
        self.assertEqual(result["status"], "valid")
        self.assertEqual(result["decision_count"], 71)
        self.assertIn("D-063", result["effective_states"]["replaced"])
        self.assertIn("D-030", result["effective_states"]["replaced"])
        self.assertIn("D-036", result["effective_states"]["replaced"])
        self.assertIn("D-037", result["effective_states"]["approved"])
        self.assertEqual(result["intervention_count"], 354)
        self.assertEqual(result["approved_count"], 47)
        for did in ("D-028", "D-051", "D-052", "D-055", "D-056", "D-057", "D-060", "D-061", "D-065"):
            self.assertIn(did, result["effective_states"]["replaced"])
        self.assertIn("D-049", result["effective_states"]["approved"])
        self.assertIn("D-047", result["effective_states"]["approved"])
        self.assertIn("D-048", result["effective_states"]["approved"])
        self.assertIn("D-032", result["effective_states"]["replaced"])
        self.assertIn("D-046", result["effective_states"]["replaced"])
        self.assertIn("D-043", result["effective_states"]["replaced"])
        self.assertIn("D-041", result["effective_states"]["approved"])
        self.assertIn("D-040", result["effective_states"]["replaced"])
        self.assertIn("D-050", result["effective_states"]["replaced"])
        self.assertIn("D-053", result["effective_states"]["replaced"])
        self.assertIn("D-054", result["effective_states"]["replaced"])
        for decision_id in ("D-058", "D-059", "D-062", "D-064", "D-066", "D-067", "D-068", "D-069", "D-070", "D-071"):
            self.assertIn(decision_id, result["effective_states"]["approved"])
        self.assertIn("D-038", result["effective_states"]["approved"])
        self.assertIn("D-035", result["effective_states"]["approved"])
        self.assertIn("D-034", result["effective_states"]["approved"])
        self.assertIn("D-033", result["effective_states"]["approved"])
        self.assertIn("D-031", result["effective_states"]["approved"])
        self.assertEqual(result["effective_states"]["retired"], ["D-004", "D-005", "D-006", "D-027", "D-045"])
        self.assertEqual(result["pending_decision_ids"], [])
        self.assertEqual(result["release_approval"], "not_granted")

    def test_partial_map_replacement_matches_authorized_draft(self):
        auth = json.loads((ROOT / 'audit/evidence/2026-12-24-map-authorization.json').read_bytes())
        raw = (ROOT / auth['draft_path']).read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), auth['draft_sha256'])
        decision = json.loads((ROOT / 'audit/decisions/D-071.json').read_bytes())
        self.assertEqual(json.loads(raw), decision)
        target, = decision['targets']
        self.assertEqual(target['before']['decision_id'], 'D-063')
        self.assertEqual(target['after'], json.loads((ROOT / target['path']).read_bytes()))
        for field in ('asset_sha256', 'inventory_sha256', 'service_date'):
            self.assertEqual(auth[field], target['after'][field])

    def test_changed_live_config_keeps_the_immutable_bootstrap_valid(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_package(root)
            path = root / "config/stage2-trusted-supplemental-baseline.geojson"
            data = json.loads(path.read_text())
            data["features"][0]["geometry"]["coordinates"][0] += 0.001
            path.write_text(json.dumps(data))
            self.assertEqual(validate_initial_ledger(root)["intervention_count"], 354)

    def test_changed_immutable_bootstrap_copy_fails(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_package(root)
            package = json.loads((root / "audit/initial-package.json").read_text())
            digest = package["files"][0]["sha256"]
            (root / "audit/bootstrap" / digest).write_bytes(b"tampered")
            with self.assertRaisesRegex(ContractError, "historical content changed"):
                validate_initial_ledger(root)

    def test_ledger_rejects_tampering_missing_signoffs_and_invalid_approval(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_package(root)
            path = root / "audit/decision-ledger.jsonl"
            original = [json.loads(line) for line in path.read_text().splitlines()]
            cases = []
            changed = deepcopy(original)
            changed[0]["note"] = "tampered"
            cases.append(changed)
            cases.append(original[:12] + original[13:])
            changed = deepcopy(original)
            changed[0]["unknown"] = True
            cases.append(changed)
            changed = deepcopy(original)
            changed[0]["sequence"] = True
            cases.append(changed)
            changed = deepcopy(original)
            changed[0]["authorization_refs"] = []
            changed[0]["event_hash"] = content_hash({k:v for k,v in changed[0].items() if k != "event_hash"})
            cases.append(changed)
            changed = deepcopy(original)
            changed[3]["approved_by"] = "project_owner"
            cases.append(changed)
            for index, rows in enumerate(cases):
                with self.subTest(index=index):
                    path.write_text("".join(json.dumps(row)+"\n" for row in rows))
                    with self.assertRaises(ContractError):
                        validate_initial_ledger(root)

    def test_missing_intervention_is_detected_before_ledger_hash_validation(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_package(root)
            path = root / "audit/initial-package.json"
            data = json.loads(path.read_text())
            data["decisions"].pop()
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ContractError, "interventions lack decision"):
                validate_initial_ledger(root)

    def test_cli_reports_valid_signed_off_inventory_without_release_approval(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["audit", "validate", "--json"])
        self.assertEqual(code, 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["approved_count"], 47)
        self.assertEqual(result["release_approval"], "not_granted")

    def test_provisional_opening_scope_preserves_all_eleven_exit_records(self):
        targets = json.loads((ROOT / 'audit/decisions/D-067.json').read_bytes())['targets']
        stations = json.loads((ROOT / 'config/stations.json').read_bytes())['stations']
        self.assertEqual([t['identity'] for t in targets], ['bedok-south', 'sungei-bedok', 'xilin'])
        self.assertEqual(sum(len(t['after']['opening_exits']['exits']) for t in targets), 11)
        for t in targets:
            self.assertEqual(t['path'], 'config/stations.json')
            self.assertEqual(t['after'], stations[int(t['pointer'].removeprefix('/stations/'))])
            self.assertEqual(t['before']['catalog_status'], 'operator_addition_requires_review')
            self.assertEqual(t['after'], dict(t['before'], catalog_status='provisional_opening',
                                             provisional_layout=t['after']['provisional_layout']))

    def test_december_stage1_matches_authorized_rules_and_baseline(self):
        authorization = json.loads((ROOT / "audit/evidence/2026-12-15-stage1-authorization.json").read_bytes())
        pair = json.loads((ROOT / "audit/evidence/2026-12-16-bugis-d-g.json").read_bytes())
        for decision_id, info in authorization["approved_targets"].items():
            target, = json.loads((ROOT / f"audit/decisions/{decision_id}.json").read_bytes())["targets"]
            self.assertEqual(target["path"], info["path"])
            self.assertEqual(pair["originals_and_sources_sha256"][info["path"]], info["sha256"])
        for decision_id in ("D-055", "D-056"):
            decision = json.loads((ROOT / f"audit/decisions/{decision_id}.json").read_bytes())
            for target in decision["targets"]:
                self.assert_december_input(target, pair["target_files_sha256"][target["path"]])

    def test_december_coordinate_and_track_approvals_match_exact_inputs(self):
        auth = json.loads((ROOT / "audit/evidence/2026-12-17-authorization.json").read_bytes())
        for did, hashes in auth["approved_targets"].items():
            targets = json.loads((ROOT / f"audit/decisions/{did}.json").read_bytes())["targets"]
            self.assertEqual(set(hashes), {t["path"] for t in targets})
            for target in targets:
                self.assert_december_input(target, hashes[target["path"]])
        pair = json.loads((ROOT / "audit/evidence/2026-12-16-bugis-d-g.json").read_bytes())
        for target in json.loads((ROOT / "audit/decisions/D-057.json").read_bytes())["targets"]:
            self.assertEqual(auth["previous_files_sha256"][target["path"]], pair["target_files_sha256"][target["path"]])
        ledger, _ = json.loads((ROOT / "audit/decisions/D-059.json").read_bytes())["targets"]
        self.assertEqual(ledger["after"]["entries"][:-3], ledger["before"]["entries"])

    def assert_december_input(self, target, expected_hash):
        path = target["path"]
        raw = (ROOT / path).read_bytes()
        evidence = json.loads((ROOT / "audit/evidence/2026-12-18-dhoby-all.json").read_bytes())
        if path in evidence["previous_files_sha256"]:
            self.assertEqual(expected_hash, evidence["previous_files_sha256"][path])
            expected_hash = evidence["target_files_sha256"][path]
            replacement, = [t for did in ("D-065", "D-066")
                            for t in json.loads((ROOT / f"audit/decisions/{did}.json").read_bytes())["targets"]
                            if t["path"] == path]
            self.assertEqual(target["after"], replacement["before"])
            target = replacement
        opening = json.loads((ROOT / "audit/evidence/2026-12-18-opening-authorization.json").read_bytes())
        if path in opening["previous_files_sha256"]:
            self.assertEqual(expected_hash, opening["previous_files_sha256"][path])
            did, = [key for key, files in opening["approved_targets"].items() if path in files]
            replacement, = json.loads((ROOT / f"audit/decisions/{did}.json").read_bytes())["targets"]
            self.assertEqual(target["after"], replacement["before"])
            target = replacement
            expected_hash = opening["approved_targets"][did][path]
        if path == 'config/stage3-release.json':
            replacement, = json.loads((ROOT / 'audit/decisions/D-071.json').read_bytes())['targets']
            self.assertEqual(target['after'], replacement['before'])
            previous = (json.dumps(replacement['before'], ensure_ascii=False, indent=2) + '\n').encode()
            self.assertEqual(sha256(previous).hexdigest(), expected_hash)
            target = replacement
            self.assertEqual(content_hash(target['after']), target['after_sha256'])
            draft = json.loads((ROOT / 'reports/2026-12-24-D-071.draft.json').read_bytes())
            approved = (json.dumps(draft['targets'][0]['after'], ensure_ascii=False, indent=2) + '\n').encode()
            expected_hash = sha256(approved).hexdigest()
        self.assertEqual(json.loads(raw), target["after"])
        self.assertEqual(sha256(raw).hexdigest(), expected_hash)

    def test_opening_approval_preserves_proposed_bytes_and_original_findings(self):
        auth = json.loads((ROOT / 'audit/evidence/2026-12-18-opening-authorization.json').read_bytes())
        self.assertEqual(set(auth['approved_targets']), {'D-068', 'D-069', 'D-070'})
        for path, digest in auth['evidence_sha256'].items():
            self.assertEqual(sha256((ROOT / path).read_bytes()).hexdigest(), digest)
        targets = {}
        for did, files in auth['approved_targets'].items():
            raw = (ROOT / f'audit/decisions/{did}.json').read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), auth['draft_sha256'][did])
            target, = json.loads(raw)['targets']
            targets[did] = target
            self.assertEqual(files, {target['path']: sha256((ROOT / target['path']).read_bytes()).hexdigest()})
        rules = targets['D-068']
        batch = rules['after']['platform_heading_reviews']
        self.assertEqual(len(batch['rows']), 64)
        self.assertEqual(rules['after'], dict(rules['before'], platform_heading_reviews=batch))
        comparison = json.loads((ROOT / 'audit/evidence/2026-12-18-opening-comparison.json').read_bytes())
        for stage, did, compare in [('stage1', 'D-069', compare_stage1), ('stage2', 'D-070', compare_stage2)]:
            target = targets[did]
            original = comparison['stages'][stage]
            self.assertEqual(original['proposed_sha256'], auth['approved_targets'][did][target['path']])
            self.assertEqual(compare(target['after'], target['before']), original['comparison'])
        self.assertEqual(targets['D-069']['after']['reviewed_decisions']['sha256'],
                         auth['approved_targets']['D-068'][rules['path']])
        self.assertEqual(targets['D-070']['after']['stage1_sha256'], targets['D-069']['after_sha256'])

    def test_dhoby_revision_only_changes_the_guard_and_seven_fallbacks(self):
        rules, = json.loads((ROOT / "audit/decisions/D-065.json").read_bytes())["targets"]
        expected = deepcopy(rules["before"])
        guard, = [r for r in expected["review_acceptances"] if r["station"] == "Dhoby Ghaut"]
        self.assertEqual((guard["page_id"], guard["revision_id"]), (119, 42690))
        guard["revision_id"] = 42909
        guard["evidence"][-1] = (
            "NEL scope cell: same trailing rowspan and exit rows as revision 42690; "
            "retain the interpretation at revision 42909."
        )
        self.assertEqual(expected, rules["after"])
        one, supplemental = json.loads((ROOT / "audit/decisions/D-066.json").read_bytes())["targets"]
        self.assertEqual(supplemental["before"], supplemental["after"])
        expected = deepcopy(one["before"])
        removed = {f"dhoby-ghaut:MRT:{letter}" for letter in "ABCDEFG"}
        expected["features"] = [f for f in expected["features"] if f["id"] not in removed]
        expected["metadata"]["feature_count"] -= 7
        self.assertEqual(one["after"], expected)

    def test_bugis_selection_preserves_november_values_and_december_source_rows(self):
        def exits(decision_id):
            target, = json.loads((ROOT / f"audit/decisions/{decision_id}.json").read_bytes())["targets"]
            return {(s["id"], e["id"]): e for s in target["after"]["stations"] for e in s["exits"]}

        november, pins = exits("D-050"), exits("D-051")
        expected = exits("D-054")
        reviewed = json.loads((ROOT / "config/stage2-reviewed-coordinates.geojson").read_bytes())
        overrides = {f["id"]: f for f in reviewed["features"]}
        for label in "DG":
            key = ("bugis", f"MRT:{label}")
            expected[key]["destinations"] = november[key]["destinations"]
            feature = overrides[":".join(key)]
            self.assertEqual(feature["geometry"]["coordinates"], pins[key]["coordinates"])
            self.assertEqual(feature["properties"]["mode"], "override")
            self.assertEqual(feature["properties"]["source_guard"],
                             {"sgwiki_page_id": 175, "sgwiki_revision_id": 42728})
        self.assertEqual(exits("D-056"), expected)

    def test_outram_selection_is_one_marker_not_a_baseline_approval(self):
        decision = json.loads((ROOT / "audit/decisions/D-058.json").read_bytes())
        target, = decision["targets"]
        november, = json.loads((ROOT / "audit/decisions/D-051.json").read_bytes())["targets"]
        self.assertEqual(target["path"], november["path"])
        self.assertEqual(target["identity"], "outram-park:MRT:2")
        self.assertEqual(target["pointer"], "/stations/114/exits/1")
        station = november["after"]["stations"][114]
        self.assertEqual(station["id"], "outram-park")
        self.assertEqual(target["before"], station["exits"][1])
        evidence = json.loads((ROOT / decision["evidence"][0]["path"]).read_bytes())
        marker = evidence["source_observation"]
        self.assertEqual(marker["marker"]["coordinates"], [103.83922, 1.28153])
        self.assertEqual(target["after"], {
            **target["before"], "id": "MRT:2", "coordinates": marker["marker"]["coordinates"],
            "coordinate_source": {
                "kind": "sgwiki_kartographer", "page_id": 178, "revision_id": 42658,
                "source_feature_index": 12, "url": marker["marker_url"],
            },
        })

    def test_dhoby_selection_only_changes_f_and_g_coordinate_fields(self):
        decision = json.loads((ROOT / "audit/decisions/D-064.json").read_bytes())
        baseline, = json.loads((ROOT / "audit/decisions/D-061.json").read_bytes())["targets"]
        evidence = json.loads((ROOT / decision["evidence"][0]["path"]).read_bytes())["sgwiki"]
        station = baseline["after"]["stations"][45]
        self.assertEqual(station["id"], "dhoby-ghaut")
        expected = [(5, "MRT:F", 19, [103.8456, 1.29931]), (6, "MRT:G", 20, [103.84571, 1.29947])]
        for spec, target, marker in zip(expected, decision["targets"], evidence["markers"], strict=True):
            index, identity, feature, coordinates = spec
            before = station["exits"][index]
            self.assertEqual(before["id"], identity)
            self.assertEqual(target["identity"], f"dhoby-ghaut:{before['id']}")
            self.assertEqual(target["path"], baseline["path"])
            self.assertEqual(target["pointer"], f"/stations/45/exits/{index}")
            self.assertEqual(target["before"], before)
            self.assertEqual(marker["label"], before["label"])
            self.assertEqual(marker["feature_index"], feature)
            self.assertEqual(marker["coordinates"], coordinates)
            self.assertEqual(target["after"], {
                **before, "coordinates": marker["coordinates"],
                "coordinate_source": {
                    "kind": "sgwiki_kartographer", "page_id": 119, "revision_id": 42909,
                    "source_feature_index": marker["feature_index"], "url": evidence["url"],
                },
            })

    def test_geometry_baseline_matches_its_exact_approval(self):
        baseline_path = ROOT / "config/stage3-approved-geometry-baseline.geojson"
        baseline = json.loads(baseline_path.read_text())
        decision = json.loads((ROOT / "audit/decisions/D-028.json").read_text())
        evidence = json.loads(
            (ROOT / "audit/evidence/2026-10-25-network-geometry-baseline-approval.json").read_text()
        )
        target = decision["targets"][0]
        self.assertEqual(target["path"], "config/stage3-approved-geometry-baseline.geojson")
        latest, = json.loads((ROOT / "audit/decisions/D-062.json").read_bytes())["targets"]
        self.assertEqual(target["before"], target["after"])
        self.assertEqual(target["after"], latest["before"])
        self.assertEqual(latest["after"], baseline)
        self.assertEqual(latest["after_sha256"], content_hash(baseline))
        record = json.loads((ROOT / "audit/evidence/2026-12-17-stage3-geometry.json").read_bytes())
        self.assertEqual(evidence["candidate"]["file_sha256"], record["prior_sha256"])
        self.assertEqual(record["candidate"]["file_sha256"], sha256(baseline_path.read_bytes()).hexdigest())
        changed = {row["way"] for row in record["changed_ways"]}
        self.assertEqual(len(changed), 19)
        for old, new in zip(target["after"]["features"], baseline["features"], strict=True):
            self.assertEqual(old["id"], new["id"])
            self.assertEqual(old["properties"]["relation_ids"], new["properties"]["relation_ids"])
            self.assertEqual(old != new, new["properties"]["way_id"] in changed)
        self.assertFalse(baseline["metadata"]["publication_allowed"])

    def test_stage2_baseline_matches_its_approval_and_display_order_migration(self):
        baseline_path = ROOT / "config/stage2-approved-baseline.json"
        baseline = json.loads(baseline_path.read_text())
        approval = json.loads((ROOT / "audit/decisions/D-027.json").read_text())
        migration = json.loads((ROOT / "audit/decisions/D-029.json").read_text())
        evidence = json.loads(
            (ROOT / "audit/evidence/2026-11-01-station-code-display-order-migration.json").read_text()
        )
        target = approval["targets"][0]
        self.assertEqual(target["path"], "config/stage2-approved-baseline.json")
        migrated = deepcopy(target["after"])

        def pointer(document, value):
            current = document
            for token in value[1:].split("/"):
                current = current[int(token)] if isinstance(current, list) else current[token]
            return current

        stage2_targets = [
            item for item in migration["targets"]
            if item["path"] == "config/stage2-approved-baseline.json"
        ]
        self.assertEqual(len(stage2_targets), 18)
        for item in stage2_targets:
            codes = pointer(migrated, item["pointer"])
            self.assertEqual(codes, item["before"])
            codes[:] = item["after"]
        promoted = json.loads((ROOT / "audit/decisions/D-046.json").read_text())["targets"][0]
        self.assertEqual(migrated, promoted["before"])
        latest = json.loads((ROOT / "audit/decisions/D-051.json").read_text())["targets"][0]
        self.assertEqual(promoted["after"], latest["before"])
        december, = json.loads((ROOT / "audit/decisions/D-061.json").read_bytes())["targets"]
        self.assertEqual(latest["after"], december["before"])
        opening, = json.loads((ROOT / "audit/decisions/D-070.json").read_bytes())["targets"]
        self.assertEqual(december["after"], opening["before"])
        self.assertEqual(baseline, opening["after"])
        review = json.loads((ROOT / "reports/2026-12-15-stage2-first-pass.json").read_bytes())
        def coordinates(doc):
            return {(s["id"], e["id"]): e["coordinates"] for s in doc["stations"] for e in s["exits"]}
        expected = coordinates(december["before"])
        for row in review["reviews"]:
            key = row["station_id"], row["exit_id"]
            self.assertEqual(expected[key], row["old"])
            expected[key] = row["proposed"]
        self.assertEqual(coordinates(december["after"]), expected)
        self.assertEqual(len({tuple(p) for p in expected.values()}), 614)
        dhoby = json.loads((ROOT / 'audit/evidence/2026-12-18-dhoby-all.json').read_bytes())
        for marker in dhoby['source']['markers']:
            expected['dhoby-ghaut', 'MRT:' + marker['label']] = marker['coordinates']
        additions = json.loads((ROOT / 'audit/evidence/2026-12-18-opening-exits.json').read_bytes())
        for station in additions['stations']:
            for row in station['matches']:
                expected[station['station_id'], row['exit_id']] = row['coordinates']
        self.assertEqual(coordinates(baseline), expected)
        self.assertEqual(len({tuple(p) for p in expected.values()}), 625)
        promotion = json.loads((ROOT / "audit/evidence/2026-11-23-stage2-promotion.json").read_text())
        latest_evidence = json.loads((ROOT / "audit/evidence/2026-11-24-station-baselines-promotion.json").read_text())["products"]["stage2"]
        self.assertEqual(promotion["approved_file_sha256"], latest_evidence["previous_file_sha256"])
        auth = json.loads((ROOT / "audit/evidence/2026-12-17-authorization.json").read_bytes())
        self.assertEqual(latest_evidence["approved_file_sha256"], auth["previous_files_sha256"][latest["path"]])
        self.assertEqual(evidence["migration"]["semantic_change"], "station code array order only")
        stage2_evidence = next(
            item for item in evidence["migration"]["files"]
            if item["path"] == "config/stage2-approved-baseline.json"
        )
        self.assertEqual(
            stage2_evidence["after_file_sha256"],
            promotion["previous_file_sha256"],
        )


class AuditLifecycleTests(AuditFixture, unittest.TestCase):
    def coordinate_draft_project(self, temp: str):
        root = Path(temp) / "project"
        config = write_test_project(root)
        # The synthetic project starts with an empty coordinate ledger. Seed
        # only the immutable bootstrap, not production overrides or map drafts.
        shutil.copytree(ROOT / "audit", root / "audit", ignore=shutil.ignore_patterns("drafts"))
        ledger = root / "audit/decision-ledger.jsonl"
        ledger.write_bytes(b"".join(line for line in ledger.read_bytes().splitlines(keepends=True)
                                    if json.loads(line)["schema_version"] == 1))
        replay = write_replay_bundle(Path(temp) / "replay")
        run = run_pipeline(
            config=config,
            replay_sources=replay,
            service_date=date.fromisoformat(SERVICE_DATE),
            runs_root=Path(temp) / "runs",
            run_id="coordinate-review-run",
        ).run_directory
        bundle_path = root / "review-bundle.json"
        write_review_bundle(
            run_directory=run,
            output_path=bundle_path,
            config=config,
            approved_stage2=run / "stage2/stations.json",
        )
        drafts = root / "audit/drafts"
        drafts.mkdir(exist_ok=True)
        store = ReviewStore(bundle_path, drafts, basemaps=[])
        request = {
            "schema_version": 1,
            "bundle_sha256": store.state()["bundle_sha256"],
            "station_id": "example",
            "exit_id": "MRT:A",
            "proposed_coordinates": [103.8001, 1.3001],
            "change_category": "source_correction",
            "rationale": "The retained operator map places the exit beside the doorway.",
            "evidence": [{
                "url": "https://example.test/operator-map",
                "title": "Operator map",
                "note": "Exit A is beside the marked doorway.",
            }],
            "alternatives_rejected": "The old point is in the road.",
        }
        saved = store.save(request)["draft"]
        return (
            root,
            config,
            replay,
            run,
            bundle_path,
            drafts / f"{saved['decision_id']}.json",
        )

    def new_decision(self, root: Path, decision_id: str, *, revalidation: bool = False) -> Path:
        evidence = root / "audit/evidence/new-source.txt"
        evidence.write_text("Retained source evidence.\n")
        target_path = "config/stage2-trusted-supplemental-baseline.geojson"
        config = json.loads((root / target_path).read_text())
        before = config["features"][0]["geometry"]["coordinates"]
        after = before if revalidation else [before[0] + 0.001, before[1] + 0.001]
        decision = {
            "schema_version": 2,
            "kind": "audit_decision",
            "id": decision_id,
            "title": "Test station: Exit A coordinate",
            "change_type": "revision_revalidation" if revalidation else "source_correction",
            "reason": "The retained source places Exit A at the new coordinate.",
            "targets": [{
                "identity": config["features"][0]["id"],
                "path": target_path,
                "pointer": "/features/0/geometry/coordinates",
                "before": before,
                "after": after,
                "before_sha256": content_hash(before),
                "after_sha256": content_hash(after),
            }],
            "evidence": [{
                "description": "Retained source snapshot.",
                "path": "audit/evidence/new-source.txt",
                "sha256": sha256(evidence.read_bytes()).hexdigest(),
            }],
            "source_revisions": ["SgWiki test station revision 2"],
            "limitations": [],
        }
        draft = root / f"{decision_id}.json"
        draft.write_text(json.dumps(decision))
        return draft

    def apply_decision_target(self, root: Path, decision_path: Path) -> None:
        decision = json.loads(decision_path.read_text())
        target = decision["targets"][0]
        config_path = root / target["path"]
        config = json.loads(config_path.read_text())
        config["features"][0]["geometry"]["coordinates"] = target["after"]
        config_path.write_text(json.dumps(config))

    def action(self, root: Path, operation: str, decision_id: str, *, related=None):
        return record_decision_action(
            root,
            operation,
            decision_id,
            recorded_by="maintainer@example.test",
            approved_by="reviewer@example.test",
            authorization_basis="direct_human_signoff",
            authorization_refs=["PR-42"],
            note=f"The reviewer chose to {operation} this exact decision.",
            related_decision_id=related,
        )

    def test_approved_initial_decision_can_be_revalidated(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_package(root)
            next_event = audit_status(root)["event_count"] + 1
            revalidated = self.action(root, "revalidate", "D-007")
            self.assertEqual(revalidated["event"]["event_id"], f"S-{next_event:03d}")
            result = audit_status(root)
            self.assertEqual(result["event_count"], next_event)
            self.assertEqual(result["pending_decision_ids"], [])
            self.assertIn("D-007", result["effective_states"]["approved"])

    def test_propose_approve_and_retire_preserve_exact_decision_hash(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_package(root)
            draft = self.new_decision(root, "D-100")
            result = propose_decision(
                root, draft, recorded_by="agent@example.test", note="Prepare this change for human review."
            )
            self.assertEqual(result["event"]["disposition"], "pending_review")
            canonical = root / "audit/decisions/D-100.json"
            expected_hash = content_hash(json.loads(canonical.read_text()))
            self.assertEqual(result["event"]["decision_sha256"], expected_hash)
            self.action(root, "approve", "D-100")
            self.action(root, "retire", "D-100")
            status = audit_status(root)
            self.assertIn("D-100", status["effective_states"]["retired"])

    def test_reject_and_replace_have_distinct_valid_transitions(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_package(root)
            propose_decision(root, self.new_decision(root, "D-100"), recorded_by="agent", note="Review it.")
            self.action(root, "reject", "D-100")
            self.assertIn("D-100", audit_status(root)["effective_states"]["rejected"])

            propose_decision(root, self.new_decision(root, "D-101"), recorded_by="agent", note="Review it.")
            self.action(root, "approve", "D-101")
            self.apply_decision_target(root, root / "audit/decisions/D-101.json")
            propose_decision(root, self.new_decision(root, "D-102"), recorded_by="agent", note="Review it.")
            self.action(root, "replace", "D-101", related="D-102")
            status = audit_status(root)
            self.assertIn("D-101", status["effective_states"]["replaced"])
            self.assertIn("D-102", status["effective_states"]["approved"])
            self.assertNotIn("D-102", status["pending_decision_ids"])
            rendered = render_signoffs(root)
            pages = list(Path(rendered["output_directory"]).glob("*.md"))
            self.assertTrue(any("replacement `D-102` approved atomically" in page.read_text() for page in pages))

    def test_replace_rejects_target_discontinuity_and_direct_overlap(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_package(root)
            propose_decision(root, self.new_decision(root, "D-100"), recorded_by="agent", note="Review it.")
            self.action(root, "approve", "D-100")
            self.apply_decision_target(root, root / "audit/decisions/D-100.json")
            replacement = self.new_decision(root, "D-101")
            replacement_value = json.loads(replacement.read_text())
            replacement_value["targets"][0]["identity"] += "-wrong"
            replacement.write_text(json.dumps(replacement_value))
            propose_decision(root, replacement, recorded_by="agent", note="Review it.")
            with self.assertRaisesRegex(ContractError, "overlap.*use replace"):
                self.action(root, "approve", "D-101")
            with self.assertRaisesRegex(ContractError, "before value must equal|same strict targets"):
                self.action(root, "replace", "D-100", related="D-101")

    def test_invalid_transition_and_missing_authorization_do_not_change_ledger(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_package(root)
            ledger = root / "audit/decision-ledger.jsonl"
            original = ledger.read_bytes()
            with self.assertRaisesRegex(ContractError, "invalid approve transition"):
                self.action(root, "approve", "D-001")
            self.assertEqual(ledger.read_bytes(), original)
            with self.assertRaisesRegex(ContractError, "must not be empty"):
                record_decision_action(
                    root, "revalidate", "D-007", recorded_by="agent", approved_by="reviewer",
                    authorization_basis="direct_human_signoff", authorization_refs=[], note="Approve it.",
                )
            self.assertEqual(ledger.read_bytes(), original)

    def test_changed_decision_or_evidence_breaks_later_validation(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_package(root)
            propose_decision(root, self.new_decision(root, "D-100"), recorded_by="agent", note="Review it.")
            path = root / "audit/decisions/D-100.json"
            value = json.loads(path.read_text())
            value["reason"] = "Changed after the event."
            path.write_text(json.dumps(value))
            with self.assertRaisesRegex(ContractError, "decision hash mismatch"):
                audit_status(root)

    def test_coordinate_draft_promotes_and_applies_complete_reviewed_override(self):
        with TemporaryDirectory() as temp:
            root, config, replay, run, bundle_path, draft_path = self.coordinate_draft_project(temp)
            retained = root / "operator-map.txt"
            retained.write_text("retained source\n")
            result = promote_coordinate_draft(
                root,
                draft_path,
                "D-100",
                bundle_file=bundle_path,
                stage1_file=run / "stage1/stations.json",
                recorded_by="agent",
                note="Prepared for human review.",
                evidence_files=[retained],
            )
            self.assertEqual(result["event"]["disposition"], "pending_review")
            decision = json.loads((root / "audit/decisions/D-100.json").read_text())
            self.assertEqual(decision["schema_version"], 2)
            self.assertEqual(
                {(target["path"], target["pointer"]) for target in decision["targets"]},
                {
                    ("config/stage2-coordinate-ledger.json", ""),
                    ("config/stage2-reviewed-coordinates.geojson", ""),
                },
            )
            for target in decision["targets"]:
                self.assertEqual(target["before_sha256"], content_hash(target["before"]))
                self.assertEqual(target["after_sha256"], content_hash(target["after"]))
            self.assertEqual(len(decision["evidence"]), 4)
            for evidence in decision["evidence"]:
                evidence_path = root / evidence["path"]
                self.assertTrue(evidence_path.is_file())
                self.assertEqual(sha256(evidence_path.read_bytes()).hexdigest(), evidence["sha256"])
            self.assertEqual(audit_status(root)["pending_decision_ids"][-1], "D-100")
            original_ledger = (root / "config/stage2-coordinate-ledger.json").read_bytes()
            with self.assertRaisesRegex(ContractError, "must be approved"):
                apply_decision(root, "D-100", recorded_by="agent", note="Too early.")
            self.assertEqual(
                (root / "config/stage2-coordinate-ledger.json").read_bytes(),
                original_ledger,
            )
            self.action(root, "approve", "D-100")
            applied = apply_decision(
                root, "D-100", recorded_by="maintainer", note="Applied reviewed documents."
            )
            self.assertEqual(applied["event"]["operation"], "apply")
            self.assertEqual(applied["event"]["disposition"], "approved")
            self.assertIn("D-100", audit_status(root)["effective_states"]["approved"])
            reviewed = json.loads((root / "config/stage2-reviewed-coordinates.geojson").read_text())
            ledger = json.loads((root / "config/stage2-coordinate-ledger.json").read_text())
            self.assertEqual(ledger["revision"], 1)
            self.assertEqual(reviewed["metadata"]["revision"], 1)
            self.assertEqual(reviewed["metadata"]["migrated_from"]["release_revision"], 0)
            self.assertEqual(reviewed["features"][0]["geometry"]["coordinates"], [103.8001, 1.3001])
            self.assertEqual(ledger["entries"][0]["from"]["source"], "audit_review_draft")
            self.assertEqual(ledger["entries"][0]["from"]["decision_id"], "D-100")
            self.assertNotIn("candidate_index", ledger["entries"][0]["from"])

            rerun = run_pipeline(
                config=config,
                replay_sources=replay,
                service_date=date.fromisoformat(SERVICE_DATE),
                runs_root=Path(temp) / "reruns",
                run_id="after-apply",
                stage2_baseline=run / "stage2/stations.json",
            )
            output = json.loads((rerun.run_directory / "stage2/stations.json").read_text())
            output_exit = output["stations"][0]["exits"][0]
            self.assertEqual(output_exit["coordinates"], [103.8001, 1.3001])
            self.assertEqual(output_exit["coordinate_source"]["kind"], "human_reviewed")

    def test_apply_rolls_back_both_documents_when_ledger_append_fails(self):
        with TemporaryDirectory() as temp:
            root, _, _, run, bundle_path, draft_path = self.coordinate_draft_project(temp)
            promote_coordinate_draft(
                root, draft_path, "D-100", bundle_file=bundle_path,
                stage1_file=run / "stage1/stations.json", recorded_by="agent", note="Review."
            )
            self.action(root, "approve", "D-100")
            paths = [
                root / "config/stage2-coordinate-ledger.json",
                root / "config/stage2-reviewed-coordinates.geojson",
            ]
            before = [path.read_bytes() for path in paths]
            with patch("sg_rail_station_data.audit._append_event", side_effect=RuntimeError("stop")):
                with self.assertRaisesRegex(RuntimeError, "stop"):
                    apply_decision(root, "D-100", recorded_by="agent", note="Apply.")
            self.assertEqual([path.read_bytes() for path in paths], before)
            self.assertIn("D-100", audit_status(root)["effective_states"]["approved"])

    def test_apply_rejects_rejected_decision_without_writing_config(self):
        with TemporaryDirectory() as temp:
            root, _, _, run, bundle_path, draft_path = self.coordinate_draft_project(temp)
            promote_coordinate_draft(
                root, draft_path, "D-100", bundle_file=bundle_path,
                stage1_file=run / "stage1/stations.json", recorded_by="agent", note="Review."
            )
            self.action(root, "reject", "D-100")
            path = root / "config/stage2-coordinate-ledger.json"
            before = path.read_bytes()
            with self.assertRaisesRegex(ContractError, "must be approved, got rejected"):
                apply_decision(root, "D-100", recorded_by="agent", note="Must fail.")
            self.assertEqual(path.read_bytes(), before)

    def test_render_builds_dated_markdown_from_ledger(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_package(root)
            result = render_signoffs(root)
            self.assertEqual(result["event_count"], audit_status(ROOT)["event_count"])
            index = (root / "audit/signoffs/README.md").read_text()
            page = (root / "audit/signoffs/2026-10-05.md").read_text()
            self.assertIn("generated from `audit/decision-ledger.jsonl`", index)
            self.assertIn("## Changes", page)
            self.assertIn("## Evidence", page)
            self.assertIn("## Human decisions", page)
            self.assertIn("## Validation", page)
            self.assertIn("D-004", page)
