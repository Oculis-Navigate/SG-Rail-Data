import json
import os
import tempfile
import unittest
from contextlib import chdir
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from scripts import dataset


class DatasetReleaseTests(unittest.TestCase):
    def test_version_is_a_date_and_numeric_revision(self):
        self.assertGreater(
            dataset.version("2026.11.01.10"), dataset.version("2026.11.01.2")
        )
        for v in ["../tag", "2026.02.31.1", "2026.10.06.0", "2026.10.06.01"]:
            with self.assertRaises(ValueError):
                dataset.version(v)

    def test_activation_is_optional_but_never_inferred_or_early(self):
        m = {"service_date": "2026-12-26"}
        eve, opening = date(2026, 12, 25), date(2026, 12, 26)
        self.assertIsNone(dataset.activation(m, promotion_day=eve))
        for invalid in (None, 20261226, "", "20261226", "2026-02-29", "2026-12-25", "2026-12-26T00:00:00Z"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                dataset.activation({**m, "effective_from": invalid})
        m["effective_from"] = m["service_date"]
        self.assertEqual(dataset.activation(m), opening)  # Offline replay before opening.
        with self.assertRaisesRegex(ValueError, "Cannot promote"):
            dataset.activation(m, promotion_day=eve)
        self.assertEqual(dataset.activation(m, promotion_day=opening), opening)

    def test_opening_requires_all_three_stations_and_an_effective_day(self):
        doc = {"stations": [{"id": "xilin"}]}
        with patch.object(dataset, "load", return_value=doc), patch.object(
            dataset, "git", return_value=b'{"stations": []}'
        ):
            with self.assertRaisesRegex(ValueError, "Incomplete TEL5"):
                dataset.check_opening("base", date(2026, 12, 26))
            doc["stations"] += [{"id": "sungei-bedok"}, {"id": "bedok-south"}]
            for day in (None, date(2026, 12, 25)):
                with self.assertRaisesRegex(ValueError, "effective_from"):
                    dataset.check_opening("base", day)
            self.assertTrue(dataset.check_opening("base", date(2026, 12, 26)))  # Local review.

    def test_noon_promotion_boundary_is_singapore_time_and_only_for_the_opening(self):
        new = {"stations": [{"id": s} for s in dataset.EAST_STATIONS]}
        day = date(2026, 12, 26)
        noon = datetime(2026, 12, 26, 4, tzinfo=timezone.utc)
        with patch.object(dataset, "load", return_value=new), patch.object(
            dataset, "git", return_value=b'{"stations": [{"id": "expo"}]}'
        ) as git:
            for now in (noon - timedelta(hours=12), noon - timedelta(microseconds=1)):
                with self.assertRaisesRegex(ValueError, "12:00"):
                    dataset.check_opening("base", day, now=now)
            self.assertTrue(dataset.check_opening("base", day, now=noon))
            git.return_value = json.dumps(new).encode()
            self.assertFalse(dataset.check_opening("base", None))  # Ordinary later refresh.

    def test_stage3_release_artifact_is_pinned_and_attributed(self):
        import hashlib
        release = dataset.load(dataset.GEOMETRY_RELEASE)
        raw = dataset.geometry_bytes(dataset.load(dataset.GEOMETRY_BASE), release)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), release['asset_sha256'])
        asset = json.loads(raw)
        self.assertIs(asset['metadata']['publication_allowed'], True)
        self.assertIn('OpenStreetMap contributors', asset['metadata']['attribution'])
        self.assertIn('odbl', asset['metadata']['license'])
        with self.assertRaisesRegex(ValueError, 'effective exact-artifact approval'):
            dataset.approved_geometry(Path('.'), release['service_date'], {'effective_states': {'approved': []}})
        with self.assertRaisesRegex(ValueError, 'inventory/service date'):
            dataset.approved_geometry(Path('.'), '2000-01-01', {'effective_states': {'approved': [release['decision_id']]}})

    def test_partial_opening_map_reuses_physical_ways_not_release_authority(self):
        from hashlib import sha256
        # Replay the original coverage even after the complete map replaces it.
        baseline = dataset.load('audit/decisions/D-062.json')['targets'][0]['after']
        prior = dataset.load('audit/evidence/2026-12-17-stage3-release.json')['approved_manifest']
        partial = dataset.load('reports/2026-12-24-D-071.draft.json')['targets'][0]['after']
        raw = dataset.geometry_bytes(baseline, partial)
        self.assertEqual(sha256(raw).hexdigest(), partial['asset_sha256'])
        old, new = json.loads(dataset.geometry_bytes(baseline, prior)), json.loads(raw)
        self.assertEqual(new['features'], old['features'])
        self.assertEqual(len(new['features']), 283)
        for key in ('attribution', 'license', 'osm_snapshot_timestamp', 'baseline_sha256'):
            self.assertEqual(old['metadata'][key], new['metadata'][key])
        self.assertEqual(new['metadata']['coverage']['omitted_station_ids'], ['bedok-south', 'sungei-bedok', 'xilin'])
        self.assertIn(dataset.EAST_MAP_NOTICE, new['metadata']['scope'])
        # A proposal cannot pass the production verifier with existing decisions.
        with patch.object(dataset, 'load', return_value=partial), self.assertRaisesRegex(ValueError, 'exact-artifact approval'):
            dataset.approved_geometry(Path('.'), '2026-12-26', {'effective_states': {'approved': ['D-062', 'D-063']}})

    def test_partial_opening_map_cannot_hide_gaps_or_apply_to_other_dates(self):
        baseline = dataset.load('audit/decisions/D-062.json')['targets'][0]['after']
        prior = dataset.load('audit/evidence/2026-12-17-stage3-release.json')['approved_manifest']
        partial = {**prior, 'service_date': '2026-12-26', 'decision_id': 'D-071', 'coverage': dataset.EAST_MAP_GAP}
        for change in ({'decision_id': 'D-063'}, {'service_date': '2026-12-27'}, {'coverage': None},
                       {'coverage': {**dataset.EAST_MAP_GAP, 'omitted_station_ids': ['xilin']}},
                       {'coverage': {**dataset.EAST_MAP_GAP, 'unmapped_corridors_both_directions': {}}}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'partial geometry'):
                dataset.geometry_bytes(baseline, {**partial, **change})
        with self.assertRaisesRegex(ValueError, 'relabel'):
            dataset.geometry_bytes(baseline, {**prior, 'service_date': '2026-12-26'})

    def test_stage3_release_also_requires_a_current_baseline_decision(self):
        release = dataset.load(dataset.GEOMETRY_RELEASE)
        status = {"effective_states": {"approved": [release["decision_id"]]}}
        with patch.object(dataset, "digest", side_effect=[release["inventory_sha256"], release["baseline_sha256"]]):
            with self.assertRaisesRegex(ValueError, "comparison baseline approval"):
                dataset.approved_geometry(Path("."), release["service_date"], status)

    def test_december_notes_identify_both_sides_of_geometry_replacements(self):
        root = Path("changesets/2026.12.17.1")
        notes = (root / "changes.md").read_text()
        self.assertIn("S-112 / D-028 → D-062:", notes)
        self.assertIn("S-114 / D-052 → D-063:", notes)

    def test_review_and_gate(self):
        # Git exports repository-local variables to hooks, including GIT_DIR
        # in a linked worktree. Never init/add/commit in the invoking checkout.
        isolated = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), patch.dict(os.environ, isolated, clear=True):

            def commit():
                dataset.git("add", ".")
                dataset.git(
                    "-c",
                    "user.email=test@example.invalid",
                    "-c",
                    "user.name=tests",
                    "commit",
                    "-qm",
                    "test",
                )

            dataset.git("init", "-q")
            Path("config").mkdir()
            Path("audit").mkdir()
            data = {
                "stations": [
                    {"id": "admiralty", "exits": [{"id": "A", "coordinates": [1, 2]}]}
                ]
            }
            for p in dataset.RULES:
                dataset.write(Path(p), data)
            Path(dataset.LEDGER).write_bytes(b"")
            commit()
            base = dataset.git("rev-parse", "HEAD").decode().strip()
            data["stations"][0]["exits"][0]["coordinates"] = [2, 3]
            dataset.write(Path(dataset.BASELINES[1]), data)
            self.assertEqual(
                dataset.changes(base), ["Stage 2 stations/admiralty/A: coordinates"]
            )
            with self.assertRaisesRegex(ValueError, "one new reviewed"):
                dataset.gate(base, False)
            root = Path("changesets/2026.11.01.1")
            root.mkdir(parents=True)
            dataset.write(root / "findings.json", [])
            m = {
                "version": root.name,
                "base": base,
                "run_id": "test",
                "service_date": "2026-11-01",
                "previous": None,
                "findings_sha256": dataset.digest(root / "findings.json"),
            }
            key = dataset.changes(base)[0]
            r = {
                "summary": "Correct the mapped point.",
                "reviewer": "test reviewer",
                "evidence": "Survey in test evidence",
                "signoffs": [],
                "explanations": {key: "Coordinates corrected."},
            }
            dataset.write(root / "review.json", r)
            with self.assertRaisesRegex(ValueError, "new audit sign-off"):
                dataset.notes(root, m)
            event = {
                "operation": "approve",
                "event_id": "S-001",
                "decision_id": "D-001",
                "disposition": "approved",
                "note": "Test sign-off.",
            }
            Path(dataset.LEDGER).write_text(json.dumps(event) + "\n")
            r["signoffs"] = ["S-001"]
            dataset.write(root / "review.json", r)
            with self.assertRaisesRegex(ValueError, "cite the applicable"):
                dataset.notes(root, m)
            r["explanations"][key] += " S-001"
            dataset.write(root / "review.json", r)
            self.assertIn(
                "Stage 2 stations/admiralty/A: coordinates", dataset.notes(root, m)
            )
            self.assertNotIn("Effective from:", dataset.notes(root, m))
            dataset.write(Path(dataset.GEOMETRY_RELEASE), {"coverage": dataset.EAST_MAP_GAP})
            geometry_key = dataset.changes(base)[-1]
            r['explanations'][geometry_key] = 'Same physical ways. S-001'
            dataset.write(root / 'review.json', r)
            with self.assertRaisesRegex(ValueError, 'Disclose the missing lines'):
                dataset.notes(root, m)
            r['summary'] += ' ' + dataset.EAST_MAP_NOTICE
            dataset.write(root / 'review.json', r)
            self.assertIn(dataset.EAST_MAP_NOTICE, dataset.notes(root, m))
            m["effective_from"] = m["service_date"]
            self.assertIn("Effective from: 2026-11-01 (Asia/Singapore).", dataset.notes(root, m))
            dataset.write(root / "candidate.json", m)
            dataset.git("add", ".")
            with patch.object(dataset, "verify") as verify:
                dataset.gate(base, True)
                verify.assert_called_once_with(root.name)
            (root / "review.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "Stage review inputs"):
                dataset.gate(base, True)
            commit()
            newbase = dataset.git("rev-parse", "HEAD").decode().strip()
            (root / "review.json").write_text("{ }")
            with self.assertRaisesRegex(ValueError, "immutable"):
                dataset.gate(newbase, False)
