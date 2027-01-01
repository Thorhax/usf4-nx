"""Game-code idea 24 (tools/pgo_activity.py): GCC's profile_id of a generated function's name, and the GCC 12 .gcda
records (16-byte header, an all-zero counter record with a negative length and no payload).

    python tools/tests/pgo_activity_test.py
"""
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pgo_activity as pa  # noqa: E402

# idents GCC wrote for these functions in the 1.0.2 console PGO run of Beautiful Katamari (pgo-inplace,
# renut_recomp.20.cpp.gcda)
KNOWN = {'__imp__sub_829B5D10': 6966809, '__imp__sub_829B1674': 295556351, '__imp__sub_829B15CC': 1615270622}


def main():
    bad = [n for n, i in KNOWN.items() if pa.profile_id(n) != i]
    if bad:
        sys.exit('FAIL: profile_id of %s' % bad)
    w = lambda *v: struct.pack('<' + 'I' * len(v), *v)  # noqa: E731
    data = (b'adcg' + w(0x42363140, 1, 2)                        # magic, version, stamp, checksum
            + w(pa.TAG_FUNCTION, 12, 111, 0, 0)                   # ident 111
            + w(pa.TAG_ARCS, 24) + struct.pack('<QQQ', 5, 0, 7)  # three arcs
            + w(pa.TAG_FUNCTION, 12, 222, 0, 0)                   # ident 222
            + w(pa.TAG_ARCS, (0x100000000 - 32) & 0xFFFFFFFF))   # four zero arcs, no payload
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'x.gcda')
        open(p, 'wb').write(data)
        got = pa.read_gcda(p)
    if got != [[111, [5, 0, 7]], [222, [0, 0, 0, 0]]]:
        sys.exit('FAIL: read_gcda gave %s' % got)
    print('pgo_activity_test: OK')


if __name__ == '__main__':
    main()
