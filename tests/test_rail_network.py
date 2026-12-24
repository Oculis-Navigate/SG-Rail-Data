import csv
import io
import unittest
from sg_rail_station_data.rail_network import fingerprint_tables, LEGACY_BINDINGS, fingerprint_valid


def fixture():
    tables = (
        'stop_id,stop_code,stop_name,parent_station\nTE1,TE1,Alpha,\nTE2,TE2,Bravo,\nTE3,TE3,Charlie,\nTE1_GTFS,,Alpha boarding point,TE1\nTE2_GTFS,,Bravo boarding point,TE2\nTE3_GTFS,,Charlie boarding point,TE3\n',
        'route_id,route_short_name,route_type\nTEL,TEL,1\n',
        'route_id,service_id,trip_id,trip_headsign\nTEL,DAILY,FULL,Charlie\nTEL,DAILY,SHORT,Bravo\nTEL,DAILY,TERMINAL,Alpha\n',
        'trip_id,stop_id\nFULL,TE3_GTFS\nFULL,TE1_GTFS\nFULL,TE2_GTFS\nSHORT,TE1_GTFS\nSHORT,TE2_GTFS\nTERMINAL,TE1_GTFS\n',
    )
    return [list(csv.DictReader(io.StringIO(s))) for s in tables]


class RailNetworkTests(unittest.TestCase):
    def test_opening_te_spelling_is_an_exact_one_way_binding(self):
        from sg_rail_station_data.rail_network import binding_for_reference as bind
        archive = '4597ddbe23e7c661df533f5c2c8974dc9c06ede1da0b1c1f9e07225c97bfdef0'
        expected = 'rail-network-v1:a68af7b2f488390d14b303f913c1a542975aab0ed5082a711106a8e923e6bddd'
        current = 'rail-network-v1:86c6657248a829765aebadb9957e899b470a805b769a3a912ce23c603e79ebd2'
        other = 'rail-network-v1:' + 'b' * 64
        self.assertEqual(bind(archive, expected, current), expected)
        for a, b, c in [('a' * 64, expected, current), (archive, other, current),
                        (archive, expected, other), (archive, current, expected)]:
            self.assertEqual(bind(a, b, c), c)

    def test_shared_golden_and_timetable_only_update(self):
        stops, routes, trips, calls = fixture()
        expected = 'rail-network-v1:5597a8a3a6fc0bd2e7166b33a650526db9853b8ea3e51d15fac466f675c76695'
        self.assertEqual(fingerprint_tables(stops, routes, trips, calls), expected)
        routes.append({'route_id':'EXTRA','route_short_name':'TEL','route_type':'1'})
        trips.append({'route_id':'EXTRA','trip_id':'NEW'})
        calls.extend([{'trip_id':'NEW','stop_id':'TE1_GTFS','departure_time':'09:00:00'}, {'trip_id':'NEW','stop_id':'TE2_GTFS'}])
        self.assertEqual(fingerprint_tables(stops[::-1], routes, trips[::-1], calls[::-1]), expected)
        routes[-1]['route_short_name'] = 'NSL'
        self.assertNotEqual(fingerprint_tables(stops, routes, trips, calls), expected)

    def test_physical_change_decimal_spelling_and_foreign_key(self):
        stops, routes, trips, calls = fixture()
        stops[0]['stop_lat'] = '01.3000'; original = fingerprint_tables(stops,routes,trips,calls)
        stops[0]['stop_lat'] = '+1.3'; self.assertEqual(fingerprint_tables(stops,routes,trips,calls),original)
        stops[0]['stop_lat'] = '1.30001'; self.assertNotEqual(fingerprint_tables(stops,routes,trips,calls),original)
        stops[0]['platform_code'] = 'A'; self.assertNotEqual(fingerprint_tables(stops,routes,trips,calls),original)
        with self.assertRaises(ValueError): fingerprint_tables(stops+[stops[0]],routes,trips,calls)
        with self.assertRaises(ValueError): fingerprint_tables(stops,routes,trips,calls+[{'trip_id':'NEW','stop_id':'TE1'}])
        self.assertTrue(all(fingerprint_valid(x) for x in LEGACY_BINDINGS.values()))
