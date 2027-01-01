"""codegen_batch9_narrow_remainder_test.py: ideas 5559 (bytes and halfwords beside each other are read at once), 5560 (a remainder by a power of two is a mask) and 5561 (the class table names the function), module cc23

    python tools/tests/codegen_batch9_narrow_remainder_test.py            (half a minute)

1. The places the rules are made for are taken; a store, a call, a label, a fence, a written base or a register read too early leaves the text as it is.
2. Straight stretches made up at random (loads of every width off two bases that may be one, register work, stores, labels, divisions): the old and the new text, compiled by the PC's clang++, leave the same registers and memory on random bytes,
   with divisors of 0, 1, every power of two and any number.
3. The same with the rules broken in one place each: every fault is found.
4. 5561 with class tables made up at random, the guest's memory holding them: objects of that class, of another one, null objects behind the guard's flag; the same registers, ctr and call; a wrong function, slot or flag is found.
RENUT_B9_RULES=<folder>: other rules than tools/batch9; RENUT_TOOLS=<folder>: another tools folder.
"""
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.environ.get('RENUT_TOOLS') or os.path.dirname(HERE)
RULES = os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9')
sys.path[:0] = [RULES, TOOLS]
import cc23  # noqa: E402

CLANG = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
HEAD = '[[gnu::always_inline]] static inline void %s_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, S& s) {\n\ts.Hit(1);\n'
TWO8 = '\tr10.u64 = REX_LOAD_D_U8(REX_RQ(r30), 4);\n%s\tl_r9.u64 = REX_VALUE_LOAD(REX_LOAD_D_U8(REX_RQ(r30), 5));\n'
TWO16 = '\tr10.u64 = REX_Q16(REX_LOAD_D_U16(r30.u32, 8));\n%s\tl_r9.u64 = REX_Q16(REX_LOAD_D_U16(REX_RQZ(r30), 10));\n'
REM = '\tr9.u64 = rex::ppc::divwu(r8.u32, r11.u32);\n%s\tr11.s64 = int64_t(r9.s32) * int64_t(r11.s32);\n%s\tr11.u64 = r8.u64 - r11.u64;\n'
TRAP = '\tif (REX_NX_TRAPS_ON && (r11.s32 == 0 || r11.u32 < 0u)) [[unlikely]] { REX_TRAP_SAID(0); }\n'
PRELUDE = r'''
#include <cstdint>
#include <cstdio>
#include <cstring>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
union PPCRegister { int8_t s8; uint8_t u8; int16_t s16; uint16_t u16; int32_t s32; uint32_t u32; int64_t s64; uint64_t u64; };
struct Cr { bool lt, gt, eq; template <class T> void compare(T a, T b, int) { lt = a < b; gt = a > b; eq = a == b; } };
struct R { PPCRegister r[8]; Cr cr6; };
static u8 M[4096]; static int traps; static const int xer = 0;
template <class T> static T rd(u32 a) { T v; memcpy(&v, M + (a & 2047), sizeof v); return v; }
#define REX_RQ(r) (r).u32
#define REX_RQZ(r) (r).u32
#define REX_Q16(v) ((u64)(v))
#define REX_VALUE_LOAD(v) ((u64)(u32)(v))
#define REX_LOAD_D_U8(r, d) rd<u8>((u32)(r) + (d))
#define REX_LOAD_D_U16(r, d) __builtin_bswap16(rd<u16>((u32)(r) + (d)))
#define REX_LOAD_D_U32(r, d) __builtin_bswap32(rd<u32>((u32)(r) + (d)))
#define BANJO_HOT_STORE_D_U8(r, d, v) (void)(M[((u32)(r) + (d)) & 2047] = (u8)(v))
#define REX_PF_TRAIL(a, b, c) (void)0
#define REX_NX_TRAPS_ON 1
#define REX_TRAP_SAID(t) ++traps
namespace rex::ppc { static inline u32 divwu(u32 n, u32 d) { return d ? n / d : 0; } }
'''
REGS = ['r11', 'r10', 'r9', 'l_r8', 'll_r7', 'ctx.r6']
BASES = ['r31', 'l_r5']


