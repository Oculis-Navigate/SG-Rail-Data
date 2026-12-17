from datetime import date
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from sg_rail_station_data.network_continuity import check_continuity
from sg_rail_station_data.network_geometry import (
    NetworkGeometryError,
    _reviewed_display_paths,
    build_coverage,
    build_gtfs_network,
    build_network_preview,
    collect_osm_geometry,
    compare_geometry,
    validate_geometry_baseline,
)
from sg_rail_station_data.sources.lta_gtfs import active_inventory


SERVICE_DATE = date.fromisoformat("2026-10-04")


def network_gtfs_zip(**overrides: str) -> bytes:
    files = {
        "feed_info.txt": (
            "feed_publisher_name,feed_publisher_url,feed_lang,feed_start_date,feed_end_date,feed_version\n"
            "Land Transport Authority,https://www.lta.gov.sg/,en,20260101,20261231,test-1\n"
        ),
        "agency.txt": "agency_name,agency_url,agency_timezone\nLTA,https://example.test,Asia/Singapore\n",
        "routes.txt": "route_id,route_short_name,route_type\nNSL,NS,1\n",
        "trips.txt": "route_id,service_id,trip_id,trip_headsign,direction_id\nNSL,DAILY,T1,North,0\n",
        "stops.txt": (
            "stop_id,stop_code,stop_name,stop_lat,stop_lon,location_type,parent_station\n"
            "A,NS1,Alpha,1.30,103.80,1,\n"
            "A_1,,Alpha Platform,1.30,103.80,0,A\n"
            "B,NS2,Beta,1.31,103.81,1,\n"
            "B_1,,Beta Platform,1.31,103.81,0,B\n"
        ),
        "stop_times.txt": "trip_id,stop_id,stop_sequence\nT1,A_1,1\nT1,B_1,2\n",
        "calendar.txt": (
            "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
            "DAILY,1,1,1,1,1,1,1,20260101,20261231\n"
        ),
        "calendar_dates.txt": "service_id,date,exception_type\n",
    }
    files.update(overrides)
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return output.getvalue()


def discovery() -> dict[str, object]:
    return {
        "version": 0.6,
        "osm3s": {"timestamp_osm_base": "2026-10-25T00:00:00Z"},
        "elements": [{
            "type": "relation", "id": 10,
            "tags": {"type": "route", "route": "subway", "ref": "NSL", "name": "NSL north"},
        }],
    }


def approved_baseline(feature: dict[str, object]) -> dict[str, object]:
    return {
        "type": "FeatureCollection",
        "metadata": {
            "schema_version": 1,
            "kind": "stage3_approved_rail_geometry_baseline",
            "status": "approved",
            "publication_allowed": False,
            "approval_scope": "comparison_baseline_not_production_release",
            "decision_id": "D-028",
            "service_date": "2026-10-04",
            "gtfs_zip_sha256": "0" * 64,
            "osm_snapshot_timestamp": "2026-10-25T00:00:00Z",
            "license": "ODbL-1.0",
            "attribution": "© OpenStreetMap contributors",
            "feature_count": 1,
            "line_ids": ["NSL", "EWL", "NEL", "CCL", "DTL", "TEL", "BPLRT", "SKLRT", "PGLRT"],
            "relation_count": 1,
            "source_relations": [],
            "reconstruction": {},
            "limitations": ["Test fixture."],
        },
        "features": [feature],
    }


def full_relation(*, railway: str = "subway") -> dict[str, object]:
    return {
        "version": 0.6,
        "elements": [
            {"type": "node", "id": 1, "lat": 1.30, "lon": 103.80},
            {"type": "node", "id": 2, "lat": 1.31, "lon": 103.81},
            {
                "type": "way", "id": 20, "version": 2, "timestamp": "2026-10-24T00:00:00Z",
                "nodes": [1, 2], "tags": {"railway": railway, "name": "Test line"},
            },
            {
                "type": "relation", "id": 10, "version": 3,
                "timestamp": "2026-10-25T00:00:00Z",
                "members": [{"type": "way", "ref": 20, "role": ""}],
                "tags": {"type": "route", "route": "subway", "ref": "NSL", "name": "NSL north"},
            },
        ],
    }


