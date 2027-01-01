# Port 943 (mua2-nx d16a208d, github.com/FurryLilManChild/MUA2-nx, GPL-3.0; 2026-12-07): pixel statistics of PNG screenshots without Pillow (none on this PC): size, non-zero pixels,
# per-channel maximum and mean. Handles 8-bit RGB/RGBA, filter types 0-4.
#   python tools/png_stats.py a.png [b.png ...]
import struct
import sys
import zlib


def read_png(path):
    data = open(path, "rb").read()
    pos, idat, w = 8, b"", 0
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", body[:10])
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    bpp = {2: 3, 6: 4}[ctype]
    raw = zlib.decompress(idat)
    stride = w * bpp
    rows, prev, i = [], bytearray(stride), 0
    for _ in range(h):
        f = raw[i]
        line = bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if f == 1:
                line[x] = (line[x] + a) & 255
            elif f == 2:
                line[x] = (line[x] + b) & 255
            elif f == 3:
                line[x] = (line[x] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(bytes(line))
        prev = line
    return w, h, bpp, rows


for path in sys.argv[1:]:
    w, h, bpp, rows = read_png(path)
    nz, mx, tot = 0, [0, 0, 0], [0, 0, 0]
    for r in rows:
        for x in range(0, len(r), bpp):
            p = r[x:x + 3]
            if any(p):
                nz += 1
            for k in range(3):
                mx[k] = max(mx[k], p[k])
                tot[k] += p[k]
    n = w * h
    print(f"{path}: {w}x{h} non-zero {nz} of {n}, max {mx}, mean {[round(t / n, 2) for t in tot]}")
