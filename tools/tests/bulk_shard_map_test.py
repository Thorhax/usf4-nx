"""Port 1268 (MPayne3-nx, 2026-12-26; tools/bulk_shard_map.py, tools/localize_native.py's write_list): the shard of every
bulk copy read back from a profile's .gcda files, kept by write_list whatever the headers' sizes are now; new copies fill the
lightest shard; without bulk_shards.txt, or with RENUT_LOCALIZE_PGO_LAYOUT=0, the size balance as before.

    python tools/tests/bulk_shard_map_test.py
"""
import contextlib
import io
import os
import struct
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import bulk_shard_map as bsm  # noqa: E402
import localize_native as ln  # noqa: E402
import pgo_activity  # noqa: E402


def gcda(names):
    out = b'adcg' + b'*16B' + struct.pack('<II', 1, 0)
    for n in names:
        out += struct.pack('<IIIII', 0x01000000, 12, pgo_activity.profile_id(n), 1, 2)
        out += struct.pack('<IIQ', 0x01A10000, 8, 7)
    return out + struct.pack('<I', 0)


def main():
    bad = []
    names = ['sub_8220%04X' % (i * 16) for i in range(40)]
    trained = {n: (i * 7) % 3 for i, n in enumerate(names[:30])}  # ten copies are new
    saved = ln.SHARDS, ln.PGO_DIR, ln.PGO_SHARD, os.environ.pop('RENUT_LOCALIZE_PGO_LAYOUT', None)
    with tempfile.TemporaryDirectory() as d:
        prof, hot = os.path.join(d, 'pgo-inplace'), os.path.join(d, 'hot')
        os.makedirs(prof)
        os.makedirs(hot)
        for k in range(3):
            with open(os.path.join(prof, f'CMakeFiles#renut.dir#src#cpu#banjo_hot_shard_{k}.cpp.gcda'), 'wb') as f:
                f.write(gcda([n for n in trained if trained[n] == k] + ['not_a_copy']))
        if bsm.profile_layout(prof, names) != trained:
            bad.append('the layout read from the profile')
        for i, n in enumerate(names):
            with open(os.path.join(hot, f'n_{ln.identifier(n)}.h'), 'w') as f:
                f.write('x' * (100 + 37 * ((i * 11) % 40)))
        entries = [(n, {}, 'a copy') for n in names]
        ln.SHARDS, ln.PGO_DIR, ln.PGO_SHARD = 3, prof, 0

        def layout():
            with contextlib.redirect_stdout(io.StringIO()):
                ln.write_list([], hot, entries)
            return bsm.current_layout(hot)
        try:
            by_size = layout()
            if set(by_size) != set(names) or all(by_size[n] == trained[n] for n in trained):
                bad.append('without the file: the size balance')
            with open(os.path.join(prof, bsm.FILE), 'w') as f:
                f.write('# a comment\nbroken line here\n' + ''.join(f'{n} {k}\n' for n, k in trained.items()) +
                        'sub_82209999 1\n' + f'{names[35]} 99\n')  # one that is gone, one in a shard that is gone
            now = layout()
            if set(now) != set(names) or any(now[n] != k for n, k in trained.items()):
                bad.append('a copy left its shard')
            sizes = [sum(os.path.getsize(os.path.join(hot, f'n_{ln.identifier(n)}.h')) for n in now if now[n] == k)
                     for k in range(3)]
            if max(sizes) - min(sizes) > 100 + 37 * 40:
                bad.append(f'the new copies do not fill the lightest shard: {sizes}')
            os.environ['RENUT_LOCALIZE_PGO_LAYOUT'] = '0'
            if layout() != by_size:
                bad.append('RENUT_LOCALIZE_PGO_LAYOUT=0')
        finally:
            ln.SHARDS, ln.PGO_DIR, ln.PGO_SHARD = saved[:3]
            os.environ.pop('RENUT_LOCALIZE_PGO_LAYOUT', None)
            if saved[3] is not None:
                os.environ['RENUT_LOCALIZE_PGO_LAYOUT'] = saved[3]
    if len(bsm.copies()) != len([1 for line in open(bsm.BULK, encoding='utf-8') if line.strip() and line[0] != '#']):
        bad.append('the bulk list is not read whole')
    for b in bad:
        print('FAIL:', b)
    print('bulk_shard_map_test:', 'FAILED' if bad else 'OK')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
