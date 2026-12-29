#!/usr/bin/env python3
"""renut-ultimate (2026-12-11): the Switch's BOLT counter dumps (bolt/counters_<N>.bin) to BOLT's .fdata
(docs/bolt-switch.md).

Checks each dump belongs to the instrumented ELF (the SHA-256 of its .bolt.instr.tables, which bolt_nro.py put in the
NRO), adds the sessions' counters and indirect calls together, and runs counters_to_fdata (BOLT's own profile writer,
built for Linux by build_converter.sh) on the result: in WSL from Windows, directly on Linux.

  python tools/switch/bolt/counters_to_fdata.py INSTRUMENTED.elf OUT.fdata DUMP [DUMP ...]
         [--tool PATH] [--wsl-distro Ubuntu-24.04]

INSTRUMENTED.elf is bolt_nro.py's OUT.elf (the filled ELF the NRO was made from). The .fdata is for llvm-bolt's -data=
on the input ELF (renut.bolt-input.elf) the instrumented one came from.
"""
import argparse
import array
import hashlib
import os
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bolt_nro import Elf  # noqa: E402

HEADER = struct.Struct('<8sIIQQQQQQQQ32s')  # 128 bytes with padding: renut_bolt.cpp's DumpNow


def read_dump(path):
    data = open(path, 'rb').read()
    if len(data) < 128 or data[:8] != b'RNBOLTC1':
        raise SystemExit(f'{path}: not a Switch BOLT dump (RNBOLTC1)')
    (_, version, header_size, num_counters, num_records, dropped, base, uptime_ms, num_ind_calls, num_ind_targets,
     num_funcs, elf_id) = HEADER.unpack_from(data, 0)
    if version != 1 or header_size != 128:
        raise SystemExit(f'{path}: dump version {version} / header {header_size}: this script reads version 1')
    want = 128 + num_counters * 8 + num_records * 24
    if len(data) != want:
        raise SystemExit(f'{path}: {len(data)} bytes, its header says {want} (a dump cut short?)')
    counters = array.array('Q')
    counters.frombytes(data[128:128 + num_counters * 8])
    if sys.byteorder != 'little':
        counters.byteswap()
    records = []
    off = 128 + num_counters * 8
    for _ in range(num_records):
        records.append(struct.unpack_from('<QIIQ', data, off))
        off += 24
    return dict(path=path, num_counters=num_counters, dropped=dropped, base=base, uptime_ms=uptime_ms,
                num_ind_calls=num_ind_calls, num_ind_targets=num_ind_targets, num_funcs=num_funcs,
                elf_id=elf_id, counters=counters, records=records)


def to_wsl_path(path):
    p = os.path.abspath(path).replace('\\', '/')
    if len(p) > 1 and p[1] == ':':
        return f'/mnt/{p[0].lower()}{p[2:]}'
    return p


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('elf')
    ap.add_argument('out')
    ap.add_argument('dumps', nargs='+')
    ap.add_argument('--tool', default=None, help='counters_to_fdata (default: out/bolt/counters_to_fdata)')
    ap.add_argument('--wsl-distro', default='Ubuntu-24.04')
    a = ap.parse_args()

    elf = Elf(open(a.elf, 'rb').read())
    tables = elf.section('.bolt.instr.tables')
    if not tables:
        raise SystemExit(f'{a.elf}: no .bolt.instr.tables: give bolt_nro.py\'s OUT.elf of the instrumented build')
    elf_id = hashlib.sha256(bytes(elf.data[tables['offset']:tables['offset'] + tables['size']])).digest()

    dumps = [read_dump(p) for p in a.dumps]
    first = dumps[0]
    for d in dumps:
        if d['elf_id'] != elf_id:
            raise SystemExit(f"{d['path']}: made by another instrumented build (id {d['elf_id'].hex()[:16]}, this ELF "
                             f"{elf_id.hex()[:16]})")
        for k in ('num_counters', 'num_ind_calls', 'num_ind_targets', 'num_funcs'):
            if d[k] != first[k]:
                raise SystemExit(f"{d['path']}: {k} {d[k]} against {first[k]}")
    total = array.array('Q', first['counters'])
    for d in dumps[1:]:
        c = d['counters']
        for i in range(len(total)):
            total[i] += c[i]
    merged = {}
    for d in dumps:
        for target, site, _, count in d['records']:
            merged[(site, target)] = merged.get((site, target), 0) + count
    nonzero = sum(1 for x in total if x)
    print(f"{len(dumps)} dump(s), {sum(d['uptime_ms'] for d in dumps) / 1000:.0f} s of uptime in all; "
          f"{first['num_counters']} counters ({nonzero} reached), {len(merged)} indirect-call pairs, "
          f"{sum(d['dropped'] for d in dumps)} dropped")

    base, _ = os.path.splitext(a.out)
    merged_path = base + '.merged.bin'
    with open(merged_path, 'wb') as f:
        f.write(b'RNBOLTM1')
        f.write(struct.pack('<QQIIII', len(total), len(merged), first['num_ind_calls'], first['num_ind_targets'],
                            first['num_funcs'], 0))
        if sys.byteorder != 'little':
            total.byteswap()
        f.write(total.tobytes())
        for (site, target), count in sorted(merged.items()):
            f.write(struct.pack('<QIIQ', target, site, 0, count))

    here = os.path.dirname(os.path.abspath(__file__))
    tool = a.tool or os.path.join(here, '..', '..', '..', 'out', 'bolt', 'counters_to_fdata')
    if os.name == 'nt':
        cmd = ['wsl.exe', '-d', a.wsl_distro, '--', to_wsl_path(tool), to_wsl_path(a.elf), to_wsl_path(merged_path),
               to_wsl_path(a.out)]
    else:
        cmd = [tool, a.elf, merged_path, a.out]
    subprocess.check_call(cmd)
    lines = sum(1 for _ in open(a.out, 'rb'))
    print(f'{a.out}: {lines} lines')


if __name__ == '__main__':
    main()
