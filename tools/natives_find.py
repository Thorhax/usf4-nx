#!/usr/bin/env python3
"""Which natives of natives/ (the hand-written natives of every port) a game's code contains.

  python tools/natives_find.py out/renut_image.bin [--xdk 2.0.6132] [--min-words 12] [--csv out/natives_found.csv]

Looks for each native's original function by signature (natives/signatures.json: hashes of the function's words with the
link addresses masked out, no game code; crt_signatures.py's format) in the generator's image dump, and prints for every
match: the function's address in this game, the native, the registers it must leave exact, and where its code is. A
match means the same instructions up to addresses, so the same native serves; the native still goes in front of its copy
under the guard and is checked like any other (natives/README.md).

Then --xdk lists the library natives of the nearest XDK builds that did not match: the same C runtime or Direct3D function is
often there with a few instructions changed, and the native is the pattern to adapt.
"""
import argparse
import csv
import json
import os
import re
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crt_signatures as sig  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def find(image, db, min_words=0):
    """[(address in the image, signature, how many places match it)]"""
    wanted = {}
    for s in db['signatures']:
        if s['words'] >= min_words:
            wanted.setdefault(int(s['anchor_crc32'], 16), []).append(s)
    hits = []
    for rva, size in image.code:
        blob = image.data[rva:rva + (size & ~3)]
        view = memoryview(blob)
        for at in range(0, len(blob) - 4 * sig.ANCHOR + 1, 4):
            for s in wanted.get(zlib.crc32(view[at:at + 4 * sig.ANCHOR]), ()):
                start = at - 4 * s['anchor']
                if start < 0 or start + 4 * s['words'] > len(blob):
                    continue
                masks = [int(s['mask'][i:i + 8], 16) for i in range(0, len(s['mask']), 8)]
                if sig.digest(struct.unpack_from('>%dI' % s['words'], blob, start), masks) == s['sha256']:
                    hits.append((image.base + rva + start, s))
    count = {}
    for _, s in hits:
        count[id(s)] = count.get(id(s), 0) + 1
    return [(a, s, count[id(s)]) for a, s in sorted(hits, key=lambda h: h[0])]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('image')
    ap.add_argument('--xdk', default='', help="the game's XDK build, e.g. 2.0.6132")
    ap.add_argument('--min-words', type=int, default=12, help='shorter functions are only listed, to check by hand')
    ap.add_argument('--csv', default='')
    ap.add_argument('--base', default='', help="the image's load address, when its header has none (Hexic HD: 92000000)")
    ap.add_argument('--library', default=os.path.join(ROOT, 'natives'))
    a = ap.parse_args()
    rows = {(r['port'], r['address'].upper()): r
            for r in csv.DictReader(open(os.path.join(a.library, 'natives.csv'), encoding='utf-8'))}
    db = json.load(open(os.path.join(a.library, 'signatures.json'), encoding='utf-8'))
    image = sig.Image(a.image)
    if a.base:
        image.base = int(a.base, 16)
    by_address = {}
    for address, s, n in find(image, db):
        r = rows.get((s['source'], s['address']))
        if r:
            by_address.setdefault(address, []).append((r, s, n))
    out, matched = [], set()
    for address, found in sorted(by_address.items()):
        # several ports have the same function: the one whose code is here, the base's own first
        found.sort(key=lambda x: (x[0]['code'].startswith('not'), not x[0]['code'].startswith('app/'), x[0]['game']))
        r, s, n = found[0]
        matched.update((f[0]['port'], f[0]['address']) for f in found)
        sure = 'yes' if n == 1 and s['words'] >= a.min_words else 'check by hand'
        out.append({'address': '%08X' % address, 'sure': sure, 'words': s['words'], 'places': n, 'kind': r['kind'],
                    'function': r['function'], 'id': r['id'], 'exact': r['exact'], 'from': '%s %s' % (r['game'], r['address']),
                    'what': r['what'], 'code': r['code']})
        print('%08X  %-13s %4d words  n_%s of %s (%s)\n          %s\n          code: %s%s' % (
            address, 'found' if sure == 'yes' else sure, s['words'], r['id'], r['game'], r['kind'],
            (r['function'] + ': ' if r['function'] else '') + r['what'][:110], r['code'],
            '  exact=' + r['exact'] if r['exact'] else ''))
    with_code = [o for o in out if not o['code'].startswith('not')]
    print('natives_find: %d functions of this game have a native here (%d with its code, %d of those to check by hand), by '
          '%d signatures' % (len(out), len(with_code), sum(1 for o in with_code if o['sure'] != 'yes'), len(db['signatures'])))
    if a.csv and out:
        with open(a.csv, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, list(out[0]), lineterminator='\n')
            w.writeheader()
            w.writerows(out)
        print('natives_find: written to', a.csv)
    m = re.search(r'(\d{4,5})\s*$', a.xdk.split(' ')[0])
    if m:
        build = int(m.group(1))
        near = [r for k, r in rows.items() if r['kind'].startswith('XDK') and k not in matched and r['function']
                and r['function'] not in {o['function'] for o in out} and not r['code'].startswith('not')]
        best = {}
        for r in near:
            d = abs(int(r['xdk'].split('.')[-1] or 0) - build) if re.match(r'2\.0\.\d+$', r['xdk']) else 99999
            if r['function'] not in best or d < best[r['function']][0]:
                best[r['function']] = (d, r)
        for name, (d, r) in sorted(best.items()):
            print('  not matched, nearest: %-34s XDK %s (%s %s), %s' % (name[:34], r['xdk'], r['game'], r['address'], r['code']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
