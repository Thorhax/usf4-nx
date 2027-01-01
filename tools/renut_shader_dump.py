#!/usr/bin/env python3
"""peggle2-nx (2026-10-19): the shader containers Renut's translator (thirdparty/reblue-XenosRecomp) builds its shader
cache from, for Peggle 2.

Two sources, written as <out>/{vs,ps}_<xxh3_64 of the container>.bin (the name Renut's renderer looks shaders up by:
XXH3 of header + physical block, as D3DDevice_Create*Shader receives them):
  - the decrypted executable image (out/default_image.bin, written by the code generator): containers compiled into
    the executable are stored whole there (magic 0x102A11xx, low bit 1 = vertex shader). The scan is Renut's
    dump_shaders.py find_shader_headers;
  - containers a run dumped (peggle2_dump_shaders = true writes <exe folder>/shaders/*.bin at Create*Shader; Renut's
    renderer's own capture folder, shader_capture/, holds the ones its cache lacked): copied as they are.

  python tools/renut_shader_dump.py --image out/default_image.bin --dumps out/pc/shaders out/pc/shader_capture
                                    --out out/renut_shader_dump [--scan <game archive> ...]
"""
import argparse
import os
import re
import struct
import sys

import xxhash

import crilayla  # port 1321

# Port 410 (itc-nx's universal fix 03): XDK 2.0.3215's containers are 0x102A0Exx (Import Tuner Challenge), and
# 0x102A10xx is taken too; 0x102A11xx as before.
SHADER_MAGIC = re.compile(rb"\x10\x2a[\x0e\x10\x11]", re.S)


def find_shader_headers(data, aligned=True):
    """aligned=False for data files that pack containers at any byte (Beautiful Katamari's models)."""
    hdrs = []
    for m in SHADER_MAGIC.finditer(data):
        o = m.start()
        if (aligned and o % 4) or o + 0x24 > len(data):
            continue
        virt, phys = struct.unpack_from(">II", data, o + 4)
        # pgr3-nx (2026-11-30; rr6-nx's rr6_shader_dump.py, XenosRecomp's container_0e.h IsContainer0E): XDK 2.0.2099's
        # and 2.0.2135's version 0x0E has no physical offset / size pair in front of its info: the 0x11 checks below
        # refused all 332 of Project Gotham Racing 3's. XenosRecomp converts these to 0x11 itself (main.cpp).
        if data[o + 2] == 0x0E and o + 0x18 <= len(data):
            defs, consts, info = struct.unpack_from(">III", data, o + 12)
            if 0x18 <= virt < 0x10000 and 0 < phys < 0x100000 and o + virt + phys <= len(data) and                     defs < virt and consts < virt and 0x18 <= info < virt:
                hdrs.append(o)
                continue
        ct, dt, so = struct.unpack_from(">III", data, o + 0x10)
        if not (0x24 <= virt < 0x10000 and 0 < phys < 0x100000 and o + virt <= len(data)):
            continue
        if ct >= virt or dt >= virt or not (0x24 <= so < virt - 8):
            continue
        poff, psize = struct.unpack_from(">II", data, o + so)
        if poff + psize != phys:
            continue
        hdrs.append(o)
    return hdrs


def extract_containers(data, out_dir, aligned, found):
    """Writes every container of 'data' as <out_dir>/{vs,ps}_<xxh3_64>.bin; counts them in found['vs'] / found['ps']."""
    for h in find_shader_headers(data, aligned=aligned):
        virt, phys = struct.unpack_from(">II", data, h + 4)
        blob = data[h:h + virt + phys]
        if len(blob) != virt + phys:
            continue
        kind = 'vs' if struct.unpack_from(">I", data, h)[0] & 1 else 'ps'
        name = '%s_%s.bin' % (kind, xxhash.xxh3_64_hexdigest(blob))
        path = os.path.join(out_dir, name)
        if not os.path.exists(path):
            open(path, 'wb').write(blob)
        found[kind] += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--image', required=True)
    # Port 836 (pes13-nx f44d36ae, 2026-12-14, GPL-3.0): PES 2013 keeps shaders in its data archives too (dt04.img).
    ap.add_argument('--scan', nargs='*', default=[], help='extra game archives (e.g. dt04.img) to scan unaligned')
    ap.add_argument('--scan-max-mb', type=int, default=1024, help='a --scan file larger than this is skipped (default 1024)')
    # Port 1321 (PES18-NX, JohnJames29, 2026-12-27): most of PES 2018's shaders are in the CRILAYLA-compressed entries of its CPK
    # archives (9,973 entries in dt15_x36.cpk), which a scan of the file does not see. Renut skips a draw whose shader the build lacks.
    ap.add_argument('--no-crilayla', action='store_true', help='--scan: not inside the archives\' CRILAYLA-compressed entries')
    ap.add_argument('--dumps', nargs='*', default=[])
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    image = open(a.image, 'rb').read()
    found = {'vs': 0, 'ps': 0}
    extract_containers(image, a.out, True, found)
    for extra in a.scan:
        if not os.path.isfile(extra):
            print('renut_shader_dump: --scan %s is not a file: skipped' % extra)
        elif os.path.getsize(extra) > a.scan_max_mb << 20:
            print('renut_shader_dump: --scan %s is larger than %d MB: skipped (--scan-max-mb)' % (extra, a.scan_max_mb))
        else:
            with open(extra, 'rb') as f:
                data = f.read()
            extract_containers(data, a.out, False, found)
            if not a.no_crilayla and crilayla.MAGIC in data:  # port 1321
                before, packed, damaged = sum(found.values()), 0, 0
                for entry in crilayla.entries(data):
                    packed += 1
                    if entry is None:
                        damaged += 1
                    else:
                        extract_containers(entry, a.out, False, found)
                print('renut_shader_dump: --scan %s: %d containers in %d CRILAYLA entries (%d damaged)'
                      % (extra, sum(found.values()) - before, packed, damaged))
    copied = 0
    for folder in a.dumps:
        if not os.path.isdir(folder):
            continue
        for name in os.listdir(folder):
            if re.fullmatch(r'(vs|ps)_[0-9a-f]{16}\.bin', name):
                dst = os.path.join(a.out, name)
                if not os.path.exists(dst):
                    open(dst, 'wb').write(open(os.path.join(folder, name), 'rb').read())
                    copied += 1
    total = len([n for n in os.listdir(a.out) if n.endswith('.bin')])
    print('renut_shader_dump: %d vertex and %d pixel shader containers in the image; %d copied from run dumps; %d in %s'
          % (found['vs'], found['ps'], copied, total, a.out))


if __name__ == '__main__':
    sys.exit(main())