def interchange_network(second_ew_longitude="103.945"):
    raw = network_gtfs_zip(**{
        "routes.txt": "route_id,route_short_name,route_type\nEWL,EW,1\nDTL,DT,1\n",
        "trips.txt": ("route_id,service_id,trip_id,trip_headsign,direction_id\n"
                      "EWL,DAILY,T1,East,0\nEWL,DAILY,T2,West,1\nDTL,DAILY,T3,South,0\n"),
        "stops.txt": ("stop_id,stop_code,stop_name,stop_lat,stop_lon,location_type,parent_station\n"
                      "DT32,DT32,Tampines,1.35,103.941,1,\n"
                      "one,EW2,Tampines A,1.35,103.945,0,DT32\n"
                      f"two,EW2,Tampines B,1.35,{second_ew_longitude},0,DT32\n"
                      "three,DT32,Tampines A,1.35,103.941,0,DT32\n"
                      "unused,,Unused platform,1.35,103.944,0,DT32\n"
                      "EW3,EW3,Simei,1.35,103.955,1,\n"
                      "DT33,DT33,Tampines East,1.36,103.941,1,\n"),
        "stop_times.txt": ("trip_id,stop_id,stop_sequence\nT1,one,1\nT1,EW3,2\n"
                           "T2,EW3,1\nT2,two,2\nT3,three,1\nT3,DT33,2\n"),
    })
    with TemporaryDirectory() as temporary:
        gtfs = Path(temporary) / "train.zip"
        inventory = Path(temporary) / "active.json"
        gtfs.write_bytes(raw)
        inventory.write_text(json.dumps(active_inventory(raw, SERVICE_DATE)))
        return build_gtfs_network(gtfs, inventory)