def stretch(R):
    """a straight stretch made up at random"""
    out = []; pick = lambda: R.choice(REGS)
    for _ in range(R.randrange(4, 16)):
        k = R.random(); b = R.choice(BASES)
        if k < 0.34:
            o = R.randrange(0, 12); out.append('\t%s.u64 = %s;' % (pick(), R.choice(['%s', 'REX_VALUE_LOAD(%s)']) % ('REX_LOAD_D_U8(%s, %d)' % (R.choice(['REX_RQ(%s)', '%s.u32']) % b, o))))
        elif k < 0.60:
            o = 2 * R.randrange(0, 8); out.append('\t%s.u64 = %s;' % (pick(), R.choice(['%s', 'REX_Q16(%s)', 'REX_VALUE_LOAD(%s)', 'REX_VALUE_LOAD(REX_Q16(%s))']) % ('REX_LOAD_D_U16(REX_RQZ(%s), %d)' % (b, o))))
        elif k < 0.66: out.append('\t%s.u64 = REX_LOAD_D_U32(REX_RQ(%s), %d);' % (pick(), b, 4 * R.randrange(0, 4)))
        elif k < 0.80: x = pick(); out.append(R.choice(['\t%s.u64 = %s.u64 + %s.u64;', '\t%s.s64 = %s.s16; // %s', '\t%s.u64 = ((uint32_t)(%s.u32 << 3)) ^ %s.u64;']) % (x, pick(), pick()))
        elif k < 0.84: out.append('\tcr6.compare<uint32_t>(%s.u32, %s.u32, xer);' % (pick(), pick()))
        elif k < 0.88: out.append('\tBANJO_HOT_STORE_D_U8(REX_RQ(%s), %d, %s.u32);' % (b, R.randrange(0, 14), pick()))
        elif k < 0.90: out.append('\t%s.s64 = %s.s64 + 1;' % (b, b))
        elif k < 0.92: out.append('loc_%08X:' % (0x82000000 + len(out)))
        else:
            q, n, d, p = [R.choice(REGS) for _ in range(4)]; mid = ['\t%s.u64 = %s.u64 + 5;' % (pick(), pick()), TRAP[:-1].replace('r11', d), '\tcr6.compare<int32_t>(%s.s32, 0, xer);' % pick()]
            some = lambda: R.sample(mid, R.randrange(0, 3))
            out += ['\t%s.u64 = rex::ppc::divwu(%s.u32, %s.u32);' % (q, n, d)] + some() + ['\t%s.s64 = int64_t(%s.s32) * int64_t(%s.s32);' % ((p,) + tuple(R.sample([q, d], 2)))] + some() + ['\t%s.u64 = %s.u64 - %s.u64;' % (pick(), n, p)]
    return '\n'.join(out) + '\n'


def program(pairs):
    """old and new text of every stretch, run on random registers and bytes"""
    t = [PRELUDE]
    for i, (old, new) in enumerate(pairs):
        for tag, body in (('a', old), ('b', new)):
            body = body.replace('ctx.r6', 'c_r6'); names = REGS[:5] + ['c_r6'] + BASES
            t.append('static void %s%d(R& z) { %s Cr& cr6 = z.cr6;\n%s\n}\n' % (tag, i, ' '.join('PPCRegister& %s = z.r[%d];' % (n, k) for k, n in enumerate(names)), body))
    t.append('static void (*F[][2])(R&) = {%s};\n' % ', '.join('{a%d, b%d}' % (i, i) for i in range(len(pairs))))
    t.append(r'''
static u64 X = 88172645463325252ull; static u64 rnd() { X ^= X << 13; X ^= X >> 7; X ^= X << 17; return X; }
static u64 value() { u64 h = rnd() & 3 ? 0 : rnd() << 32; switch (rnd() % 6) { case 0: return h | (1u << (rnd() % 32)); case 1: return h | (u32)(rnd() % 4); case 2: return h | (0u - (u32)(rnd() % 3)); case 3: return h | (u32)(rnd() % 300); default: return h | (u32)rnd(); } }
int main() { int bad = 0; static u8 S[4096], A[4096];
  for (unsigned i = 0; i < sizeof F / sizeof *F; ++i) { bool d = false;
    for (int k = 0; k < 400 && !d; ++k) { R z; memset(&z, 0, sizeof z); for (auto& r : z.r) r.u64 = value(); z.r[6].u64 = 512 + (rnd() % 64); z.r[7].u64 = rnd() & 1 ? z.r[6].u64 : 512 + (rnd() % 64);
      for (int j = 480; j < 640; ++j) S[j] = (u8)rnd(); R y = z; memcpy(M, S, 4096); traps = 0; F[i][0](z); int t = traps; memcpy(A, M, 4096); memcpy(M, S, 4096); traps = 0; F[i][1](y);
      d = t != traps || memcmp(A, M, 4096) || memcmp(&z, &y, sizeof z); }
    bad += d; }
  printf("%d\n", bad); }
''')
    return ''.join(t)


