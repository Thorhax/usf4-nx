#!/usr/bin/env python3
"""banjo-nx (2026-12-19, the porting prompt's step 6: natives_find's "check by hand" rows): which of them can go in.

natives_find.py marks a match "check by hand" when its signature is shorter than 12 words or matches in more than one place:
the signature is hashed at every aligned word of the code, so a short one can match inside a longer function. A row is a
native for this game only when its match is a WHOLE function of this game: it starts at a function of the generated table
(app/generated/renut_init.cpp) and the next function starts right after its last word (zero words between allowed). Then the
instructions are the native's original's up to addresses (the signature says so), and what is left to check is the
addresses the native's own code names: its guest calls (C::__imp__sub_X / C::sub_X) and data addresses (0x8XXXXXXX,
LA(hi, lo)). This tool reads each row's native block (natives/ or app/src/cpu/hot/sdk/), and sorts the rows:

  whole+self   a whole function, the native names no guest address: it goes in as it is.
  whole+calls  a whole function, the native calls guest code: each call is this game's bl at the same place (mapped here
               when the native names as many distinct callees as this game's function has distinct bl targets, in order).
  whole+data   a whole function, the native reads data at a guest address: this game's address by hand (--addr).
  part         the match is inside a longer function (or not at a function start): no native for it.
  no code      the row has no code here.

    python tools/banjo_natives_check.py out/natives_found.csv out/renut_image.bin [--csv out/natives_check.csv]
"""
import argparse
import csv
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from banjo_lib_natives import blocks  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def native_block(code_path, nid):
    p = os.path.join(ROOT, code_path)
    if not os.path.isfile(p):
        return None
    text = open(p, encoding='utf-8').read().replace('\r\n', '\n')
    for s, e, n in blocks(text):
        if n == nid:
            return text[s:e]
    return None


