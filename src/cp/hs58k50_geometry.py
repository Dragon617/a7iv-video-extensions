"""5760x3240/50p candidate data and original-CPU geometry preflight.

This is deliberately not a flashable firmware builder. The 0880 column is
shared by stock shooting modes; publishing these patches globally would break
their timing. Runtime mode isolation, secondary/AF geometry and exposure still
need integration before a CP image can be emitted.
"""
from dataclasses import dataclass
from fractions import Fraction
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[3]
BASE = 0x108000
SHA = '7b9b137d696e5972d20db7f9119076172ed8e0730805d7f0b4c31b87689e2c2b'
SOURCE = ROOT / 'build/official/extracted/nflasha8/CPAPP-B.BIN'
OUTPUTS = ((3840, 2160), (1920, 1080))


@dataclass(frozen=True)
class Geometry:
    width: int = 5760
    height: int = 3240
    left: int = 0

    def validate(self):
        # Only the reviewed 16:9 vertical window is implemented. Horizontal
        # displacement is a Bayer-aligned receiver crop, NOT a CMOS H-ROI.
        if (self.width, self.height) != (5760, 3240):
            raise ValueError('only the 5760x3240 candidate is implemented')
        if not 0 <= self.left <= 1248 or self.left % 4:
            raise ValueError('left must be a multiple of four in [0,1248]')

    def primary(self, raw):
        self.validate()
        at = 0xD95AAC + 9 * 38 - BASE
        values = list(struct.unpack_from('<19H', raw, at))
        if values != [0, 16, 12, 12, 7008, 12, 4, 0, 0,
                      34, 24, 2, 8, 3942, 8, 2, 0, 0, 0]:
            raise ValueError('unexpected official 0880 primary geometry')
        # Move discarded active columns into the outer margins. Keep the
        # twelve-column processing guards on BOTH sides and the 7064 sum.
        values[2] += self.left
        values[4] = self.width
        values[6] += 7008 - self.width - self.left
        values[13] = self.height
        assert sum(values[:9]) == 7064
        assert sum(values[9:18]) == 3318
        return struct.pack('<19H', *values)


def checked_source():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError('exact official 6.02 CP required')
    return raw


def recipe(raw, geometry=Geometry()):
    """Return reviewable byte guards; never change the official file."""
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError('exact official 6.02 CP required')
    primary = geometry.primary(raw)
    sgc = struct.pack('<IIbBBx', 428, 3360, 1, 7, 4) * 2
    period = (Fraction(428) + Fraction(4, 7)) * 3360 / 72000
    readout = (Fraction(428) + Fraction(4, 7)) * 3318 / 72000
    assert period == 20 and readout == Fraction(79, 4)
    # Matrix contains pointers to address/value records, then 18 mode bytes.
    rows = {}
    for i in range(129):
        row = 0xFB33EC + 24 * i
        ptr = struct.unpack_from('<I', raw, row - BASE)[0]
        addr = struct.unpack_from('<H', raw, ptr - 2 - BASE)[0]
        if addr in rows:
            raise ValueError('duplicate sensor matrix register')
        rows[addr] = row
    registers = {5: (4, 5), 6: (0, 0x1D), 7: (0, 3),
                 8: (0, 0x5E), 9: (0, 6), 0xE: (8, 0xF),
                 0x10: (0x29, 0x22), 0x19: (0x33, 0x2C)}
    patches = []

    def record(va, old, new, purpose):
        if raw[va - BASE:va - BASE + len(old)] != old or len(old) != len(new):
            raise ValueError(f'official byte guard failed at {va:#x}')
        patches.append(dict(va=hex(va), file=hex(va - BASE),
                            expected_hex=old.hex(), proposed_hex=new.hex(), purpose=purpose))

    for addr, (old, new) in registers.items():
        record(rows[addr] + 4 + 6, bytes([old]), bytes([new]), f'0880 CMOS r{addr:04x}')
    at = 0xD95AAC + 38 * 9
    record(at, raw[at - BASE:at - BASE + 38], primary, 'primary receiver crop')
    at = 0xD95F20 + 38 * 9 + 26
    record(at, struct.pack('<H', 81), struct.pack('<H', 67), 'secondary coarse-window height candidate')
    at = 0xD96538 + 18 * 9 + 8
    record(at, struct.pack('<H', 51), struct.pack('<H', 44), 'ZAF coarse-window timing candidate')
    at = 0xD96538 + 18 * 9 + 16
    record(at, struct.pack('<H', 2011), struct.pack('<H', 1660), 'primary half-height timing candidate')
    # PAL metadata only. These are data candidates, not permission to patch a
    # shared stock table; NTSC and stock FF30 must remain independent at runtime.
    at = 0xC98E58
    record(at, struct.pack('<IIbBBx', 488, 2950, 1, 59, 8) * 2,
           sgc, 'PAL candidate SGC metadata, both groups')
    return dict(schema=1, status='CANDIDATE_NOT_INSTALLABLE', installable=False,
        official_cp_sha256=SHA, mode='0x0880', matrix_column=6,
        sensor_scan_effective=[7008, 3240], receiver_effective=[5760, 3240],
        crop_left=geometry.left, crop_right=1248 - geometry.left,
        horizontal_crop_factor=str(Fraction(7008, 5760)),
        physical_vertical_origin_candidate=716,
        sensor_horizontal_segment_sum=7064, vertical_segment_sum=3318,
        sgc=dict(a=428, b=3360, c=1, n=7, q=4, metadata_hex=sgc.hex(),
                 modeled_period_ms=str(period), modeled_readout_ms=str(readout),
                 modeled_margin_ms=str(period-readout)),
        primary_hex=primary.hex(), patches=patches,
        outputs=[dict(width=w, height=h, downsample_per_axis=str(Fraction(5760, w)),
                      encoded_pixels_per_second=w*h*50) for w, h in OUTPUTS],
        unresolved=['Scoped mode selection and private table/request publication',
                    'Secondary/ZAF geometry and AF calibration for shortened scan',
                    'Exposure/SVR/SHR and mode-transition lifecycle',
                    'Runtime receiver/ISP/YC binding to both encoder outputs',
                    'Physical valid right edge and 50 independent frames per second'])