def new_text(body):
    s, a = cc23._file59(HEAD % 'f' + body + '}\n'); s, b = cc23._file60(s)
    return s[len(HEAD % 'f'):-2], a, b


def differ(pairs): return run(program(pairs))


def run(text):
    d = tempfile.mkdtemp(prefix='b9n_')
    try:
        with open(d + '/t.cpp', 'w') as f: f.write(text)
        r = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', d + '/t.cpp', '-o', d + '/t.exe'], capture_output=True, text=True)
        if r.returncode: raise AssertionError(r.stderr[:3000])
        return int(subprocess.run([d + '/t.exe'], capture_output=True, text=True, check=True).stdout)
    finally: shutil.rmtree(d, ignore_errors=True)


class TestNarrowAndRemainder(unittest.TestCase):
    def test_taken(self):
        for t in (TWO8, TWO16):
            for mid in ('', '\tr8.u64 = r7.u64 + 3;\n\tcr6.compare<int32_t>(r8.s32, 0, xer);\n', '\tr8.u64 = REX_LOAD_D_U32(REX_RQ(r29), 16);\n', '\tREX_PF_TRAIL(r30.u32 + 8, 0x82000000u, 0);\n'):
                s, n = cc23._file59(HEAD % 'f' + t % mid + '}\n'); self.assertEqual(n, 1, s); self.assertEqual(s.count('REX_LOAD_D_U16(' if t is TWO8 else 'REX_LOAD_D_U16('), 1 if t is TWO8 else 0)
        for a, b in (('', ''), (TRAP, ''), ('\tr7.u64 = r6.u64;\n', '\tr5.u64 = r11.u64;\n'), (TRAP, TRAP.replace('r11', 'r3'))):
            s, n = cc23._file60(HEAD % 'f' + REM % (a, b) + '}\n'); self.assertEqual(n, 1, s); self.assertIn('else { r9.u64 = rex::ppc::divwu((uint32_t)rex_dn_, rex_dd_);', s)

    def test_left_alone(self):
        for t in (TWO8, TWO16):
            for mid in ('\tBANJO_HOT_STORE_D_U8(REX_RQ(r29), 0, r8.u32);\n', 'loc_82000010:\n', '\t{ f_sub_82000100(ctx, base, s); if (s.Stopped()) return; }\n', '\tREX_GUEST_LWSYNC();\n', '\tr30.s64 = r30.s64 + 1;\n', '\tr8.u64 = l_r9.u64;\n',
                        '\tl_r9.u64 = r8.u64;\n', '\tif (cr6.eq) goto loc_82000020;\n', '\ts.Hit(2);\n', '\tREX_LOOP_BARRIER();\n'):
                s = HEAD % 'f' + t % mid + '}\n'; self.assertEqual(cc23._file59(s), (s, 0))
        for s in (TWO8.replace('r30', 'l_r1') % '', TWO8.replace(', 5)', ', 6)') % '', TWO16.replace('8)', '6)').replace('10)', '8)') % '', TWO8.replace('l_r9.', 'r10.') % '', TWO8.replace('r10.', 'r30.') % ''):
            s = HEAD % 'f' + s + '}\n'; self.assertEqual(cc23._file59(s), (s, 0))
        s = HEAD % 'o' + TWO8 % '' + REM % ('', '') + '}\n'; self.assertEqual(cc23._file59(s), (s, 0)); self.assertEqual(cc23._file60(s), (s, 0))
        for a, b in (('loc_82000010:\n', ''), ('\tr8.u64 = r7.u64;\n', ''), ('\tr9.u64 = r7.u64;\n', ''), ('', '\tr8.u64 = r7.u64;\n'), ('', '\tr11.u64 = r7.u64;\n'), ('\tr11.u64 = r7.u64;\n', ''), ('', '\t{ f_sub_82000100(ctx, base, s); }\n')):
            s = HEAD % 'f' + REM % (a, b) + '}\n'; self.assertEqual(cc23._file60(s), (s, 0))

    def test_several_functions_asked(self):
        """a call that asks for two functions: the first one's table is asked, the word is right for both tests"""
        s = self.CALL % ('', 'r11.u64 = REX_LOAD_D_U32(REX_RQZ(r11), 84);', '', '', 0x82101000); s = s.replace(' }\n', ' } else if (REX_PROMOTED_IS(ctr.u32, 0x82105000u)) { REX_PROMOTED_CALL(0x82105000, sub_82105000); }\n')
        s, n = cc23._file61(HEAD % 'f' + s + '}\n', self.AT); self.assertEqual(n, 1); self.assertIn('? 0x82101000u :', s)

    def test_tables_of_one_object(self):
        """F1 stands in four tables, F2 in three: on one object the two calls ask the two tables that hold both; on two objects, or where none holds both, the slots are loaded"""
        A, B, C, D, E = (0x82000400 + 0x100 * k for k in range(5)); F1, F2 = 0x82101000, 0x82102000
        two = lambda o: ''.join('\tr11.u64 = REX_LOAD_D_U32(REX_RQZ(%s), 0);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQZ(r11), %d);\n\tctr.u64 = r11.u64;\n\tif (REX_PROMOTED_IS(ctr.u32, 0x%08Xu)) ++traps;\n' % x for x in (('r31', 84, F1), (o, 88, F2)))
        at = {(84, F1): (A, B, C, D), (88, F2): (A, B, E)}
        s, n = cc23._file61(HEAD % 'f' + two('r31') + '}\n', at); self.assertEqual(n, 2, s); self.assertEqual(s.count('(r11.u32 == 0x%08Xu) | (r11.u32 == 0x%08Xu)' % (A, B)), 2, s)
        for o, w in (('r30', at), ('r31', {(84, F1): (A, B, C), (88, F2): (D, E, E + 256)})): s = HEAD % 'f' + two(o) + '}\n'; self.assertEqual(cc23._file61(s, w), (s, 0))

    def test_fresh_narrow_store(self):
        """a load over a byte or halfword stored a few lines before would wait for the store buffer: left alone; a wider store, another register or other bytes do not matter"""
        base = re.search(r'\((?:REX_\w+\()?((?:l_)?r\d+)', TWO8)[1]; o = min(int(x) for x in re.findall(r', (\d+)\)', TWO8))
        for st, d, taken in (('U8', o, 0), ('U8', o + 1, 0), ('U8', o + 2, 1), ('U8', o - 1, 1), ('U16', o, 1), ('U32', o - 2, 1)):
            t = '\tBANJO_HOT_STORE_D_%s(REX_RQ(%s), %d, r8.u32);\n' % (st, base, d) + TWO8 % ''; self.assertEqual(cc23._file59(HEAD % 'f' + t + '}\n')[1], taken, t)
        t = '\tBANJO_HOT_STORE_D_U8(REX_RQ(r29), %d, r8.u32);\n' % o + TWO8 % ''; self.assertEqual(cc23._file59(HEAD % 'f' + t + '}\n')[1], 1)

    def stretches(self, seed, count):
        R = random.Random(seed); P = []; A = B = 0
        while len(P) < count:
            old = stretch(R); new, a, b = new_text(old)
            if a or b: P.append((old, new)); A += a; B += b
        return P, A, B

    AT = {(84, 0x82101000): (0x82000400,), (88, 0x82102000): (0x82000400, 0x82000500, 0x82000600), (92, 0x82104000): (0x82000400, 0x82000500), (0, 0x82103000): (0x82000440,)}
    CALL = ('\tr11.u64 = REX_LOAD_D_U32(REX_RQZ(r31), 0);\n%s\t%s\n%s\tctr.u64 = r11.u64;\n%s\tif (REX_PROMOTED_IS(ctr.u32, 0x%08Xu)) [[likely]] { REX_PROMOTED_CALL(0x82101000, sub_82101000); }\n')

    def test_class_table(self):
        plain, guard = 'r11.u64 = REX_LOAD_D_U32(REX_RQZ(r11), %d);', 'r11.u64 = REX_LOAD_U32(t9__0 ? m_r1.u32 : r11.u32 + %d);'
        for form in (plain, guard):
            for mid in ('', '\tr10.u64 = r11.u64;\n', '\tBANJO_HOT_STORE_D_U8(REX_RQ(r30), 0, r8.u32);\n'):
                s, n = cc23._file61(HEAD % 'f' + self.CALL % ('', form % 84, mid, mid, 0x82101000) + '}\n', self.AT); self.assertEqual(n, 1, s)
                self.assertIn('r11.u32 == 0x82000400u%s, 1, 0.98) ? 0x82101000u : (uint64_t)(REX_LOAD_' % (')' if form is guard else ''), s); self.assertEqual('(!t9__0) & ' in s, form is guard)
        s, n = cc23._file61(HEAD % 'f' + self.CALL % ('', plain % 92, '', '', 0x82104000) + '}\n', self.AT); self.assertEqual(n, 1); self.assertIn('(r11.u32 == 0x82000400u) | (r11.u32 == 0x82000500u), 1, 0.98)', s)
        for h, a, form, b, c, f in (('f', '', plain % 88, '', '', 0x82102000), ('f', '', plain % 88, '', '', 0x82101000), ('o', '', plain % 84, '', '', 0x82101000), ('f', '', plain % 84, 'loc_82000010:\n', '', 0x82101000), ('f', '', plain % 84, '', 'loc_82000010:\n', 0x82101000),
                                    ('f', '', plain % 84, '\tr11.s64 = r11.s64 + 4;\n', '', 0x82101000), ('f', '', plain % 84, '', '\tctr.u64 = r9.u64 + 1;\n', 0x82101000), ('f', '', 'r10.u64 = REX_LOAD_D_U32(REX_RQZ(r11), 84);', '', '', 0x82101000)):
            s = HEAD % h + self.CALL % (a, form, b, c, f) + '}\n'; self.assertEqual(cc23._file61(s, self.AT), (s, 0))

    def tables(self, seed, count):
        """places with a class table of their own each, at 512 + 8 k of the memory: [(text, at)]"""
        R = random.Random(seed); P = []
        for k in range(count):
            slot = 4 * R.randrange(0, 40); V = 0x82000000 + 1024 + 4 * R.randrange(0, 32); F = 0x82100000 + 16 * R.randrange(0, 4096); x = R.choice(['r11', 'r10']); g = R.random() < 0.4
            form = ('%s.u64 = REX_LOAD_U32(t9__0 ? m_r1.u32 : r11.u32 + %d);' if g and slot else '%s.u64 = REX_LOAD_D_U32(REX_RQZ(r11), %d);') % (x, slot)
            old = '\tr11.u64 = REX_LOAD_U32(t9__0 ? m_r1.u32 : r31.u32);\n\t%s\n%s\tctr.u64 = %s.u64;\n%s\tif (REX_PROMOTED_IS(ctr.u32, 0x%08Xu)) ++traps;\n' % (form, R.choice(['', '\tr9.u64 = %s.u64 + 1;\n' % x]), x, R.choice(['', '\tll_r7.u64 = r11.u64;\n']), F)
            s, n = cc23._file61(HEAD % 'f' + old + '}\n', {(slot, F): (V,) if R.random() < 0.7 else (V, V + 0x4000)}); assert n == 1, s
            P.append((old, s[len(HEAD % 'f'):-2], V, slot, F))
        return P

    def differ61(self, P):
        t = PRELUDE.replace('rd(u32 a) { T v; memcpy(&v, M + (a & 2047)', 'rd(u32 a) { T v; memcpy(&v, M + (a & 4095)') + '#define REX_LOAD_U32(a) __builtin_bswap32(rd<u32>(a))\n#define REX_PROMOTED_IS(a, b) ((a) == (b))\n'
        for i, (old, new, V, slot, F) in enumerate(P):
            for tag, body in (('a', old), ('b', new)):
                t += 'static void %s%d(R& z, bool t9__0) { %s\n%s\n}\n' % (tag, i, ' '.join('PPCRegister& %s = z.r[%d];' % (n, k) for k, n in enumerate(['r11', 'r10', 'r9', 'ctr', 'll_r7', 'm_r1', 'r31'])), body)
        t += 'static struct { void (*a)(R&, bool); void (*b)(R&, bool); u32 V, slot, F; } T[] = {%s};\n' % ', '.join('{a%d, b%d, 0x%Xu, %d, 0x%Xu}' % ((i, i) + p[2:]) for i, p in enumerate(P))
        t += r'''
static u64 X = 88172645463325252ull; static u64 rnd() { X ^= X << 13; X ^= X >> 7; X ^= X << 17; return X; }
static void put(u32 a, u32 v) { v = __builtin_bswap32(v); memcpy(M + (a & 4095), &v, 4); }
int main() { int bad = 0; for (auto& q : T) { bool d = false; for (int k = 0; k < 200 && !d; ++k) { for (auto& m : M) m = (u8)rnd(); put(q.V + q.slot, q.F); u32 obj = 0x40000000u + 2048 + 4 * (u32)(rnd() % 200), sp = 0x70000000u + 3072 + 16 * (u32)(rnd() % 32);
      bool none = !(rnd() & 3); put(obj, rnd() & 1 ? q.V : 0x82000000u + 4 * (u32)(rnd() % 1000)); put(sp, rnd() & 1 ? q.V : (u32)rnd()); R z; memset(&z, 0, sizeof z); for (auto& r : z.r) r.u64 = rnd(); z.r[5].u64 = sp; z.r[6].u64 = none ? 0 : obj; R y = z;
      traps = 0; q.a(z, none); int t = traps; traps = 0; q.b(y, none); d = t != traps || memcmp(&z, &y, sizeof z); } bad += d; } printf("%d\n", bad); }
'''
        return run(t)

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_class_table_side_by_side(self):
        P = self.tables(5561, 300); self.assertEqual(self.differ61(P), 0); print('300 promoted calls, none differs')
        for what, f in (('another function', lambda p: re.sub(r'\? 0x(\w+)u', lambda m: '? 0x%08Xu' % (int(m[1], 16) + 16), p[1])), ('another table', lambda p: re.sub(r'== 0x(82000\w+)u', lambda m: '== 0x%08Xu' % (int(m[1], 16) + 4), p[1])),
                        ('the null flag not asked', lambda p: p[1].replace('(!t9__0) & ', ''))):
            Q = [(p[0], f(p)) + p[2:] for p in P if f(p) != p[1]]; k = self.differ61(Q); print('%s: %d of %d places differ' % (what, k, len(Q))); self.assertGreater(k, 0, what)

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_side_by_side(self):
        P, A, B = self.stretches(5559, 700); self.assertGreater(A, 250); self.assertGreater(B, 250); self.assertEqual(differ(P), 0); print('700 stretches, %d pairs read at once, %d remainders, none differs' % (A, B))

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_faults_are_found(self):
        P, _, _ = self.stretches(5560, 300)
        for what, a, b in (('the halves changed over', '(uint32_t)(rex_n2_ >> 16)', 'rex_n2_ & 0xFFFFu'), ('the bytes changed over', '__builtin_bswap16(REX_LOAD_D_U16(', '(REX_LOAD_D_U16('), ('a divisor of 0 or 1 taken for a power of two', '(int32_t)rex_dd_ > 1 && ', ''),
                           ('2^31 taken, too, and signed', '(int32_t)rex_dd_ > 1', 'rex_dd_ != 1u'), ('any divisor taken', '&& !(rex_dd_ & (rex_dd_ - 1u))', '&& true'), ('the upper half of the number lost', 'rex_dm_ = rex_dn_ & ~', 'rex_dm_ = (uint32_t)rex_dn_ & ~'),
                           ('the shift one short', '__builtin_ctz(rex_dd_)', '(__builtin_ctz(rex_dd_) - 1)')):
            Q = [(o, n.replace(a, b)) for o, n in P if a in n]; self.assertTrue(Q, what); k = differ(Q); print('%s: %d of %d stretches differ' % (what, k, len(Q))); self.assertGreater(k, 0, what)
        calm, hard, word = cc23._CALM, cc23._HARD, cc23._word
        try:                                                                          # the rules' own looks broken
            for what in ('a store between', 'a register read or written between'):
                cc23._CALM, cc23._HARD, cc23._word = calm, hard, word
                if what == 'a store between': cc23._CALM = re.compile(calm.pattern[:-2] + r'\Z|\tBANJO_HOT_STORE[^\n]*\Z'); cc23._HARD = re.compile(r'_sub_|GUEST')
                else: cc23._word = lambda r: r'(?!x)x'
                P, _, _ = self.stretches(77, 400); k = differ(P); print('%s: %d of 400 stretches differ' % (what, k)); self.assertGreater(k, 0, what)
        finally: cc23._CALM, cc23._HARD, cc23._word = calm, hard, word


if __name__ == '__main__': unittest.main(verbosity=2)
