#!/usr/bin/env python3
"""Port 1152 (2026-12-26): PowerPC and VMX instruction tests whose expected results are computed here from the
architecture's definitions, in the form of Xenia's (.s files with their registers in comments), for build_ppc_tests.py.

    python tools/ppc_tests/gen_spec_cases.py OUT_FOLDER [--seed N]

The idea, the integer reference functions (carries, shifts, rotates, masks, divides), the edge values and the vector
cases that show a wrong byte order are ps3recomp's (tools/test_ppu_lift.py, MIT, Copyright (c) 2026 Ned Heller /
sp00nznet: THIRD_PARTY_NOTICES.md), changed to what holds on the Xbox 360 and widened (the FPU, all of the integer VMX
the 360 has, the vector floats, the unaligned vector loads and stores, the update and byte-reversed forms):

  - a title runs with MSR[SF] = 0 (32-bit mode): XER[CA] is the carry out of the low 32 bits and a record form
    compares the low 32 bits; ps3recomp's expect the 64-bit ones. The 64-bit shifts' CA and cmpd / cmpld are the same;
  - bits the architecture leaves undefined (the upper half of mulhw, divw, fctiw) are masked by a second instruction
    or read through memory; undefined results (a division by zero) are not tested;
  - VMX runs in non-Java mode: denormal operands and results are zeros of their sign.

What only the hardware can tell (the estimates, vmsum3fp128's rounding, the D3D pack formats) is not here: Xenia's
instr__gen_* files, recorded on a console, have it. The files are written new at each build; nothing here is recorded,
so a test that fails says that the code differs from the architecture's book, not from a console.
"""
import argparse
import math
import os
import random
import struct
from fractions import Fraction

M64 = (1 << 64) - 1
M32 = (1 << 32) - 1
MEM = 0x10001000  # the tests' memory (run_tests.h: 0x10000000 .. 0x100FFFFF)


def s64(v):
    v &= M64
    return v - (1 << 64) if v >> 63 else v


def s32(v):
    v &= M32
    return v - (1 << 32) if v >> 31 else v


# ---------------------------------------------------------------------------------------------------------------------
# The files
# ---------------------------------------------------------------------------------------------------------------------
class Out:
    def __init__(self, folder):
        self.folder, self.groups, self.counts = folder, {}, {}

    def case(self, group, name, code, regs_in, regs_out, mem_in=(), mem_out=()):
        """regs: {'r4': int, 'f1': raw 64 bits, 'v3': [4 words], 'cr': int, 'xer': int}; mem: [(address, bytes)]."""
        n = self.counts[name] = self.counts.get(name, 0) + 1
        lines = ['test_%s_%d:' % (name, n)]
        for tag, regs, mem in (('IN', regs_in, mem_in), ('OUT', regs_out, mem_out)):
            for r, v in regs.items():
                if r[0] == 'v':
                    t = '[%s]' % ', '.join('%08X' % (w & M32) for w in v)
                elif r[0] == 'f':
                    t = '[%016X]' % v
                else:
                    t = '0x%X' % (v & M64)
                lines.append('  #_ REGISTER_%s %s %s' % (tag, r, t))
            for a, b in mem:
                lines.append('  #_ MEMORY_%s %08X %s' % (tag, a, bytes(b).hex().upper()))
            if tag == 'IN':
                lines += ['  ' + c for c in ([code] if isinstance(code, str) else code)] + ['  blr']
        self.groups.setdefault(group, []).append('\n'.join(lines) + '\n')

    def write(self):
        os.makedirs(self.folder, exist_ok=True)
        for g, cases in self.groups.items():
            with open(os.path.join(self.folder, 'instr_spec_%s.s' % g), 'w', newline='\n') as f:
                f.write('# Port 1152: made by tools/ppc_tests/gen_spec_cases.py, not to be edited\n\n' + '\n'.join(cases))
        return sum(len(c) for c in self.groups.values())


# ---------------------------------------------------------------------------------------------------------------------
# Integers (ps3recomp's reference functions; the carries and CR0 of 32-bit mode)
# ---------------------------------------------------------------------------------------------------------------------
def carry32(*terms):
    return sum(t & M32 for t in terms) >> 32


def rotl32(v, n):
    v &= M32
    return ((v << n) | (v >> (32 - n))) & M32


def rotl64(v, n):
    return ((v << n) | (v >> (64 - n))) & M64


def mask64(mb, me):
    if mb <= me:
        return (M64 >> mb) & (M64 << (63 - me)) & M64
    return ((M64 >> mb) | (M64 << (63 - me))) & M64


def rot32(v, n):  # ROTL32: the rotated low word in both halves (what a wrapped rlwinm mask lets through)
    w = rotl32(v, n)
    return (w << 32) | w


def cr0(v):
    v = s32(v)
    return 8 if v < 0 else 4 if v > 0 else 2


def cmp_nibble(a, b):
    return 8 if a < b else 4 if a > b else 2