def code_of(block):
    return '\n'.join(line.split('//')[0] for line in block.split('\n'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('found_csv')
    ap.add_argument('image')
    ap.add_argument('--csv', default='')
    ap.add_argument('--all', action='store_true', help='every row, not only "check by hand"')
    a = ap.parse_args()
    img = open(a.image, 'rb').read()
    base = 0x82000000

    def word(addr):
        return struct.unpack_from('>I', img, addr - base)[0]

    init = open(os.path.join(ROOT, 'app/generated/renut_init.cpp'), encoding='utf-8', errors='replace').read()
    table = {int(x, 16): n for x, n in re.findall(r'\{ 0x([0-9A-F]{8}), ([A-Za-z_][A-Za-z0-9_]*) \}', init)}
    starts = sorted(table)
    import bisect
    rows = [r for r in csv.DictReader(open(a.found_csv, encoding='utf-8')) if a.all or r['sure'] == 'check by hand']
    out = []
    for r in rows:
        addr, words = int(r['address'], 16), int(r['words'])
        nid = r['id'].lstrip('S') if r['code'].startswith('natives/') else r['id']
        res = {'address': r['address'], 'name': table.get(addr, ''), 'id': r['id'], 'words': words, 'places': r['places'],
               'from': r['from'], 'code': r['code'], 'class': '', 'calls': '', 'data': '', 'why': ''}
        if r['code'].startswith('not') or not r['code']:
            res['class'], res['why'] = 'no code', r['code']
            out.append(res)
            continue
        if addr not in table:
            res['class'], res['why'] = 'part', 'not a function start'
            out.append(res)
            continue
        i = bisect.bisect_right(starts, addr)
        nxt = starts[i] if i < len(starts) else None
        end = addr + 4 * words
        if nxt is None or nxt < end or any(word(x) != 0 for x in range(end, nxt, 4)):
            res['class'] = 'part'
            res['why'] = 'the function runs on to %08X (%d words, the match %d)' % (nxt or 0, ((nxt or end) - addr) // 4, words)
            out.append(res)
            continue
        code_file = r['code'].split(' ')[0]
        if code_file.endswith('banjo_hand_natives.h') and r['id'].startswith('S'):
            # Katamari's ported SDK natives: their headers are app/src/cpu/hot/sdk/katamari_sdk_*_natives.h
            blk = None
            for f in sorted(os.listdir(os.path.join(ROOT, 'app/src/cpu/hot/sdk'))):
                if f.startswith('katamari_sdk_') and f.endswith('_natives.h') and f != 'katamari_sdk_natives.h':
                    blk = native_block('app/src/cpu/hot/sdk/' + f, r['id'][1:])
                    if blk:
                        code_file = 'app/src/cpu/hot/sdk/' + f
                        break
            nid = r['id'][1:]
            m = re.search(r'(?:ported|Ported)[^\n]*?from PGR4(?: native)? ([0-9A-F]{8})', blk or '')
            if m:
                # the natives library has PGR4's own (natives/pgr4/sdk/): taken from there, as the other PGR4 natives here
                for f in sorted(os.listdir(os.path.join(ROOT, 'natives/pgr4/sdk'))):
                    b2 = native_block('natives/pgr4/sdk/' + f, m.group(1))
                    if b2:
                        blk, code_file, nid = b2, 'natives/pgr4/sdk/' + f, m.group(1)
                        res['id'] = m.group(1)
                        break
        else:
            blk = native_block(code_file, nid)
            if blk is None and code_file.startswith('natives/'):
                # the library's code column names another file of the same game: look through that game's folder
                game_dir = os.path.join(ROOT, *code_file.split('/')[:2])
                for dirpath, _, files in os.walk(game_dir):
                    for f in sorted(files):
                        if f.endswith('.h') and blk is None:
                            rel = os.path.relpath(os.path.join(dirpath, f), ROOT).replace(os.sep, '/')
                            blk = native_block(rel, nid)
                            if blk:
                                code_file = rel
        res['code'] = code_file
        if blk is None:
            res['class'], res['why'] = 'no code', 'n_%s not found in %s' % (nid, code_file)
            out.append(res)
            continue
        c = code_of(blk)
        calls = list(dict.fromkeys(re.findall(r'C::(?:__imp__)?(sub_[0-9A-F]{8}|[A-Za-z_]\w*)\(', c)))
        data = sorted(set(re.findall(r'0x8[0-9A-Fa-f]{7}u?\b', c)) | set(re.findall(r'LA\(-?\d+, ?-?\d+\)', c)))
        data = [d for d in data if d.rstrip('u').upper() not in ('0X80000000',)]
        guest = [x for x in calls if x.startswith('sub_')]
        # A native that takes the calls struct and calls through a helper of its file (PGR3's unwind funclets:
        # Funclet<K, WHICH, C>, whose callee is PGR3's for each WHICH) calls guest code too.
        helper = re.findall(r'return (\w+)<([^>]*\bC\b[^>]*)>\(ctx', c)
        if not calls and helper and re.search(r'template <class C, class S>', c):
            calls = ['%s<%s>' % h for h in helper]
        res['data'] = ' '.join(data)
        if data:
            hi = {}
            ours_data = []
            for x in range(addr, end, 4):
                w = word(x)
                op, rd, ra, imm = w >> 26, (w >> 21) & 31, (w >> 16) & 31, w & 0xFFFF
                simm = imm - 0x10000 if imm & 0x8000 else imm
                if op == 15 and ra == 0:  # lis
                    hi[rd] = (simm << 16) & 0xFFFFFFFF
                elif op in (14, 32, 34, 36, 38, 40, 48, 50) and ra in hi:  # addi, lwz, lbz, stw, stb, lhz, lfs, lfd
                    ours_data.append('%08X' % ((hi[ra] + simm) & 0xFFFFFFFF))
            res['data'] += ' | ours ' + ' '.join(dict.fromkeys(ours_data))
        if not calls and not data:
            res['class'] = 'whole+self'
        elif data:
            res['class'] = 'whole+data'
        else:
            res['class'] = 'whole+calls'
        if calls:
            bls = []
            for x in range(addr, end, 4):
                w = word(x)
                if (w >> 26) == 18 and (w & 1):  # bl
                    off = w & 0x03FFFFFC
                    if off & 0x02000000:
                        off -= 0x04000000
                    t = (x + off) & 0xFFFFFFFF
                    if t not in bls:
                        bls.append(t)
            ours = [table.get(t, 'sub_%08X' % t) for t in bls]
            # an import thunk keeps its name in both games
            ours_guest = [n for n in ours if not n.startswith('__imp__')]
            pairs = []
            if calls and calls[0].endswith('>') and '<' in calls[0]:
                res['calls'] = 'BY HAND: through the helper %s; ours %s' % (calls, ours)
            elif len(guest) == len(ours_guest):
                pairs = ['%s=%s' % (g[4:], n) for g, n in zip(guest, ours_guest)]
                res['calls'] = ' '.join(pairs) + ' | ' + ','.join('__imp__' + n if not n.startswith('__imp__') else n for n in ours)
            else:
                res['calls'] = 'BY HAND: native %s / ours %s' % (calls, ours)
        out.append(res)
    from collections import Counter
    print(Counter(o['class'] for o in out))
    for o in out:
        print('%s %-12s %-34s n_%-9s %2d words %3s places  %s %s %s' % (
            o['address'], o['class'], o['name'][:34], o['id'], o['words'], o['places'], o['calls'][:120], o['data'], o['why']))
    if a.csv:
        with open(a.csv, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, list(out[0]), lineterminator='\n')
            w.writeheader()
            w.writerows(out)


if __name__ == '__main__':
    main()
