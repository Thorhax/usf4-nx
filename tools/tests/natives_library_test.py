#!/usr/bin/env python3
"""natives/ (port 754): every row's code is there, no file holds recompiled game code or a private path, the signatures are
well formed, and tools/natives_find.py finds a function moved to another address (a made-up image, no game file needed).
  python tools/tests/natives_library_test.py
"""
import csv
import json
import os
import re
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import crt_signatures as sig  # noqa: E402
import natives_find  # noqa: E402

bad = []
LIB = os.path.join(ROOT, 'natives')
rows = list(csv.DictReader(open(os.path.join(LIB, 'natives.csv'), encoding='utf-8')))
db = json.load(open(os.path.join(LIB, 'signatures.json'), encoding='utf-8'))
for r in rows:
    if not r['code'].startswith('not included') and not os.path.isfile(os.path.join(ROOT, r['code'])):
        bad.append('no file: %s %s -> %s' % (r['port'], r['address'], r['code']))
if len({(r['game'], r['address']) for r in rows}) != len(rows):
    bad.append('a native twice')
keys = {(r['port'], r['address']) for r in rows}
# Natives that do not work in their own game stay out: Blur's sound update stopped the music on the Switch.
for port, address in (('blur-nx', '822D2378'),):
    if (port, address) in keys or any(s['address'] == address and s['source'] == port for s in db['signatures']):
        bad.append('a removed native is back: %s %s' % (port, address))
for s in db['signatures']:
    if (s['source'], s['address']) not in keys or len(s['mask']) != 8 * s['words'] or len(s['sha256']) != 64:
        bad.append('signature ' + s['name'])
labels = re.compile(r'^\s*(loc|L|lab|label)_[0-9A-Fa-f]{8}:', re.M)
private = re.compile(r'\b[A-Z]:[\\/]\w|\b192\.168\.\d|[\w.]+@(?!users\.noreply)[\w-]+\.(com|me|net|org)\b')
for dp, _, fs in os.walk(LIB):
    for f in fs:
        t = open(os.path.join(dp, f), encoding='utf-8').read()
        if labels.search(t):
            bad.append('jump labels of recompiled code: ' + f)
        m = private.search(t)
        if m:
            bad.append('private: %s: %s' % (f, m.group(0)))

# A function of 20 words with an address in it, hashed at one place and looked for in an image that has it elsewhere, with
# another address; then the same with one instruction changed.
body = [0x7C0802A6, 0x3D608250, 0x396B1234, 0x80AB0010] + [0x7C631A14 + 0x10 * i for i in range(15)] + [0x4E800020]
masks = sig.mask_of(body)
at = sig.anchor_of(masks)
one = {'signatures': [{'name': 'x/1', 'what': '', 'source': 'x', 'address': '82001000', 'words': len(body),
                       'mask': ''.join('%08X' % m for m in masks), 'anchor': at,
                       'anchor_crc32': '%08X' % zlib.crc32(struct.pack('>4I', *body[at:at + 4])), 'sha256': sig.digest(body, masks)}]}


class Fake:
    base = 0x82000000

    def __init__(self, words, where):
        self.data = bytes(where) + struct.pack('>%dI' % len(words), *words) + bytes(64)
        self.code = [(0, len(self.data))]


moved = list(body)
moved[1], moved[2] = 0x3D608277, 0x396B0BCC
got = natives_find.find(Fake(moved, 0x2340), one)
if [(a, n) for a, _, n in got] != [(0x82002340, 1)]:
    bad.append('the moved function: %r' % [(hex(a), n) for a, _, n in got])
changed = list(moved)
changed[-3] ^= 0x00200000
if natives_find.find(Fake(changed, 0x2340), one):
    bad.append('a changed function matched')
print('natives_library_test: %d natives, %d signatures:' % (len(rows), len(db['signatures'])),
      'PASS' if not bad else 'FAIL: ' + '; '.join(bad[:6]))
sys.exit(1 if bad else 0)
