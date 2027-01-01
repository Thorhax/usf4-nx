#!/usr/bin/env python3
"""Port 943 (mua2-nx d16a208d): tools/png_stats.py (pixel statistics of a PNG without Pillow).

Writes small PNGs with every filter type (0-4), RGB and RGBA, and compares the tool's numbers with the pixels it was given.

    python tools/tests/png_stats_test.py
"""
import os, re, struct, subprocess, sys, tempfile, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, 'tools', 'png_stats.py')
fails = 0


def chunk(kind, body):
    return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body) & 0xFFFFFFFF)


def paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def png(path, rows, bpp, filters):
    h, w = len(rows), len(rows[0]) // bpp
    raw = b''
    prev = bytes(len(rows[0]))
    for y, row in enumerate(rows):
        f = filters[y % len(filters)]
        out = bytearray()
        for x, v in enumerate(row):
            a = row[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            pred = (0, a, b, (a + b) // 2, paeth(a, b, c))[f]
            out.append((v - pred) & 255)
        raw += bytes([f]) + bytes(out)
        prev = row
    body = struct.pack('>IIBBBBB', w, h, 8, 2 if bpp == 3 else 6, 0, 0, 0)
    open(path, 'wb').write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', body) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


def expect(rows, bpp):
    n = len(rows) * (len(rows[0]) // bpp)
    nz, mx, tot = 0, [0, 0, 0], [0, 0, 0]
    for r in rows:
        for x in range(0, len(r), bpp):
            p = r[x:x + 3]
            nz += any(p)
            for k in range(3):
                mx[k] = max(mx[k], p[k]); tot[k] += p[k]
    return n, nz, mx, [round(t / n, 2) for t in tot]


d = tempfile.mkdtemp()
for bpp in (3, 4):
    rows = [bytes(((x * 7 + y * 13 + k * 31) % 256) if (x + y) % 5 else 0 for x in range(6 * bpp) for k in [0]) for y in range(10)]
    p = os.path.join(d, f'a{bpp}.png')
    png(p, rows, bpp, [0, 1, 2, 3, 4])
    out = subprocess.run([sys.executable, '-I', TOOL, p], capture_output=True, text=True).stdout
    n, nz, mx, mean = expect(rows, bpp)
    m = re.search(r': (\d+)x(\d+) non-zero (\d+) of (\d+), max \[(.*?)\], mean \[(.*?)\]', out)
    ok = m and int(m.group(3)) == nz and int(m.group(4)) == n and [int(v) for v in m.group(5).split(',')] == mx and \
        [float(v) for v in m.group(6).split(',')] == mean
    if not ok:
        fails += 1
        print('FAIL: bpp', bpp, out, (n, nz, mx, mean))
if fails:
    sys.exit(1)
print('png_stats_test: OK')