class NetworkGeometryTests(unittest.TestCase):
    def test_continuity_requires_shared_nodes_and_no_intervening_stop(self):
        from sg_rail_station_data.network_continuity import _connected
        graph = {1: {2}, 2: {1, 3}, 3: {2}, 4: {5}, 5: {4}}
        self.assertTrue(_connected(graph, 1, 3, {1, 3}))
        self.assertFalse(_connected(graph, 1, 3, {1, 2, 3}))
        self.assertFalse(_connected(graph, 1, 5, {1, 5}))

    def test_endpoint_qualified_routes(self):
        from sg_rail_station_data.network_geometry import _line_id
        for route, line in [('NEL_NE16_NE18', 'NEL'), ('NSL_NS1_NS28', 'NSL'),
                            ('EWL_EW29_EW1', 'EWL'), ('EWL_CGL_CG_CG2', 'EWL'),
                            ('DTL_DT1_DT14', 'DTL'), ('TEL_TE1_TE9', 'TEL')]:
            with self.subTest(route=route):
                self.assertEqual(_line_id(route), line)
        for route in ('NEL_depot', 'NEL_NE1_TE2', 'UNKNOWN_NE1_NE2'):
            with self.assertRaises(NetworkGeometryError):
                _line_id(route)

    def test_gtfs_network_retains_station_points_and_service_pattern(self):
        raw = network_gtfs_zip()
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            zip_path = root / "GTFSScheduleTrain.zip"
            inventory_path = root / "active-stations.json"
            zip_path.write_bytes(raw)
            inventory_path.write_text(
                json.dumps(active_inventory(raw, SERVICE_DATE)), encoding="utf-8"
            )
            network, stations = build_gtfs_network(zip_path, inventory_path)
        self.assertFalse(network["publication_allowed"])
        self.assertEqual([line["id"] for line in network["lines"]], ["NSL"])
        self.assertEqual(network["patterns"][0]["station_stop_ids"], ["A", "B"])
        self.assertEqual(network["stations"][0]["codes"], ["NS1"])
        self.assertEqual(network["stations"][0]["display_codes"], ["NS1"])
        self.assertEqual(stations["features"][1]["geometry"]["coordinates"], [103.81, 1.31])

    def test_line_points_come_from_active_calls_without_moving_the_parent_pin(self):
        network, stations = interchange_network()
        station = next(s for s in network["stations"] if s["stop_id"] == "DT32")
        pin = next(f for f in stations["features"] if f["id"] == "DT32")
        self.assertEqual(station["line_coordinates"], {"EWL": [103.945, 1.35], "DTL": [103.941, 1.35]})
        self.assertEqual(station["coordinates"], [103.941, 1.35])
        self.assertEqual(pin["geometry"]["coordinates"], station["coordinates"])
        self.assertNotIn("line_coordinates", pin["properties"])
        geometry = {"features": [
            {"properties": {"line_ids": ["EWL"]}, "geometry": {"coordinates": [[103.945, 1.35], [103.955, 1.35]]}},
            {"properties": {"line_ids": ["DTL"]}, "geometry": {"coordinates": [[103.941, 1.35], [103.941, 1.36]]}},
        ]}
        self.assertEqual(build_coverage(network, geometry)["maximum_distance_metres"], 0)

    def test_platform_disagreement_and_invalid_points_block_instead_of_using_parent(self):
        for longitude, reason in [("103.946", "DT32/EWL"), ("nan", "outside"), ("", "invalid")]:
            with self.subTest(longitude=longitude), self.assertRaisesRegex(NetworkGeometryError, reason):
                interchange_network(longitude)

    def test_continuity_requires_name_and_line_point_within_250_metres(self):
        network, _ = interchange_network()
        network["patterns"] = [p for p in network["patterns"] if p["line_id"] == "EWL"]
        data = full_relation()
        first, second, way, relation = data["elements"]
        second.update(lat=1.35, lon=103.955, tags={"name": "Simei"})
        relation["tags"]["ref"] = "EWL"
        relation["members"][:0] = [{"type": "node", "role": "stop", "ref": i} for i in (1, 2)]
        manifest = {"responses": [{"line_id": "EWL", "relation_id": 10, "file": "10.json"}]}
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, lon, warnings in [("Tampines", 103.945, 0), ("Tampines", 103.941, 2),
                                        ("Tampines", 103.9473, 2), ("Other", 103.945, 2)]:
                with self.subTest(name=name, lon=lon):
                    first.update(lat=1.35, lon=lon, tags={"name": name})
                    (root / "10.json").write_text(json.dumps(data))
                    result = check_continuity(network, manifest, root)
                    self.assertEqual(result["pair_count"], 2)
                    self.assertEqual(result["review_count"], warnings)
                    self.assertEqual(result["stop_review_count"], 1 if warnings else 0)

            # A well-matched track must not hide a bad name on the other track.
            first.update(lat=1.35, lon=103.945, tags={"name": "Other"})
            (root / "10.json").write_text(json.dumps(data))
            relation["id"] = 11
            first.update(id=3, tags={"name": "Tampines"})
            relation["members"][0]["ref"] = 3
            way["nodes"][0] = 3
            (root / "11.json").write_text(json.dumps(data))
            manifest["responses"].append({"line_id": "EWL", "relation_id": 11, "file": "11.json"})
            result = check_continuity(network, manifest, root)
            self.assertEqual(result["review_count"], 0)
            self.assertEqual(result["stop_review_count"], 1)
            self.assertEqual(result["stop_reviews"][0]["relation_id"], 10)
            self.assertEqual(result["stop_reviews"][0]["reason"], "unmatched_stop")

    def test_december_yishun_overlay_requires_ordered_physical_evidence_and_is_display_only(self):
        short = {"id": "36315303a59b4eb2", "gtfs_route_id": "NSL_NS13_NS28",
                 "station_stop_ids": ["NS13", "NS18", "NS19"]}
        via = ["NS14", "NS15", "NS16", "CC15"]
        expanded = ["NS13", *via, "NS18", "NS19"]
        network = {"gtfs_zip_sha256": "59357f69cad7fe56a1fb9fbd78f7741d4011e357430713442cc776db6505513c",
                   "patterns": [short, {"id": "126cee7ebdde9e4d", "station_stop_ids": expanded}]}
        evidence = {"direction": "ordered", "via": via, "relation_id": 2312797}
        continuity = {"pairs": [{"from_stop": "NS13", "to_stop": "NS18", "pattern_ids": [short["id"]],
                                 "evidence": [evidence]}]}
        self.assertEqual(_reviewed_display_paths(network, continuity), {short["id"]: expanded})
        self.assertEqual(short["station_stop_ids"], ["NS13", "NS18", "NS19"])
        evidence["direction"] = "reverse"
        with self.assertRaisesRegex(NetworkGeometryError, "physical path"):
            _reviewed_display_paths(network, continuity)
        network["gtfs_zip_sha256"] = "0" * 64
        self.assertEqual(_reviewed_display_paths(network, continuity), {})

    def test_osm_collection_keeps_raw_evidence_and_normalizes_member_way(self):
        calls = []

        def fake_get(url, *, timeout, max_bytes):
            calls.append(url)
            document = discovery() if "interpreter?" in url else full_relation()
            return json.dumps(document).encode()

        with TemporaryDirectory() as temporary:
            source = Path(temporary) / "osm"
            geometry, manifest = collect_osm_geometry(
                active_line_ids={"NSL"},
                overpass_endpoint="https://overpass-api.de/api/interpreter",
                api_endpoint="https://api.openstreetmap.org/api/0.6",
                source_directory=source,
                timeout_seconds=1,
                max_attempts=1,
                initial_backoff_seconds=0,
                maximum_backoff_seconds=0,
                minimum_interval_seconds=0,
                http_get=fake_get,
            )
            self.assertTrue((source / "discovery.json").is_file())
            self.assertTrue((source / "relations/10.json").is_file())
        self.assertEqual(len(calls), 2)
        self.assertEqual(geometry["features"][0]["properties"]["line_ids"], ["NSL"])
        self.assertEqual(manifest["relations"][0]["way_ids"], [20])
        self.assertFalse(geometry["metadata"]["publication_allowed"])

    def test_retained_december_relations_replay_offline_without_october_override(self):
        from unittest.mock import patch
        from sg_rail_station_data.storage import read_json
        root = Path(__file__).resolve().parents[1]
        expected = read_json(root / "config/stage3-approved-geometry-baseline.geojson")
        with TemporaryDirectory() as tmp:
            gtfs = Path(tmp) / "gtfs"
            gtfs.mkdir()
            for name in ("active-stations.json", "GTFSScheduleTrain.zip"):
                (gtfs / name).touch()
            # Replay the reviewed network without bundling the licensed timetable ZIP.
            with ZipFile(root / expected["metadata"]["reconstruction"]["evidence_archive"]) as archive:
                network = json.loads(archive.read("comparison/december-network.json"))
                continuity = json.loads(archive.read("comparison/december-continuity.json"))
                coverage = json.loads(archive.read("comparison/december-coverage.json"))
            with patch("sg_rail_station_data.network_geometry.build_gtfs_network", return_value=(network, {})):
                result = build_network_preview(
                    gtfs_directory=gtfs, output_directory=Path(tmp) / "preview", repo_root=root,
                    overpass_endpoint="https://overpass-api.de/api/interpreter",
                    api_endpoint="https://api.openstreetmap.org/api/0.6", timeout_seconds=1,
                    max_attempts=1, initial_backoff_seconds=0, maximum_backoff_seconds=0,
                    minimum_interval_seconds=0, replay_reviewed_osm=True,
                    approved_baseline_path=root / "config/stage3-approved-geometry-baseline.geojson",
                    http_get=lambda *args, **kwargs: self.fail("Unexpected network access"),
                )
            manifest = read_json(result.output_directory / "manifest.json")
            self.assertIsNone(manifest["geometry_override"])
            self.assertEqual(manifest["geometry_change_count"], 0)
            self.assertEqual(manifest["osm_relation_count"], 26)
            self.assertEqual(manifest["physical_pair_count"], 427)
            self.assertEqual(manifest["stop_match_review_count"], 0)
            self.assertEqual(read_json(result.output_directory / "continuity.json"), continuity)
            self.assertEqual(read_json(result.coverage_path), coverage)
            self.assertFalse(manifest["publication_allowed"])
            self.assertEqual(read_json(result.geojson_path)["features"], expected["features"])

    def test_non_operational_osm_way_is_rejected(self):
        def fake_get(url, *, timeout, max_bytes):
            document = discovery() if "interpreter?" in url else full_relation(railway="construction")
            return json.dumps(document).encode()

        with TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(NetworkGeometryError, "non-operational way"):
                collect_osm_geometry(
                    active_line_ids={"NSL"},
                    overpass_endpoint="https://overpass-api.de/api/interpreter",
                    api_endpoint="https://api.openstreetmap.org/api/0.6",
                    source_directory=Path(temporary) / "osm",
                    timeout_seconds=1,
                    max_attempts=1,
                    initial_backoff_seconds=0,
                    maximum_backoff_seconds=0,
                    minimum_interval_seconds=0,
                    http_get=fake_get,
                )

    def test_approved_baseline_detects_geometry_change(self):
        feature = {
            "type": "Feature",
            "id": "osm-way-20",
            "geometry": {"type": "LineString", "coordinates": [[103.8, 1.3], [103.81, 1.31]]},
            "properties": {
                "source_kind": "openstreetmap_route_relation_member",
                "line_ids": ["NSL"], "relation_ids": [10], "source_version": 2,
                "source_timestamp": "2026-10-24T00:00:00Z", "railway": "subway", "way_id": 20,
            },
        }
        baseline = approved_baseline(feature)
        self.assertIs(validate_geometry_baseline(baseline), baseline)
        candidate = {"features": [json.loads(json.dumps(feature))]}
        self.assertEqual(compare_geometry(candidate, baseline)["count"], 0)
        candidate["features"][0]["geometry"]["coordinates"][1][0] += 0.0001
        changes = compare_geometry(candidate, baseline)
        self.assertEqual(changes["count"], 1)
        self.assertEqual(changes["items"][0]["fields"], ["geometry"])

    def test_coverage_reports_station_to_matching_line_distance(self):
        network = {
            "stations": [{
                "stop_id": "A", "name": "Alpha", "line_ids": ["NSL"],
                "coordinates": [103.8, 1.3],
            }]
        }
        geometry = {
            "features": [{
                "geometry": {"coordinates": [[103.8, 1.3], [103.81, 1.31]]},
                "properties": {"line_ids": ["NSL"]},
            }]
        }
        coverage = build_coverage(network, geometry)
        self.assertEqual(coverage["review_count"], 0)
        self.assertEqual(coverage["checks"][0]["distance_metres"], 0.0)
        self.assertFalse(coverage["publication_allowed"])


if __name__ == "__main__":
    unittest.main()