def preflight(raw, spec):
    """Run reviewed original CPU builders; no MMIO and no camera connection."""
    # Match the pinned emulator used by the existing SplitEE regressions.
    sys.path.insert(0, str(ROOT / 'build/test-deps/unicorn-2.1.3'))
    sys.path.insert(0, str(ROOT / 'tools/reverse'))
    import unicorn
    import execute_cp_catalog_request as catalog
    import recheck_video5002_splitee_frontend as frontend
    if unicorn.__version__ != '2.1.3':
        raise RuntimeError('run in a fresh Python process with project Unicorn 2.1.3')
    _, export = frontend.load()  # Byte-check the complete reviewed CPU closure.
    candidate = bytearray(raw)
    for patch in spec['patches']:
        off = int(patch['file'], 16)
        b = bytes.fromhex(patch['proposed_hex'])
        candidate[off:off+len(b)] = b
    requests = [catalog.execute(bytes(candidate), 0x880, 1, 0x348EA4, fill)
                for fill in (0, 165)]
    for r in requests:
        assert r['geometry'] == [5760, 3240]
        assert r['metadata_hex'] == spec['sgc']['metadata_hex']
    source = bytearray(80)
    source[:38] = bytes.fromhex(spec['primary_hex'])
    source[41] = 1
    struct.pack_into('<H', source, 52, 428)
    struct.pack_into('<ff', source, 56, 72., 396.)
    signal = bytearray(92)
    at = 0xD95F20 + 38 * 9 - BASE
    signal[:38] = candidate[at:at+38]
    struct.pack_into('<I', signal, 68, 2)
    struct.pack_into('<H', signal, 80, 1)
    struct.pack_into('<H', signal, 90, 1)
    control = raw[0xBF6118-BASE:0xBF6118-BASE+36]
    results = []
    for wh in OUTPUTS:
        pair = [frontend.calculate(raw, export, bytes(source), bytes(signal), control, wh,
                 fill, parameters12=struct.pack('<IIHH', 0, 0, 3, 2)) for fill in (0, 165)]
        for run in pair:
            assert run['return_r0'] == 0
            left, right = [x['geometry_190'] for x in run['outputs']]
            assert left[:4] == [0, 0, wh[0]//2, wh[1]]
            assert right[:4] == [wh[0]//2, 0, wh[0]//2, wh[1]]
            windows = []
            for output in run['outputs']:
                # Original primary IIF word15 (stock descriptor+33C).
                packed = struct.unpack_from('<I', bytes.fromhex(output['hex']), 0xD4)[0]
                windows.append([packed & 0x3FFF, (packed >> 16) & 0x3FFF])
            assert windows[0][0] == 28 + spec['crop_left']
            assert windows[1][1] == 28 + spec['crop_left'] + 5760 + 24 - 1
            assert windows[0][0] < windows[1][0] <= windows[0][1] < windows[1][1]
            run['primary_iif_inclusive_windows'] = windows
        for side in (0, 1):
            a, b = [r['outputs'][side] for r in pair]
            assert a['written_offsets'] == b['written_offsets']
            av, bv = bytes.fromhex(a['hex']), bytes.fromhex(b['hex'])
            assert all(av[i] == bv[i] for i in a['written_offsets'])
        results.append(dict(target=list(wh), executions=pair))
    return dict(status='PASS_OFFLINE_ONLY', installable=False,
                emulator=unicorn.__version__, requests=requests, outputs=results,
                limits='Original CPU arithmetic only. Source clock tail and processing factors are explicit fixtures. '
                       'Secondary geometry follows the stock coarse-window model; no physical sampling or AF calibration proof.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT/'build/dev/hs58k50-geometry')
    parser.add_argument('--left', type=int, default=0)
    args = parser.parse_args()
    raw = checked_source()
    spec = recipe(raw, Geometry(left=args.left))
    result = preflight(raw, spec)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, value in [('candidate.json', spec), ('offline-validation.json', result)]:
        (args.out/name).write_text(json.dumps(value, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(dict(status=result['status'], installable=False, output=str(args.out.resolve()))))


if __name__ == '__main__':
    main()
