#!/usr/bin/env python3
"""Name hot code offsets of an old NRO (no ELF kept) with the symbols of a newer build.

usage: map_old_profile.py OLD.nro NEW.nro NEW_syms.txt PROFILE_BLOCK THREAD [top]

For each sampled offset of THREAD in PROFILE_BLOCK (the "[cpu profile]" text of the log), the 24 instructions around
it in the old code are compared with the new code: immediates that move between builds (branches, ADRP/ADR, literal
loads, ADD lo12) are masked, 4-instruction grams vote for the shift (new - old), and the best shift with at least
6 agreeing grams names the function at old + shift in the new build. Samples are then summed per function.
"""
import bisect
import collections
import re
import struct
import sys


def text(nro):
    d = open(nro, "rb").read()
    if len(d) < 0x28 or d[0x10:0x14] != b"NRO0":  # port 954: a file that is no NRO is refused, not read as one
        raise SystemExit("%s is not an NRO" % nro)
    size = struct.unpack_from("<I", d, 0x24)[0]
    if size > len(d):
        raise SystemExit("%s: its text size is past the file" % nro)
    return d[:size]


def mask(w):
    if (w & 0x7C000000) == 0x14000000: return w & 0xFC000000          # B, BL
    if (w & 0x1F000000) == 0x10000000: return w & 0x9F00001F          # ADR, ADRP
    if (w & 0xFF000010) == 0x54000000: return w & 0xFF00001F          # B.cond
    if (w & 0x7E000000) == 0x34000000: return w & 0xFF00001F          # CBZ, CBNZ
    if (w & 0x7E000000) == 0x36000000: return w & 0xFFF8001F          # TBZ, TBNZ
    if (w & 0x3B000000) == 0x18000000: return w & 0xFF00001F          # LDR literal
    if (w & 0x7F800000) == 0x11000000: return w & 0xFFC003FF          # ADD imm (lo12 of ADRP pairs)
    if (w & 0x3B000000) == 0x39000000: return w & 0xFFC003FF          # LDR/STR unsigned imm (lo12 of ADRP pairs)
    return w


def words(t):
    n = len(t) // 4
    return [mask(x) for x in struct.unpack_from("<%dI" % n, t, 0)]


DUMP = None


def main():
    global DUMP
    import os
    if os.environ.get('DUMP'):
        DUMP = open(os.environ['DUMP'], 'w')
    if len(sys.argv) < 6:
        sys.exit(__doc__)
    old_nro, new_nro, syms_path, block_path, thread = sys.argv[1:6]
    top = int(sys.argv[6]) if len(sys.argv) > 6 else 40
    ow, nw = words(text(old_nro)), words(text(new_nro))
    K = 4
    index = collections.defaultdict(list)
    for i in range(len(nw) - K):
        key = tuple(nw[i:i + K])
        lst = index[key]
        if len(lst) < 8:
            lst.append(i)
    syms = []
    for line in open(syms_path):
        p = line.split(None, 3)
        if len(p) == 4:
            syms.append((int(p[0], 16), int(p[1], 16), p[3].strip()))
    syms.sort()
    starts = [s[0] for s in syms]

    def name(addr):
        i = bisect.bisect_right(starts, addr) - 1
        if i >= 0 and syms[i][0] <= addr < syms[i][0] + max(syms[i][1], 4):
            return syms[i][2]
        return "?"

    lines = open(block_path).read().splitlines()
    samples = []
    on = False
    for ln in lines:
        if ln.startswith("  thread "):
            on = ln.startswith("  thread %s:" % thread)
            continue
        if on:
            m = re.match(r"\s+([0-9.]+)%\s+\+0x([0-9a-f]+) x(\d+)", ln)
            if m:
                samples.append((int(m.group(2), 16), int(m.group(3))))
    total = sum(c for _, c in samples)
    by_fn = collections.Counter()
    unmapped = 0
    for off, cnt in samples:
        i0 = off // 4
        votes = collections.Counter()
        for j in range(max(0, i0 - 12), min(len(ow) - K, i0 + 12)):
            for k in index.get(tuple(ow[j:j + K]), ()):
                votes[k - j] += 1
        if votes:
            shift, n = votes.most_common(1)[0]
            if n >= 6:
                by_fn[name((i0 + shift) * 4)] += cnt
                if DUMP is not None:
                    DUMP.write("%x %d\n" % ((i0 + shift) * 4, cnt))
                continue
        unmapped += cnt
        by_fn["(unmapped +0x%x)" % off] += cnt
    print("%s: %d samples in the listed lines, %d unmapped" % (thread, total, unmapped))
    for fn, c in by_fn.most_common(top):
        print("%6.2f%% %6d  %s" % (100.0 * c / total, c, fn[:150]))


if __name__ == "__main__":
    main()
