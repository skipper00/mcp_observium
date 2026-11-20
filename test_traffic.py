import copy
import unittest
from unittest.mock import patch
import httpx
import traffic

def fixture():
    prints = [{'comment': 'Bits/s Last Avg Max 95th'}]
    for label in ('In', 'Out'):
        prints.append({'line': label})
        prints.extend({'gprint': v} for v in ('20 ', '10.5 ', '20 ', '19 '))
    return {'meta': {'start': 0, 'end': 6000, 'step': 300,
                     'legend': ['', 'Out', '', 'In '], 'gprints': prints},
            'data': [[999, -float(i+1), 999, float(i+1)] for i in range(20)]}

class TrafficTests(unittest.TestCase):
    def test_labels_sign_and_units(self):
        h = traffic.normalize(fixture(), 0, 6000)
        self.assertEqual(h['samples'][0]['in_bps'], 1)
        self.assertEqual(h['samples'][0]['out_bps'], 1)
        self.assertEqual(h['quality']['in']['coverage_fraction'], 1)

    def test_nearest_rank_and_comparison(self):
        r = traffic.calculate(traffic.normalize(fixture(), 0, 6000), 'in', 95, .95)
        self.assertEqual(r['value_bps'], 19)
        self.assertTrue(r['comparison']['within_display_rounding'])
        self.assertEqual(traffic.display_value('12.34M')['bps'], 12340000)
        self.assertEqual(traffic.display_value('NaN')['bps'], None)

    def test_missing_not_zero_and_coverage(self):
        p = fixture()
        p['data'][0][3] = None
        p['data'][1][3] = None
        h = traffic.normalize(p, 0, 6000)
        self.assertEqual(h['quality']['in']['coverage_fraction'], .9)
        self.assertEqual(traffic.calculate(h, 'in', 95, .95)['status'], 'insufficient_data')

    def test_all_missing(self):
        p = fixture()
        for row in p['data']: row[3] = None
        self.assertIsNone(traffic.calculate(traffic.normalize(p, 0, 6000), 'in', 95, 0)['value_bps'])

    def test_boundaries(self):
        h = traffic.normalize(fixture(), 301, 901)
        self.assertEqual([s['timestamp'] for s in h['samples']], [600, 900])

    def test_unsupported_schema_fails(self):
        for change in ('labels', 'shape', 'sign', 'units', 'step'):
            p = fixture()
            if change == 'labels': p['meta']['legend'][0] = 'In'
            if change == 'shape': p['data'][0] = []
            if change == 'sign': p['data'][0][1] = 12
            if change == 'units': p['meta']['gprints'][0]['comment'] = 'Bytes/s'
            if change == 'step': p['meta']['step'] = 0
            with self.assertRaises(ValueError): traffic.normalize(p, 0, 6000)

    def test_default_30_days(self):
        with patch.object(traffic.time, 'time', return_value=3000000):
            self.assertEqual(traffic.time_range(None, None), (408000, 3000000))
        for args in ((None, 10), (20, 10), (0, 400*86400)):
            with self.assertRaises(ValueError): traffic.time_range(*args)

    def test_http_export(self):
        client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=fixture())))
        with patch.object(traffic.httpx, 'Client', return_value=client):
            h = traffic.fetch_history('https://example/api/v0', ('fake', 'fake'),
                                      lambda p: {'ports': {'1': {'port_id': 1}}}, 1, 0, 6000)
            self.assertEqual(len(h['samples']), 20)

if __name__ == '__main__': unittest.main()