def integers(o, rng):
    e64 = [0, 1, 2, M64, 0x7FFFFFFFFFFFFFFF, 0x8000000000000000, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 0x100000000,
           0x123456789ABCDEF0, 0xFEDCBA9876543210] + [rng.getrandbits(64) for _ in range(6)]
    pairs = [(e64[i * 3 % len(e64)], e64[(i * 5 + 2) % len(e64)]) for i in range(12)]
    pairs += [(0, 0), (M64, 1), (0x7FFFFFFFFFFFFFFF, 1), (0x8000000000000000, M64), (0xFFFFFFFF, 1),
              (0x80000000, 0x80000000), (0x7FFFFFFF, 0x7FFFFFFF), (0xFFFFFFFF00000001, 0xFFFFFFFF)]
    nb = lambda v: ~v & M64

    def alu(name, code, regs, value, ca=None, ca_in=0, rc=True, rd='r3', group='integer'):
        """One instruction plain and, with rc, as its record form. ca None: XER is untouched (CA stays ca_in)."""
        value &= M64
        xer = (ca_in if ca is None else ca) << 29
        o.case(group, name, code, dict(regs, xer=ca_in << 29), {rd: value, 'xer': xer})
        if rc:
            mn, rest = code.split(' ', 1)
            o.case(group, name + '_rc', mn + '. ' + rest, dict(regs, xer=ca_in << 29),
                   {rd: value, 'cr': cr0(value) << 28, 'xer': xer})

    for a, b in pairs:
        ab = {'r4': a, 'r5': b}
        alu('add', 'add r3, r4, r5', ab, a + b, ca_in=1)
        alu('subf', 'subf r3, r4, r5', ab, b - a, ca_in=1)
        alu('addc', 'addc r3, r4, r5', ab, a + b, carry32(a, b))
        alu('subfc', 'subfc r3, r4, r5', ab, b - a, carry32(nb(a), b, 1), ca_in=1)
        for ca in (0, 1):
            alu('adde', 'adde r3, r4, r5', ab, a + b + ca, carry32(a, b, ca), ca)
            alu('subfe', 'subfe r3, r4, r5', ab, nb(a) + b + ca, carry32(nb(a), b, ca), ca)
        alu('mullw', 'mullw r3, r4, r5', ab, s32(a) * s32(b))
        alu('mulld', 'mulld r3, r4, r5', ab, a * b)
        alu('mulhd', 'mulhd r3, r4, r5', ab, (s64(a) * s64(b)) >> 64)
        alu('mulhdu', 'mulhdu r3, r4, r5', ab, (a * b) >> 64)
        low = 'rldicl r3, r3, 0, 32'  # the upper half of these is undefined
        o.case('integer', 'mulhw', ['mulhw r3, r4, r5', low], ab, {'r3': ((s32(a) * s32(b)) >> 32) & M32})
        o.case('integer', 'mulhwu', ['mulhwu r3, r4, r5', low], ab, {'r3': ((a & M32) * (b & M32)) >> 32})
        for name, f in (('and', a & b), ('or', a | b), ('xor', a ^ b), ('nand', nb(a & b)), ('nor', nb(a | b)),
                        ('andc', a & nb(b)), ('orc', a | nb(b)), ('eqv', nb(a ^ b))):
            alu(name, '%s r3, r4, r5' % name, ab, f)
        d, n = s32(a), s32(b)
        if n and not (d == -(1 << 31) and n == -1):
            q = abs(d) // abs(n)
            o.case('integer', 'divw', ['divw r3, r4, r5', low], ab, {'r3': (q if (d < 0) == (n < 0) else -q) & M32})
        if b & M32:
            o.case('integer', 'divwu', ['divwu r3, r4, r5', low], ab, {'r3': (a & M32) // (b & M32)})
        d, n = s64(a), s64(b)
        if n and not (d == -(1 << 63) and n == -1):
            q = abs(d) // abs(n)
            alu('divd', 'divd r3, r4, r5', ab, q if (d < 0) == (n < 0) else -q)
        if b:
            alu('divdu', 'divdu r3, r4, r5', ab, a // b)
    for a in e64:
        ra = {'r4': a}
        for ca in (0, 1):
            alu('addme', 'addme r3, r4', ra, a + M64 + ca, carry32(a, M64, ca), ca)
            alu('addze', 'addze r3, r4', ra, a + ca, carry32(a, ca), ca)
            alu('subfme', 'subfme r3, r4', ra, nb(a) + M64 + ca, carry32(nb(a), M64, ca), ca)
            alu('subfze', 'subfze r3, r4', ra, nb(a) + ca, carry32(nb(a), ca), ca)
        alu('neg', 'neg r3, r4', ra, -a)
        for imm in (0, 1, -1, -4, 0x7FFF, -0x8000):
            alu('addi', 'addi r3, r4, %d' % imm, ra, a + imm, rc=False, ca_in=1)
            alu('addis', 'addis r3, r4, %d' % imm, ra, a + (imm << 16), rc=False, ca_in=1)
            alu('addic', 'addic r3, r4, %d' % imm, ra, a + imm, carry32(a, imm & M64))
            alu('subfic', 'subfic r3, r4, %d' % imm, ra, imm - a, carry32(nb(a), imm & M64, 1), ca_in=1, rc=False)
            alu('mulli', 'mulli r3, r4, %d' % imm, ra, s64(a) * imm, rc=False)
        for imm in (0, 1, 0x8000, 0xFFFF, 0x1234):
            for name, f in (('ori', a | imm), ('oris', a | imm << 16), ('xori', a ^ imm), ('xoris', a ^ imm << 16)):
                alu(name, '%s r3, r4, 0x%X' % (name, imm), ra, f, rc=False)
            for name, m in (('andi', imm), ('andis', imm << 16)):
                o.case('integer', name, '%s. r3, r4, 0x%X' % (name, imm), ra, {'r3': a & m, 'cr': cr0(a & m) << 28})
    for a in e64 + [0x80, 0x7F, 0xFF, 0x8000, 0xFFFF, 0x40000000]:
        ra = {'r4': a}
        sx = lambda bits: (a & (1 << bits) - 1) - ((a >> (bits - 1) & 1) << bits)
        alu('extsb', 'extsb r3, r4', ra, sx(8))
        alu('extsh', 'extsh r3, r4', ra, sx(16))
        alu('extsw', 'extsw r3, r4', ra, sx(32))
        alu('cntlzw', 'cntlzw r3, r4', ra, 32 - (a & M32).bit_length())
        alu('cntlzd', 'cntlzd r3, r4', ra, 64 - a.bit_length())

    g = 'shifts'
    for a in (0, 1, 0x80000000, M32, 0x80000001, 0x7FFFFFFF, 0xFFFFFFFF80000000, 1 << 63, M64, (1 << 63) | 1,
              0x123456789ABCDEF0):
        for n in (0, 1, 4, 31, 32, 33, 40, 63, 64, 65, 127, 0x100000001):
            rs = {'r4': a, 'r5': n}
            n6, n7 = n & 63, n & 127
            alu('slw', 'slw r3, r4, r5', rs, 0 if n6 > 31 else (a & M32) << n6 & M32, group=g)
            alu('srw', 'srw r3, r4, r5', rs, 0 if n6 > 31 else (a & M32) >> n6, group=g)
            alu('sld', 'sld r3, r4, r5', rs, 0 if n7 > 63 else a << n7, group=g)
            alu('srd', 'srd r3, r4, r5', rs, 0 if n7 > 63 else a >> n7, group=g)
            k = min(n6, 32)
            alu('sraw', 'sraw r3, r4, r5', rs, s32(a) >> k, int(s32(a) < 0 and bool(a & M32 & (1 << k) - 1)), ca_in=1,
                group=g)
            k = min(n7, 64)
            alu('srad', 'srad r3, r4, r5', rs, s64(a) >> k, int(s64(a) < 0 and bool(a & (1 << k) - 1)), ca_in=1, group=g)
        for sh in (0, 1, 4, 16, 31):
            alu('srawi', 'srawi r3, r4, %d' % sh, {'r4': a}, s32(a) >> sh,
                int(s32(a) < 0 and bool(a & (1 << sh) - 1)), ca_in=1, group=g)
        for sh in (0, 1, 31, 32, 63):
            alu('sradi', 'sradi r3, r4, %d' % sh, {'r4': a}, s64(a) >> sh,
                int(s64(a) < 0 and bool(a & (1 << sh) - 1)), ca_in=1, group=g)

    g = 'rotates'
    old = 0xAAAAAAAABBBBBBBB
    for a in (0x12345678, 0x80000001, M32, 0xFEDCBA9876543210, M64):
        for sh, mb, me in ((0, 0, 31), (1, 0, 31), (13, 5, 20), (16, 16, 31), (4, 28, 3), (31, 31, 0), (0, 31, 31),
                           (8, 24, 31), (24, 0, 7), (0, 1, 0), (5, 0, 26), (27, 5, 31)):
            m = mask64(mb + 32, me + 32)  # mb > me wraps through the whole upper half
            alu('rlwinm', 'rlwinm r3, r4, %d, %d, %d' % (sh, mb, me), {'r4': a}, rot32(a, sh) & m, group=g)
            alu('rlwnm', 'rlwnm r3, r4, r5, %d, %d' % (mb, me), {'r4': a, 'r5': sh | 0xFFFFFFE0}, rot32(a, sh) & m, group=g)
            alu('rlwimi', 'rlwimi r3, r4, %d, %d, %d' % (sh, mb, me), {'r4': a, 'r3': old},
                rot32(a, sh) & m | old & ~m, group=g)
    for a in (0x123456789ABCDEF0, (1 << 63) | 1, M64):
        for sh, mbe in ((0, 0), (0, 63), (1, 0), (17, 5), (32, 31), (63, 1), (40, 63), (31, 32), (8, 8)):
            alu('rldicl', 'rldicl r3, r4, %d, %d' % (sh, mbe), {'r4': a}, rotl64(a, sh) & mask64(mbe, 63), group=g)
            alu('rldicr', 'rldicr r3, r4, %d, %d' % (sh, mbe), {'r4': a}, rotl64(a, sh) & mask64(0, mbe), group=g)
            alu('rldic', 'rldic r3, r4, %d, %d' % (sh, mbe), {'r4': a}, rotl64(a, sh) & mask64(mbe, 63 - sh), group=g)
            m = mask64(mbe, 63 - sh)
            alu('rldimi', 'rldimi r3, r4, %d, %d' % (sh, mbe), {'r4': a, 'r3': old}, rotl64(a, sh) & m | old & ~m, group=g)
            alu('rldcl', 'rldcl r3, r4, r5, %d' % mbe, {'r4': a, 'r5': sh + 64}, rotl64(a, sh) & mask64(mbe, 63), group=g)
            alu('rldcr', 'rldcr r3, r4, r5, %d' % mbe, {'r4': a, 'r5': sh + 64}, rotl64(a, sh) & mask64(0, mbe), group=g)

    g = 'compares'
    for a, b in pairs + [(b, a) for a, b in pairs]:
        for bf in (0, 6):
            sh = 28 - bf * 4
            for name, l, r in (('cmpd', s64(a), s64(b)), ('cmpw', s32(a), s32(b)), ('cmpld', a, b),
                               ('cmplw', a & M32, b & M32)):
                o.case(g, name, '%s cr%d, r4, r5' % (name, bf), {'r4': a, 'r5': b}, {'cr': cmp_nibble(l, r) << sh})
    for a in e64:
        for imm in (0, 1, -1, 0x7FFF, -0x8000):
            u = imm & 0xFFFF
            o.case(g, 'cmpdi', 'cmpdi cr1, r4, %d' % imm, {'r4': a}, {'cr': cmp_nibble(s64(a), imm) << 24})
            o.case(g, 'cmpwi', 'cmpwi cr1, r4, %d' % imm, {'r4': a}, {'cr': cmp_nibble(s32(a), imm) << 24})
            o.case(g, 'cmpldi', 'cmpldi cr1, r4, 0x%X' % u, {'r4': a}, {'cr': cmp_nibble(a, u) << 24})
            o.case(g, 'cmplwi', 'cmplwi cr1, r4, 0x%X' % u, {'r4': a}, {'cr': cmp_nibble(a & M32, u) << 24})
    for name, f in (('crand', lambda x, y: x & y), ('cror', lambda x, y: x | y), ('crxor', lambda x, y: x ^ y),
                    ('crnand', lambda x, y: 1 - (x & y)), ('crnor', lambda x, y: 1 - (x | y)),
                    ('creqv', lambda x, y: 1 - (x ^ y)), ('crandc', lambda x, y: x & (1 - y)),
                    ('crorc', lambda x, y: x | (1 - y))):
        for x in (0, 1):
            for y in (0, 1):
                # bit 0 is cr0's lt (0x80000000), bit 6 cr1's eq, bit 25 cr6's gt. The compares make cr0 and cr1.
                code = ['cmpw cr0, r4, r5', 'cmpw cr1, r6, r7', '%s 25, 0, 6' % name]
                o.case(g, name, code, {'r4': 1 - x, 'r5': 1, 'r6': 5, 'r7': 6 - y},
                       {'cr': ((8 if x else 2) << 28) | ((2 if y else 8) << 24) | (f(x, y) << 6)})


# ---------------------------------------------------------------------------------------------------------------------
# Memory: the update, byte-reversed, algebraic and unaligned vector forms
# ---------------------------------------------------------------------------------------------------------------------
def memory(o, rng):
    data = bytes([0x81, 0x92, 0xA3, 0xB4, 0xC5, 0xD6, 0xE7, 0xF8, 0x09, 0x1A, 0x2B, 0x3C, 0x4D, 0x5E, 0x6F, 0x70,
                  0x7F, 0x6E, 0x5D, 0x4C, 0x3B, 0x2A, 0x19, 0x08, 0xF7, 0xE6, 0xD5, 0xC4, 0xB3, 0xA2, 0x91, 0x80])
    g = 'memory'
    be = lambda b: int.from_bytes(b, 'big')
    sx = lambda b: (be(b) - (1 << 8 * len(b)) if b[0] >> 7 else be(b)) & M64
    for off in (0, 1, 3, 4, 8, 13):
        ea = MEM + off
        for mn, n, f in (('lbz', 1, be), ('lhz', 2, be), ('lha', 2, sx), ('lwz', 4, be), ('ld', 8, be), ('lwa', 4, sx)):
            v = f(data[off:off + n])
            ds = mn in ('ld', 'lwa')
            if not ds or off % 4 == 0:
                o.case(g, mn, '%s r3, %d(r4)' % (mn, off), {'r4': MEM}, {'r3': v}, [(MEM, data)])
                if mn != 'lwa':
                    o.case(g, mn + 'u', '%su r3, %d(r4)' % (mn, off - 16), {'r4': MEM + 16}, {'r3': v, 'r4': ea}, [(MEM, data)])
            o.case(g, mn + 'x', '%sx r3, r4, r5' % mn, {'r4': MEM, 'r5': off}, {'r3': v}, [(MEM, data)])
            o.case(g, mn + 'ux', '%sux r3, r4, r5' % mn, {'r4': MEM + 16, 'r5': (off - 16) & M64},
                   {'r3': v, 'r4': ea}, [(MEM, data)])
        for mn, n in (('lhbrx', 2), ('lwbrx', 4)):
            o.case(g, mn, mn + ' r3, r4, r5', {'r4': MEM, 'r5': off}, {'r3': be(data[off:off + n][::-1])}, [(MEM, data)])
        src = 0x0123456789ABCDEF
        full = src.to_bytes(8, 'big')
        for mn, n in (('stb', 1), ('sth', 2), ('stw', 4), ('std', 8)):
            after = bytearray(data)
            after[off:off + n] = full[8 - n:]
            if mn != 'std' or off % 4 == 0:
                o.case(g, mn, '%s r3, %d(r4)' % (mn, off), {'r3': src, 'r4': MEM}, {}, [(MEM, data)], [(MEM, after)])
                o.case(g, mn + 'u', '%su r3, %d(r4)' % (mn, off - 16), {'r3': src, 'r4': MEM + 16}, {'r4': ea},
                       [(MEM, data)], [(MEM, after)])
            o.case(g, mn + 'ux', '%sux r3, r4, r5' % mn, {'r3': src, 'r4': MEM, 'r5': off}, {'r4': ea}, [(MEM, data)],
                   [(MEM, after)])
        for mn, n in (('sthbrx', 2), ('stwbrx', 4)):
            after = bytearray(data)
            after[off:off + n] = full[8 - n:][::-1]
            o.case(g, mn, mn + ' r3, r4, r5', {'r3': src, 'r4': MEM, 'r5': off}, {}, [(MEM, data)], [(MEM, after)])

    # Floats: a load widens the bits (a signalling NaN stays one), a store takes the double's bits (no rounding).
    for w in (0, 0x80000000, 0x3F800000, 0xC0490FDB, 0x7F7FFFFF, 0x00800000, 0x7F800000, 0xFF800000, 0x7FC00000,
              0xFFC12345, 0x7F800001, 0xFFA00000, 0x00000001, 0x807FFFFF, 0x00400000):
        d = widen(w)
        mem = [(MEM, w.to_bytes(4, 'big') + data[4:16])]
        o.case(g, 'lfs', 'lfs f1, 0(r4)', {'r4': MEM}, {'f1': d}, mem)
        o.case(g, 'lfsu', 'lfsu f1, -8(r4)', {'r4': MEM + 8}, {'f1': d, 'r4': MEM}, mem)
        o.case(g, 'lfsux', 'lfsux f1, r4, r5', {'r4': MEM + 8, 'r5': M64 - 7}, {'f1': d, 'r4': MEM}, mem)
        o.case(g, 'stfs', 'stfs f1, 0(r4)', {'f1': d, 'r4': MEM}, {}, [(MEM, data[:16])], mem)
        o.case(g, 'stfsu', 'stfsu f1, -8(r4)', {'f1': d, 'r4': MEM + 8}, {'r4': MEM}, [(MEM, data[:16])], mem)
        o.case(g, 'lfs_stfs', ['lfs f1, 0(r4)', 'stfs f1, 4(r4)'], {'r4': MEM}, {}, mem,
               [(MEM, w.to_bytes(4, 'big') * 2 + data[8:16])])
    for q in (0x400921FB54442D18, 0x7FF0000000000001, 1, 0x8000000000000000):
        mem = [(MEM, q.to_bytes(8, 'big') + data[8:16])]
        o.case(g, 'lfdu', 'lfdu f1, -16(r4)', {'r4': MEM + 16}, {'f1': q, 'r4': MEM}, mem)
        o.case(g, 'stfdu', 'stfdu f1, -16(r4)', {'f1': q, 'r4': MEM + 16}, {'r4': MEM}, [(MEM, data[:16])], mem)
        o.case(g, 'stfiwx', 'stfiwx f1, 0, r4', {'f1': q, 'r4': MEM}, {}, [(MEM, data[:16])],
               [(MEM, (q & M32).to_bytes(4, 'big') + data[4:16])])

    g = 'vmemory'
    words = lambda b: [be(b[i:i + 4]) for i in range(0, 16, 4)]
    old = bytes(range(0xE0, 0xF0))
    for off in range(16):
        r = {'r4': MEM, 'r5': off}
        hi = data[off:16]
        for x in ('', '128'):
            o.case(g, 'lvlx' + x, 'lvlx%s v3, r4, r5' % x, r, {'v3': words(hi + bytes(off))}, [(MEM, data)])
            o.case(g, 'lvrx' + x, 'lvrx%s v3, r4, r5' % x, r, {'v3': words(bytes(16 - off) + data[:off])}, [(MEM, data)])
            o.case(g, 'lvx' + x, 'lvx%s v3, r4, r5' % x, r, {'v3': words(data[:16])}, [(MEM, data)])
            o.case(g, 'stvlx' + x, 'stvlx%s v3, r4, r5' % x, dict(r, v3=words(old)), {}, [(MEM, data)],
                   [(MEM, data[:off] + old[:16 - off] + data[16:])])
            o.case(g, 'stvrx' + x, 'stvrx%s v3, r4, r5' % x, dict(r, v3=words(old)), {}, [(MEM, data)],
                   [(MEM, old[16 - off:] + data[off:] if off else data)])
            o.case(g, 'stvx' + x, 'stvx%s v3, r4, r5' % x, dict(r, v3=words(old)), {}, [(MEM, data)], [(MEM, old + data[16:])])
        o.case(g, 'lvsl', 'lvsl v3, r4, r5', r, {'v3': words(bytes(range(off, off + 16)))})
        o.case(g, 'lvsr', 'lvsr v3, r4, r5', r, {'v3': words(bytes(range(16 - off, 32 - off)))})
        # The unaligned load and store pairs a compiler writes.
        o.case(g, 'lvlx_lvrx', ['lvlx v3, r4, r5', 'addi r6, r5, 16', 'lvrx v4, r4, r6', 'vor v3, v3, v4'], r,
               {'v3': words(data[off:off + 16])}, [(MEM, data)])
        o.case(g, 'stvlx_stvrx', ['addi r6, r5, 16', 'stvlx v3, r4, r5', 'stvrx v3, r4, r6'], dict(r, v3=words(old)), {},
               [(MEM, data)], [(MEM, data[:off] + old + data[off + 16:])])
        for mn, n in (('stvebx', 1), ('stvehx', 2), ('stvewx', 4)):
            at = off & -n
            after = bytearray(data)
            after[at:at + n] = old[at:at + n]
            o.case(g, mn, mn + ' v3, r4, r5', dict(r, v3=words(old)), {}, [(MEM, data)], [(MEM, after)])


# ---------------------------------------------------------------------------------------------------------------------
# The FPU, by exact fractions (one rounding, to nearest even)
# ---------------------------------------------------------------------------------------------------------------------
INF, QNAN = 0x7FF0000000000000, 0x7FF8000000000000
SIGN = 1 << 63


def d2b(x):
    return struct.unpack('>Q', struct.pack('>d', x))[0]


def b2d(b):
    return struct.unpack('>d', struct.pack('>Q', b))[0]


def is_nan(b):
    return (b & ~SIGN) > INF


def is_inf(b):
    return (b & ~SIGN) == INF


def widen(w):  # lfs: the single's bits as a double, denormals made normal, a NaN's payload kept
    s, e, m = w >> 31, w >> 23 & 0xFF, w & 0x7FFFFF
    if e == 255:
        return s << 63 | INF | m << 29
    if e == 0:
        return s << 63 | d2b(m * 2.0 ** -149)
    return s << 63 | (e - 127 + 1023) << 52 | m << 29


def round_to(x, zero_sign, bits, emin, emax):
    """x (a Fraction) to the format's nearest even value, as a double's bits."""
    if x == 0:
        return zero_sign << 63
    s, x = (1, -x) if x < 0 else (0, x)
    e = x.numerator.bit_length() - x.denominator.bit_length()
    if Fraction(2) ** e > x:
        e -= 1
    ulp = Fraction(2) ** (max(e, emin) - bits + 1)
    n, rest = divmod(x, ulp)
    if rest * 2 > ulp or (rest * 2 == ulp and n & 1):
        n += 1
    v = n * ulp
    if v >= Fraction(2) ** (emax + 1):
        return s << 63 | INF
    return s << 63 | d2b(float(v))


def rd(x, zs, single):
    return round_to(x, zs, 24, -126, 127) if single else round_to(x, zs, 53, -1022, 1023)


def first_nan(*ops):
    for b in ops:
        if is_nan(b):
            return b | 1 << 51
    return None


def f_add(a, b, single, bs=None):
    n = first_nan(a, b)
    if n is not None:
        return n
    if is_inf(a) or is_inf(b):
        return QNAN if is_inf(a) and is_inf(b) and a != b else a if is_inf(a) else b
    x = Fraction(b2d(a)) + Fraction(b2d(b))
    return rd(x, 1 if a >> 63 and b >> 63 else 0, single)


def f_mul(a, b, single):
    n = first_nan(a, b)
    if n is not None:
        return n
    s = (a ^ b) >> 63
    if is_inf(a) or is_inf(b):
        return QNAN if not a << 1 & M64 or not b << 1 & M64 else s << 63 | INF
    return rd(Fraction(b2d(a)) * Fraction(b2d(b)), s, single)


def f_div(a, b, single):
    n = first_nan(a, b)
    if n is not None:
        return n
    s = (a ^ b) >> 63
    za, zb = not a << 1 & M64, not b << 1 & M64
    if is_inf(a):
        return QNAN if is_inf(b) else s << 63 | INF
    if is_inf(b):
        return s << 63
    if zb:
        return QNAN if za else s << 63 | INF
    return rd(Fraction(b2d(a)) / Fraction(b2d(b)), s, single)


def f_madd(a, c, b, single, sub, neg):
    """+-(a * c +- b): the NaN operand in the order A, B, C and never negated; one rounding."""
    n = first_nan(a, b, c)
    if n is not None:
        return n
    bb = b ^ SIGN if sub else b
    sp = (a ^ c) >> 63
    if is_inf(a) or is_inf(c):
        if not a << 1 & M64 or not c << 1 & M64 or (is_inf(bb) and bb >> 63 != sp):
            return QNAN
        r = sp << 63 | INF
    elif is_inf(bb):
        r = bb
    else:
        p, q = Fraction(b2d(a)) * Fraction(b2d(c)), Fraction(b2d(bb))
        zs = 1 if p == 0 and q == 0 and sp and bb >> 63 else 0
        r = rd(p + q, zs, single)
    return r ^ SIGN if neg else r


def fpu(o, rng):
    g = 'fpu'
    singles = [0.0, -0.0, 1.0, -1.0, 1.5, 0.1, 3.0, -2.5, 16777215.0, 1.17549435e-38, 3.4028234663852886e38, 1e-20, 1e20]
    singles = [widen(struct.unpack('>I', struct.pack('>f', x))[0]) for x in singles]
    singles += [widen(rng.getrandbits(1) << 31 | rng.randrange(100, 150) << 23 | rng.getrandbits(23)) for _ in range(12)]
    doubles = [d2b(x) for x in (0.1, -1.0 / 3, 1e300, -1e-300, 2.0 ** 52 + 0.5, 4503599627370497.5)] + \
              [rng.getrandbits(1) << 63 | rng.randrange(900, 1150) << 52 | rng.getrandbits(52) for _ in range(6)]
    special = [INF, INF | SIGN, QNAN, 0x7FF0000000000001, 0xFFF8000000012345, 0xFFF4000000000000]
    nz = lambda b: b << 1 & M64
    pairs = [(x, y) for i, x in enumerate(singles) for y in singles[i::5]]
    mixed = [(x, y) for x in doubles for y in rng.sample(doubles + singles, 4)]
    spec = [(x, y) for x in special for y in special + singles[:4]] + [(y, x) for x in special for y in singles[:4]]
    for a, b in pairs + mixed + spec:
        ab = {'f1': a, 'f2': b}
        # The single-precision forms are defined for single operands only.
        for single in (0, 1) if a & 0x1FFFFFFF == 0 and b & 0x1FFFFFFF == 0 else (0,):
            s = 's' if single else ''
            o.case(g, 'fadd' + s, 'fadd%s f3, f1, f2' % s, ab, {'f3': f_add(a, b, single)})
            o.case(g, 'fsub' + s, 'fsub%s f3, f1, f2' % s, ab,
                   {'f3': f_add(a, b if is_nan(b) else b ^ SIGN, single)})
            o.case(g, 'fmul' + s, 'fmul%s f3, f1, f2' % s, ab, {'f3': f_mul(a, b, single)})
            o.case(g, 'fdiv' + s, 'fdiv%s f3, f1, f2' % s, ab, {'f3': f_div(a, b, single)})
        un = is_nan(a) or is_nan(b)
        o.case(g, 'fcmpu', 'fcmpu cr3, f1, f2', ab, {'cr': (1 if un else cmp_nibble(b2d(a), b2d(b))) << 16})
        o.case(g, 'fsel', 'fsel f3, f1, f2, f4', dict(ab, f4=0x4014000000000000),
               {'f3': b if not is_nan(a) and b2d(a) >= 0 else 0x4014000000000000})
    trip = [(rng.choice(singles), rng.choice(singles), rng.choice(singles)) for _ in range(60)]
    trip += [(rng.choice(special), rng.choice(singles + special), rng.choice(singles + special)) for _ in range(20)]
    trip += [(rng.choice(singles), rng.choice(singles), rng.choice(special)) for _ in range(10)]
    trip += [(x, y, f_mul(x, y, 0) ^ SIGN) for x in singles[2:8] for y in singles[2:8:3]]  # an exact zero difference
    # a * c halfway between two singles and a third operand far below it: a double's rounding first loses the sticky bit.
    half = [(d2b(3.0), d2b(float(n)), d2b(t)) for n in (0x800001, 0x800003, 0x800005, 0x800007, 0x90000D)
            for t in (2.0 ** -40, -2.0 ** -40)]
    for (a, c, b), which in [(t, '') for t in trip] + [(t, '_halfway') for t in half]:
        r = {'f1': a, 'f2': c, 'f4': b}
        for single in (0, 1) if not (a | b | c) & 0x1FFFFFFF else (0,):
            for mn, sub, neg in (('fmadd', 0, 0), ('fmsub', 1, 0), ('fnmadd', 0, 1), ('fnmsub', 1, 1)):
                mn += 's' * single
                o.case(g, mn + which, mn + ' f3, f1, f2, f4', r, {'f3': f_madd(a, c, b, single, sub, neg)})
    for a in singles + doubles + special + [d2b(x) for x in (
            0.5, 1.5, 2.5, -0.5, -1.5, -2.5, 2147483646.5, 2147483647.0, 2147483647.5, 2147483648.0, -2147483648.0,
            -2147483648.5, -2147483649.0, 9223372036854774784.0, 9223372036854775808.0, -9223372036854775808.0, -1e19,
            4294967296.0, 1.1754943508222875e-38, 1.401298464324817e-45, 7.006492321624085e-46, 3.4028235677973366e38,
            1.0000000596046448, 1.0000001788139343)]:
        r = {'f1': a}
        if not is_nan(a):
            o.case(g, 'frsp', 'frsp f3, f1', r, {'f3': a if is_inf(a) else rd(Fraction(b2d(a)), a >> 63, 1)})
        else:
            o.case(g, 'frsp', 'frsp f3, f1', r, {'f3': (a | 1 << 51) & ~0x1FFFFFFF})
        o.case(g, 'fabs', 'fabs f3, f1', r, {'f3': a & ~SIGN})
        o.case(g, 'fnabs', 'fnabs f3, f1', r, {'f3': a | SIGN})
        o.case(g, 'fneg', 'fneg f3, f1', r, {'f3': a ^ SIGN})
        for mn, bits, z in (('fctiw', 32, 0), ('fctiwz', 32, 1), ('fctid', 64, 0), ('fctidz', 64, 1)):
            top = 1 << (bits - 1)
            if is_nan(a) or a == INF | SIGN:
                v = -top
            elif a == INF:
                v = top - 1
            else:
                x = Fraction(b2d(a))
                v = min(max(int(x) if z else round(x), -top), top - 1)
            if bits == 32:
                o.case(g, mn, [mn + ' f3, f1', 'stfiwx f3, 0, r4'], dict(r, r4=MEM), {}, [(MEM, bytes(8))],
                       [(MEM, (v & M32).to_bytes(4, 'big') + bytes(4))])
            else:
                o.case(g, mn, mn + ' f3, f1', r, {'f3': v & M64})
        if not is_nan(a) and not a >> 63 or not nz(a):
            if not is_inf(a):  # the root: math.isqrt on the scaled mantissa, to nearest
                x = Fraction(b2d(a))
                if x:
                    k = 200
                    n = math.isqrt(x.numerator * x.denominator << 2 * k)
                    root = Fraction(n, x.denominator << k)
                    if root * root != x:
                        root += Fraction(1, x.denominator << k + 1)  # between two multiples: never exactly halfway
                    o.case(g, 'fsqrt', 'fsqrt f3, f1', r, {'f3': rd(root, 0, 0)})
                    if not a & 0x1FFFFFFF:
                        o.case(g, 'fsqrts', 'fsqrts f3, f1', r, {'f3': rd(root, 0, 1)})
    for v in (0, 1, M64, 1 << 63, (1 << 63) - 1, (1 << 53) + 1, (1 << 54) + 3, 0x123456789ABCDEF1):
        o.case(g, 'fcfid', 'fcfid f3, f1', {'f1': v}, {'f3': rd(Fraction(s64(v)), 0, 0)})


# ---------------------------------------------------------------------------------------------------------------------
# VMX: elements by width; the vector floats in non-Java mode
# ---------------------------------------------------------------------------------------------------------------------
def split(v, bits):
    n = sum(w << (96 - 32 * i) for i, w in enumerate(v))
    return [n >> (128 - bits * (i + 1)) & (1 << bits) - 1 for i in range(128 // bits)]


def join(e, bits):
    n = 0
    for x in e:
        n = n << bits | x & (1 << bits) - 1
    return [n >> (96 - 32 * i) & M32 for i in range(4)]


def sgn(x, bits):
    return x - (1 << bits) if x >> (bits - 1) else x


def clamp(x, lo, hi):
    return min(max(x, lo), hi)


def vmx(o, rng):
    edge = {8: [0, 1, 0x7F, 0x80, 0xFF, 0x81, 0x7E, 0x10], 16: [0, 1, 0x7FFF, 0x8000, 0xFFFF, 0x8001, 0x00FF, 0x0100],
            32: [0, 1, 0x7FFFFFFF, 0x80000000, M32, 0x80000001, 0x0000FFFF, 0x00010000]}

    def operands(bits, n=6):
        c = 128 // bits
        return [join([rng.choice(edge[bits]) if k % 2 else rng.getrandbits(bits) for _ in range(c)], bits) for k in range(n)]

    v128 = {'vand', 'vandc', 'vor', 'vxor', 'vnor', 'vpkshss', 'vpkshus', 'vpkswss', 'vpkswus', 'vpkuhum', 'vpkuhus',
            'vpkuwum', 'vpkuwus', 'vmrghw', 'vmrglw', 'vrlw', 'vslw', 'vsrw', 'vsraw', 'vcmpequw', 'vslo', 'vsro'}

    def three(group, mn, a, b, r, rc=None):
        """mn vD, vA, vB; the destination also as each source; the 128-register form; rc: CR6 of the record form."""
        o.case(group, mn, mn + ' v3, v4, v5', {'v4': a, 'v5': b}, {'v3': r})
        o.case(group, mn + '_da', mn + ' v3, v3, v5', {'v3': a, 'v5': b}, {'v3': r})
        o.case(group, mn + '_db', mn + ' v3, v4, v3', {'v4': a, 'v3': b}, {'v3': r})
        if rc is not None:
            o.case(group, mn + '_rc', mn + '. v3, v4, v5', {'v4': a, 'v5': b}, {'v3': r, 'cr': rc << 4})
        if mn in v128:
            o.case(group, mn + '128', mn + '128 v100, v40, v70', {'v40': a, 'v70': b}, {'v100': r})

    cr6 = lambda e, bits: 8 if all(e) else 2 if not any(e) else 0
    for bits, t in ((8, 'b'), (16, 'h'), (32, 'w')):
        top, full = 1 << (bits - 1), (1 << bits) - 1
        S = lambda x: sgn(x, bits)
        ops = {
            'vaddu%sm' % t: lambda a, b: a + b, 'vsubu%sm' % t: lambda a, b: a - b,
            'vaddu%ss' % t: lambda a, b: min(a + b, full), 'vsubu%ss' % t: lambda a, b: max(a - b, 0),
            'vadds%ss' % t: lambda a, b: clamp(S(a) + S(b), -top, top - 1),
            'vsubs%ss' % t: lambda a, b: clamp(S(a) - S(b), -top, top - 1),
            'vavgu%s' % t: lambda a, b: (a + b + 1) >> 1, 'vavgs%s' % t: lambda a, b: (S(a) + S(b) + 1) >> 1,
            'vmaxu%s' % t: max, 'vminu%s' % t: min,
            'vmaxs%s' % t: lambda a, b: max(S(a), S(b)), 'vmins%s' % t: lambda a, b: min(S(a), S(b)),
            'vsl%s' % t: lambda a, b: a << (b % bits), 'vsr%s' % t: lambda a, b: a >> (b % bits),
            'vsra%s' % t: lambda a, b: S(a) >> (b % bits),
            'vrl%s' % t: lambda a, b: a << (b % bits) | a >> (bits - b % bits),
        }
        if bits == 32:
            ops['vaddcuw'] = lambda a, b: (a + b) >> 32
            ops['vsubcuw'] = lambda a, b: int(a >= b)
        for mn, f in ops.items():
            for a in operands(bits, 5):
                for b in operands(bits, 2):
                    three('vmx_int', mn, a, b, join([f(x, y) for x, y in zip(split(a, bits), split(b, bits))], bits))
        for mn, f in (('vcmpequ' + t, lambda a, b: a == b), ('vcmpgtu' + t, lambda a, b: a > b),
                      ('vcmpgts' + t, lambda a, b: S(a) > S(b))):
            vs = operands(bits, 6)
            for a, b in [(a, b) for a in vs for b in vs[:3]] + [([0] * 4, [M32] * 4), ([1] * 4, [0] * 4)]:
                e = [f(x, y) for x, y in zip(split(a, bits), split(b, bits))]
                three('vmx_compare', mn, a, b, join([full * x for x in e], bits), cr6(e, bits))
        for a in operands(bits, 4):
            b = operands(bits, 1)[0]
            x, y, h = split(a, bits), split(b, bits), 64 // bits
            three('vmx_permute', 'vmrgh' + t, a, b, join([z for p in zip(x[:h], y[:h]) for z in p], bits))
            three('vmx_permute', 'vmrgl' + t, a, b, join([z for p in zip(x[h:], y[h:]) for z in p], bits))
            for i in range(128 // bits):
                o.case('vmx_permute', 'vsplt' + t, 'vsplt%s v3, v5, %d' % (t, i), {'v5': b}, {'v3': join([y[i]] * (2 * h), bits)})
        for i in (-16, -1, 0, 1, 15):
            o.case('vmx_permute', 'vspltis' + t, 'vspltis%s v3, %d' % (t, i), {}, {'v3': join([i] * (128 // bits), bits)})
        if bits > 8:
            half = bits // 2
            n = {16: 'h', 32: 'w'}[bits]
            hf, ht = (1 << half) - 1, 1 << (half - 1)
            packs = {'vpku%sum' % n: lambda x: x & hf, 'vpku%sus' % n: lambda x: min(x, hf),
                     'vpks%sss' % n: lambda x: clamp(S(x), -ht, ht - 1), 'vpks%sus' % n: lambda x: clamp(S(x), 0, hf)}
            for mn, f in packs.items():
                for a in operands(bits, 5):
                    for b in operands(bits, 2):
                        three('vmx_pack', mn, a, b, join([f(x) for x in split(a, bits) + split(b, bits)], half))
        if bits < 32:
            for b in operands(bits, 6):
                e = [sgn(x, bits) for x in split(b, bits)]
                h = len(e) // 2
                for mn, r in (('vupkhs' + t, e[:h]), ('vupkls' + t, e[h:])):
                    o.case('vmx_pack', mn, mn + ' v3, v5', {'v5': b}, {'v3': join(r, bits * 2)})
                    o.case('vmx_pack', mn + '_db', mn + ' v3, v3', {'v3': b}, {'v3': join(r, bits * 2)})
    for a, b in zip(operands(32, 8), operands(32, 8)):
        for mn, f in (('vand', lambda x, y: x & y), ('vandc', lambda x, y: x & ~y), ('vor', lambda x, y: x | y),
                      ('vxor', lambda x, y: x ^ y), ('vnor', lambda x, y: ~(x | y))):
            three('vmx_int', mn, a, b, [f(x, y) & M32 for x, y in zip(a, b)])
        c = operands(8, 1)[0]
        o.case('vmx_permute', 'vsel', 'vsel v3, v4, v5, v6', {'v4': a, 'v5': b, 'v6': c},
               {'v3': [x & ~z & M32 | y & z for x, y, z in zip(a, b, c)]})
        both = split(a, 8) + split(b, 8)
        r = join([both[x & 31] for x in split(c, 8)], 8)
        o.case('vmx_permute', 'vperm', 'vperm v3, v4, v5, v6', {'v4': a, 'v5': b, 'v6': c}, {'v3': r})
        o.case('vmx_permute', 'vperm_dc', 'vperm v6, v4, v5, v6', {'v4': a, 'v5': b, 'v6': c}, {'v6': r})
        o.case('vmx_permute', 'vperm_same', 'vperm v3, v4, v4, v6', {'v4': a, 'v6': c},
               {'v3': join([both[x & 15] for x in split(c, 8)], 8)})
        o.case('vmx_permute', 'vperm128', 'vperm128 v100, v40, v70, v6', {'v40': a, 'v70': b, 'v6': c}, {'v100': r})
    a, b = operands(8, 1)[0], join(range(16, 32), 8)
    n = sum(w << (96 - 32 * i) for i, w in enumerate(a))
    both = split(a, 8) + split(b, 8)
    for i in range(16):
        o.case('vmx_permute', 'vsldoi', 'vsldoi v3, v4, v5, %d' % i, {'v4': a, 'v5': b}, {'v3': join(both[i:i + 16], 8)})
        o.case('vmx_permute', 'vsldoi128', 'vsldoi128 v100, v40, v70, %d' % i, {'v40': a, 'v70': b},
               {'v100': join(both[i:i + 16], 8)})
        sh = [i << 3 | 0x80000085] * 4  # vslo / vsro take bits 121-124 only
        three('vmx_permute', 'vslo', a, sh, [(n << 8 * i) >> (96 - 32 * k) & M32 for k in range(4)])
        three('vmx_permute', 'vsro', a, sh, [(n >> 8 * i) >> (96 - 32 * k) & M32 for k in range(4)])
    for i in range(8):  # vsl / vsr: every byte must hold the same count
        cnt = [i * 0x01010101] * 4
        three('vmx_permute', 'vsl', a, cnt, [(n << i) >> (96 - 32 * k) & M32 for k in range(4)])
        three('vmx_permute', 'vsr', a, cnt, [(n >> i) >> (96 - 32 * k) & M32 for k in range(4)])
    for i in (0, 0x1B, 0xE4, 0x4E, 0x93, 0xFF):
        o.case('vmx_permute', 'vpermwi128', 'vpermwi128 v100, v70, 0x%X' % i, {'v70': a},
               {'v100': [a[i >> (6 - 2 * k) & 3] for k in range(4)]})
        for z in range(4):
            o.case('vmx_permute', 'vrlimi128', 'vrlimi128 v100, v70, %d, %d' % (i & 15, z), {'v70': a, 'v100': b},
                   {'v100': [a[(k + z) % 4] if i & 8 >> k else b[k] for k in range(4)]})


def vmx_float(o, rng):
    g = 'vmx_float'
    f2w = lambda x: struct.unpack('>I', struct.pack('>f', x))[0]
    DEN, NANQ = 0x00000001, 0x7FC00000
    vals = [0, 0x80000000, f2w(1.0), f2w(-1.0), f2w(1.5), f2w(0.1), f2w(-2.5), f2w(3e38), f2w(-1e-37), 0x7F800000,
            0xFF800000, NANQ, 0xFFC12345, 0x7F800001, DEN, 0x807FFFFF, 0x00800000, 0x7F7FFFFF] + \
           [rng.getrandbits(1) << 31 | rng.randrange(100, 150) << 23 | rng.getrandbits(23) for _ in range(14)]
    daz = lambda w: w & 0x80000000 if not w >> 23 & 0xFF else w

    def narrow(b):  # a double's bits holding a single, flushed
        if is_nan(b):
            return (b >> 32 & 0x80000000) | 0x7F800000 | (b >> 29 & 0x7FFFFF) | 0x400000
        return daz(f2w(b2d(b)))

    W = lambda w: widen(daz(w))
    quads = [[rng.choice(vals) for _ in range(4)] for _ in range(24)] + [vals[i:i + 4] for i in range(0, 16, 4)]
    nan = lambda w: w & 0x7FFFFFFF > 0x7F800000

    def run(mn, args, f, quads=quads):
        """mn vD, the args' registers: f takes one word of each. Returns the operands and results."""
        names, done = {'a': 'v4', 'b': 'v5', 'c': 'v6'}, []
        for i in range(len(quads)):
            q = {k: quads[(i * (3 + 2 * j) + j) % len(quads)] for j, k in enumerate(args)}
            r = [f(*(q[k][l] for k in args)) for l in range(4)]
            o.case(g, mn, '%s v3, %s' % (mn, ', '.join(names[k] for k in args)), {names[k]: q[k] for k in args}, {'v3': r})
            done.append((q, r))
        return done

    run('vaddfp', 'ab', lambda a, b: narrow(f_add(W(a), W(b), 1)))
    run('vsubfp', 'ab', lambda a, b: narrow(f_add(W(a), W(b) if nan(b) else W(b) ^ SIGN, 1)))
    # vmaddfp vD, vA, vC, vB
    run('vmaddfp', 'acb', lambda a, c, b: narrow(f_madd(W(a), W(c), W(b), 1, 0, 0)))
    run('vnmsubfp', 'acb', lambda a, c, b: narrow(f_madd(W(a), W(c), W(b), 1, 1, 1)))
    key = lambda w: w if not w >> 31 else -(w & 0x7FFFFFFF) - 1  # ordered, -0 below +0

    def pick(a, b, best):
        for w in (a, b):
            if nan(w):
                return w | 0x400000
        return a if best(key(a), key(b)) == key(a) else b
    # The books do not say whether a denormal comes out of these as itself or as a zero: no denormals here.
    normal = [[daz(w) for w in q] for q in quads]
    run('vmaxfp', 'ab', lambda a, b: pick(a, b, max), normal)
    run('vminfp', 'ab', lambda a, b: pick(a, b, min), normal)
    lt = lambda a, b: not nan(a) and not nan(b) and b2d(W(a)) < b2d(W(b))
    eq = lambda a, b: not nan(a) and not nan(b) and b2d(W(a)) == b2d(W(b))
    for mn, f in (('vcmpeqfp', eq), ('vcmpgtfp', lambda a, b: lt(b, a)), ('vcmpgefp', lambda a, b: lt(b, a) or eq(a, b))):
        for q, r in run(mn, 'ab', lambda a, b: M32 * f(a, b)):
            o.case(g, mn + '_rc', mn + '. v3, v4, v5', {'v4': q['a'], 'v5': q['b']},
                   {'v3': r, 'cr': (8 if all(r) else 2 if not any(r) else 0) << 4})
    bnd = lambda a, b: (0x80000000 if nan(a) or nan(b) or lt(b, a) else 0) | \
                       (0x40000000 if nan(a) or nan(b) or lt(a, b ^ 0x80000000) else 0)
    for q, r in run('vcmpbfp', 'ab', bnd):
        o.case(g, 'vcmpbfp_rc', 'vcmpbfp. v3, v4, v5', {'v4': q['a'], 'v5': q['b']},
               {'v3': r, 'cr': (0 if any(r) else 2) << 4})
    for i in (0, 1, 8, 31):
        for q in quads[:16]:
            def conv(w, lo, hi):
                if nan(w):
                    return 0
                if w & 0x7FFFFFFF == 0x7F800000:
                    return lo if w >> 31 else hi
                return clamp(int(Fraction(b2d(W(w))) * (1 << i)), lo, hi)
            o.case(g, 'vctsxs', 'vctsxs v3, v5, %d' % i, {'v5': q}, {'v3': [conv(w, -(1 << 31), (1 << 31) - 1) for w in q]})
            o.case(g, 'vctuxs', 'vctuxs v3, v5, %d' % i, {'v5': q}, {'v3': [conv(w, 0, M32) for w in q]})
            o.case(g, 'vcfsx', 'vcfsx v3, v5, %d' % i, {'v5': q}, {'v3': [narrow(rd(Fraction(s32(w), 1 << i), 0, 1)) for w in q]})
            o.case(g, 'vcfux', 'vcfux v3, v5, %d' % i, {'v5': q}, {'v3': [narrow(rd(Fraction(w, 1 << i), 0, 1)) for w in q]})
    rounds = [[f2w(x) for x in t] for t in ((0.5, 1.5, 2.5, -0.5), (-1.5, -2.5, 2.4, -2.7), (8388607.5, -8388607.5, 1e10, -1e10),
                                            (0.0, -0.0, 0.99999994, -0.99999994))] + quads[:12]
    for q in rounds:
        for mn, f in (('vrfin', round), ('vrfiz', int), ('vrfip', math.ceil), ('vrfim', math.floor)):
            def rnd(w):
                if nan(w):
                    return w | 0x400000
                if w & 0x7FFFFFFF == 0x7F800000:
                    return w
                return f2w(math.copysign(f(b2d(W(w))), -1.0 if w >> 31 else 1.0))
            o.case(g, mn, mn + ' v3, v5', {'v5': q}, {'v3': [rnd(w) for w in q]})


def make(folder, seed=0x59414B5A):
    o = Out(folder)
    for part in (integers, memory, fpu, vmx, vmx_float):
        part(o, random.Random(seed))
    return o.write()


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('out')
    ap.add_argument('--seed', type=lambda s: int(s, 0), default=0x59414B5A)
    a = ap.parse_args()
    print('  %d cases from the definitions' % make(a.out, a.seed))
