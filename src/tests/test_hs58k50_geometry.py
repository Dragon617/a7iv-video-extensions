"""Bounded original-CPU regression for the isolated 5.76K candidate."""
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'tools/hs4k/cp'))
from hs58k50_geometry import Geometry, checked_source, recipe, preflight


class GeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = checked_source()

    def test_full_scan_is_preserved_and_only_receiver_moves(self):
        for left in (0, 624, 1248):
            spec = recipe(self.raw, Geometry(left=left))
            h = struct.unpack('<19H', bytes.fromhex(spec['primary_hex']))
            self.assertEqual(h[:9], (0, 16, 12+left, 12, 5760, 12, 1252-left, 0, 0))
            self.assertEqual(sum(h[:9]), 7064)
            self.assertEqual(h[9:], (34, 24, 2, 8, 3240, 8, 2, 0, 0, 0))
            self.assertFalse(spec['installable'])
            self.assertEqual(spec['sgc']['modeled_margin_ms'], '1/4')
            self.assertEqual([o['downsample_per_axis'] for o in spec['outputs']], ['3/2', '3'])
            self.assertEqual(len(spec['patches']), 13)

    def test_fail_closed(self):
        for left in (-4, 1, 626, 1252):
            with self.assertRaises(ValueError):
                recipe(self.raw, Geometry(left=left))
        with self.assertRaises(ValueError):
            recipe(self.raw, Geometry(width=5800))
        damaged = bytearray(self.raw)
        damaged[0] ^= 1
        with self.assertRaises(ValueError):
            recipe(bytes(damaged))

    def test_secondary_candidate_is_anchored_to_stock_crop_rows(self):
        rows={}
        for i in range(129):
            at=0xfb33ec+24*i-0x108000
            dst=struct.unpack_from('<I',self.raw,at)[0]
            addr=struct.unpack_from('<H',self.raw,dst-2-0x108000)[0]
            rows[addr]=self.raw[at+4:at+24]
        columns=set()
        for index in range(30):
            col=struct.unpack_from('<I',self.raw,0xfb401c-0x108000+4*index)[0]
            if not rows[5][col]&4: continue
            columns.add(col)
            sec=struct.unpack_from('<19H',self.raw,0xd95f20-0x108000+38*index)
            derived=struct.unpack_from('<9H',self.raw,0xd96538-0x108000+18*index)
            self.assertEqual(sec[13],2*rows[16][col]-1)
            self.assertEqual(derived[4],rows[25][col])
        self.assertEqual(len(columns),10)

    def test_original_request_and_paired_builder(self):
        spec = recipe(self.raw, Geometry(left=624))
        result = preflight(self.raw, spec)
        self.assertEqual(result['status'], 'PASS_OFFLINE_ONLY')
        for row in result['outputs']:
            for run in row['executions']:
                self.assertEqual(run['primary_iif_inclusive_windows'], [[652, 3827], [3172, 6435]])
        # Shift to the left edge: actual original packer must follow the crop,
        # not merely the request's nominal active width.
        shifted = preflight(self.raw, recipe(self.raw))
        for row in shifted['outputs']:
            for run in row['executions']:
                self.assertEqual(run['primary_iif_inclusive_windows'][0][0], 28)
                self.assertEqual(run['primary_iif_inclusive_windows'][1][1], 5811)


if __name__ == '__main__':
    unittest.main()
