"""i1821_vperm_by_its_own_lvsl and i1822_lvsl_asked_at_the_loop (tools/batch9/y.py) in one function: each name is declared once and holds one value.

    python tools/tests/codegen_batch9_unaligned_names_test.py            (some seconds)

28 December 2026: both numbered their names from 0, so a function that both of them change declared `rex_uad0` and `rex_uav0` twice, and no compiler takes that
(Banjo four times, ilomilo once: a copier with a loop whose control it made itself and one that takes the control from its frame). One declaration for both would be
wrong too: a loop can hold loads of both. i1810_four_floats_at_once and i1811_neighbouring_words_copied_at_once did the same with `rex_sl0_` (ilomilo once): the class
TestLaneNames. RENUT_B9_TOOLS=<another tree's tools folder>: the rules of that tree."""
import collections
import contextlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TOOLS = os.environ.get('RENUT_B9_TOOLS') or os.path.dirname(HERE)
sys.path[:0] = [TOOLS, os.path.join(TOOLS, 'batch9')]
CLANG = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++')) if c and os.path.isfile(c)), None)
V = 'simde_mm_load_si128((simde__m128i*)%s.u8)'
PUT = '\tsimde_mm_store_si128((simde__m128i*)%s.u8, %s);\n'


def load(v, address):
    return '\tea = (%s) & ~0xF;\n' % address + PUT % (v, 'REX_BSWAP128(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(ea)))')


def lvsl(v, r):
    return '\ttemp.u32 = %s.u32;\n' % r + PUT % (v, 'simde_mm_load_si128((simde__m128i*)&VectorShiftTableL[(temp.u32 & 0xF) * 16])')


def perm(d, a, b, c):
    return PUT % (d, 'rex::ppc::simde_mm_perm_epi8_(%s, %s, %s)' % (V % a, V % b, V % c))


def store(v, r):
    return '\tea = (%s.u32) & ~0xF;\n\tsimde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), REX_BSWAP128(%s));\n' % (r, V % v)


def loop(label, body, *moved):
    return '\tctr.u64 = l_r7.u64;\n%s:\n' % label + body + ''.join('\t%s.s64 = %s.s64 + 16;\n' % (r, r) for r in moved) + '\t--ctr.u64;\n\tif (ctr.u32 != 0) goto %s;\n' % label


HEAD = 'static void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s) {\n' + ''.join('\tPPCRegister l_r%d = ctx.r%d;\n' % (k, k) for k in range(3, 8)) + \
       '\tPPCRegister temp{};\n\tPPCRegister ctr{};\n\tuint32_t ea{};\n' + ''.join('\tPPCVRegister v%d{};\n' % k for k in range(10))
# r3, r4: from; r5: to; r6: where the control of the second loop lies; r7: turns
MADE_HERE = lvsl('v0', 'l_r3') + loop('loc_82000010', load('v1', 'l_r3.u32') + load('v2', 'l_r3.u32 + 15u') + perm('v3', 'v1', 'v2', 'v0') + store('v3', 'l_r5'), 'l_r3', 'l_r5')
FROM_MEMORY = load('v0', 'l_r6.u32')
ASKED = loop('loc_82000020', load('v1', 'l_r4.u32') + load('v2', 'l_r4.u32 + 15u') + perm('v3', 'v1', 'v2', 'v0') + store('v3', 'l_r5'), 'l_r4', 'l_r5')
# (one loop with loads of both rules, all four in front of the first use)
BOTH = lvsl('v4', 'l_r3') + loop('loc_82000020', load('v1', 'l_r4.u32') + load('v2', 'l_r4.u32 + 15u') + load('v5', 'l_r3.u32') + load('v6', 'l_r3.u32 + 15u') + perm('v3', 'v1', 'v2', 'v0') +
                                 perm('v7', 'v5', 'v6', 'v4') + PUT % ('v8', 'simde_mm_xor_si128(%s, simde_mm_slli_epi32(%s, 1))' % (V % 'v3', V % 'v7')) + store('v8', 'l_r5'), 'l_r3', 'l_r4', 'l_r5')
END = '\treturn;\n}\n'
TEXTS = {'a loop of each': HEAD + MADE_HERE + FROM_MEMORY + ASKED + END, 'one loop with both': HEAD + FROM_MEMORY + BOTH + END, 'three loops': HEAD + MADE_HERE + FROM_MEMORY + BOTH + END}
RULES = ('i1821_vperm_by_its_own_lvsl', 'i1822_lvsl_asked_at_the_loop')


def after(text, rules=RULES):
    """(the text behind both rules, what they put into the header)"""
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(d + '/app/generated/hot')
        p, h = d + '/app/generated/hot/n_82000000.h', d + '/app/generated/renut_pch.h'
        for name, t in ((h, '#pragma once\n'), (p, text)):
            with open(name, 'w', encoding='utf-8', newline='') as f:
                f.write(t)
        spec = importlib.util.spec_from_file_location('b9_y', os.path.join(TOOLS, 'batch9', 'y.py'))
        m = importlib.util.module_from_spec(spec)
        m.IDEAS, m.IMAGE_PATH, m.HOT, m.EVERY = {}, None, lambda root: [p], lambda root: [p]  # (the driver's)
        spec.loader.exec_module(m)
        m.HOT = lambda root: [p]
        for rule in rules:
            with contextlib.redirect_stdout(io.StringIO()):
                (m.IDEAS.get(rule) or getattr(m, rule))(d)
        with open(p, encoding='utf-8', newline='') as f, open(h, encoding='utf-8', newline='') as g:
            return f.read(), g.read().replace('#pragma once', '')


def declared(text):
    n = collections.Counter()
    for l in text.split('\n'):
        m = re.match(r'\t\[\[maybe_unused\]\] u32 ([^;]*); simde__m128i ([^;]*);', l)
        if m:
            n.update(re.split(r', ', m[1] + ', ' + m[2]))
    return n


SHIM = r'''#define SIMDE_ENABLE_NATIVE_ALIASES
#include <cstdint>
#include <cstdio>
#include <cstring>
#include "simde/x86/sse4.1.h"
typedef uint32_t u32;
union PPCRegister { uint64_t u64; int64_t s64; uint32_t u32; int32_t s32; };
union alignas(16) PPCVRegister { uint8_t u8[16]; uint32_t u32[4]; };
struct PPCContext { PPCRegister r3, r4, r5, r6, r7; };
struct S {};
%s
namespace rex::ppc {
%s
}
using rex::ppc::VectorShiftTableL;
#define REX_RAW_ADDR(x) (base + (uint32_t)(x))
#define REX_BSWAP128(v) simde_mm_shuffle_epi8((v), simde_mm_setr_epi8(15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0))
#define REX_LOAD_UNALIGNED(ea) REX_BSWAP128(simde_mm_loadu_si128((const simde__m128i*)REX_RAW_ADDR(ea)))
'''
MAIN = r'''
int main() {
  alignas(16) static uint8_t a[4096], b[4096];
  int bad = 0;
  for (uint32_t k = 0; k < 4096; ++k) {  // every offset of both sources, the control right and wrong, 1 to 4 turns
    uint32_t x = k * 2654435761u;
    for (auto& v : a) x = x * 1664525u + 1013904223u, v = uint8_t(x >> 24);
    const uint32_t from = 512 + (k & 15), other = 1024 + (k >> 4 & 15), turns = 1 + (k >> 8 & 3), wrong = k >> 10;
    for (uint32_t i = 0; i < 16; ++i) a[256 + i] = uint8_t((other + (wrong ? wrong * 5 : 0) & 15) + i);  // (lvsl's bytes in the guest's order)
    std::memcpy(b, a, sizeof(a));
    PPCContext c{}, d{};
    c.r3.u64 = from, c.r4.u64 = other, c.r5.u64 = 2048, c.r6.u64 = 256, c.r7.u64 = turns;
    d = c;
    S s;
    was::f_sub_82000000(c, a, s);
    now::f_sub_82000000(d, b, s);
    bad += std::memcmp(a, b, sizeof(a)) != 0;
  }
  std::printf("%d of 4096 differ\n", bad);
  return bad != 0;
}
'''


def pieces():
    """the table and the shuffle of the sdk's intrinsics.h, by their text"""
    with open(ROOT + '/sdk/include/rex/ppc/intrinsics.h', encoding='utf-8') as f:
        s = f.read()
    a, b = s.index('inline uint8_t VectorShiftTableL[] = {'), s.index('inline simde__m128i simde_mm_perm_epi8_(')
    return s[a:s.index('};', a) + 2] + '\n' + s[b:s.index('\n}\n', b) + 3]


class TestUnalignedNames(unittest.TestCase):
    def test_both_rules_were_here(self):
        for name, text in TEXTS.items():
            with self.subTest(name):
                new = after(text)[0]
                self.assertIn('idea 1821', new)
                self.assertIn('RexIsLvslOf(', new)

    def test_each_name_is_declared_once(self):
        for name, text in TEXTS.items():
            with self.subTest(name):
                n = declared(after(text)[0])
                self.assertTrue(n)
                self.assertEqual({k: v for k, v in n.items() if v > 1}, {})

    @unittest.skipUnless(CLANG, 'no clang++')
    def test_the_same_bytes(self):
        for name, text in TEXTS.items():
            new, macros = after(text)
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                with open(d + '/t.cpp', 'w', encoding='utf-8') as f:
                    f.write(SHIM % ('', pieces()) + macros + '\nnamespace was {\n%s}\nnamespace now {\n%s}\n' % (text, new) + MAIN)
                p = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-msse4.1', '-fno-strict-aliasing', '-static', '-I' + ROOT + '/sdk/thirdparty/simde', d + '/t.cpp', '-o', d + '/t.exe'],
                                   capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr[:1500])
                p = subprocess.run([d + '/t.exe'], capture_output=True, text=True)
                self.assertEqual((p.returncode, p.stdout), (0, '0 of 4096 differ\n'))


LANES = ('i1810_four_floats_at_once', 'i1811_neighbouring_words_copied_at_once')
LHEAD = 'static void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s) {\n' + ''.join('\tPPCRegister l_r%d = ctx.r%d;\n' % (k, k) for k in range(3, 12)) + \
        ''.join('\tPPCRegister f%d{};\n' % k for k in range(10))
FACTOR = '\tf9.f64 = double(REX_LOAD_D_F32(l_r6.u32, 0));\n'


def lanes(first, last, at):
    """four singles times one, l_r3 to l_r5: (their loads, the products and their stores)"""
    return ''.join('\tf%d.f64 = double(REX_LOAD_D_F32(l_r3.u32, %d));\n' % (first + k, at + 4 * k) for k in range(4)), \
        ''.join('\tf%d.f64 = REX_FMULS(f%d.f64, f9.f64);\n\tBANJO_HOT_STORE_D_F32BE(l_r5.u32, %d, f%d.f64);\n' % (last + k, first + k, at + 4 * k, last + k) for k in range(4))


def words(at):
    """four words copied, l_r4 to l_r5: (their loads, their stores)"""
    return ''.join('\tl_r%d.u64 = REX_LOAD_D_U32(l_r4.u32, %d);\n' % (8 + k, at + 4 * k) for k in range(4)), ''.join('\tBANJO_HOT_STORE_D_U32(l_r5.u32, %d, l_r%d.u32);\n' % (at + 4 * k, 8 + k) for k in range(4))


F, W, G = lanes(1, 5, 0), words(16), lanes(1, 5, 32)
BEHIND, WITHIN = F[0] + F[1] + W[0] + W[1], F[0] + W[0] + F[1] + W[1]   # (WITHIN: the words are read between the floats' loads and stores, so the two names live at once)
LTEXTS = {'one behind the other': LHEAD + FACTOR + BEHIND + END, 'one within the other': LHEAD + FACTOR + WITHIN + END, 'two and one': LHEAD + FACTOR + WITHIN + G[0] + G[1] + END}
LSHIM = r'''#define SIMDE_ENABLE_NATIVE_ALIASES
#include <cstdint>
#include <cstdio>
#include <cstring>
#include "simde/arm/neon.h"
typedef uint32_t u32;
union PPCRegister { uint64_t u64; int64_t s64; uint32_t u32; int32_t s32; double f64; };
struct PPCContext { PPCRegister r3, r4, r5, r6, r7, r8, r9, r10, r11; };
struct S { bool Note(uint32_t, uint32_t) { return true; } };
#define REX_ADDR_D(r, d) (base + (uint32_t)(r) + (uint32_t)(d))
#define REX_RAW_ADDR(x) (base + (uint32_t)(x))
static uint32_t Word(const uint8_t* p) { uint32_t v; std::memcpy(&v, p, 4); return __builtin_bswap32(v); }
static float Single(const uint8_t* p) { const uint32_t v = Word(p); float f; std::memcpy(&f, &v, 4); return f; }
static void Put(uint8_t* p, uint32_t v) { v = __builtin_bswap32(v); std::memcpy(p, &v, 4); }
static void PutSingle(uint8_t* p, double d) { const float f = float(d); uint32_t v; std::memcpy(&v, &f, 4); Put(p, v); }
#define REX_LOAD_D_U32(r, d) Word(REX_ADDR_D(r, d))
#define REX_LOAD_D_F32(r, d) Single(REX_ADDR_D(r, d))
#define BANJO_HOT_STORE_D_U32(r, d, v) Put(REX_ADDR_D(r, d), (v))
#define BANJO_HOT_STORE_D_F32BE(r, d, v) PutSingle(REX_ADDR_D(r, d), (v))
#define REX_FMULS(a, b) double(float(a) * float(b))
'''
LMAIN = r'''
int main() {
  static uint8_t a[4096], b[4096];
  int bad = 0;
  uint32_t x = 1;
  for (uint32_t k = 0; k < 4096; ++k) {
    for (uint32_t i = 0; i < sizeof(a); i += 4) x = x * 1664525u + 1013904223u, Put(a + i, (x & 0x807FFFFFu) | (100u + (x >> 24 & 31)) << 23);  // (plain numbers)
    std::memcpy(b, a, sizeof(a));
    PPCContext c{};
    c.r3.u64 = 256, c.r4.u64 = 1024, c.r5.u64 = 2048, c.r6.u64 = 3072 + 4 * (k & 63);
    PPCContext d = c;
    S s;
    was::f_sub_82000000(c, a, s);
    now::f_sub_82000000(d, b, s);
    bad += std::memcmp(a, b, sizeof(a)) != 0;
  }
  std::printf("%d of 4096 differ\n", bad);
  return bad != 0;
}
'''


class TestLaneNames(unittest.TestCase):
    def test_both_rules_were_here(self):
        for name, text in LTEXTS.items():
            with self.subTest(name):
                new = after(text, LANES)[0]
                self.assertIn('REX_SL4_LOAD(', new)
                self.assertIn('vld1q_u8(', new)

    def test_each_name_is_declared_once(self):
        for name, text in LTEXTS.items():
            with self.subTest(name):
                n = collections.Counter(re.findall(r'\b(?:float|float32x\d_t) (rex_sl\d+_);', after(text, LANES)[0]))
                self.assertGreaterEqual(len(n), 3)
                self.assertEqual({k: v for k, v in n.items() if v > 1}, {})

    @unittest.skipUnless(CLANG, 'no clang++')
    def test_the_same_bytes(self):
        for name, text in LTEXTS.items():
            new, macros = after(text, LANES)
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                with open(d + '/t.cpp', 'w', encoding='utf-8') as f:
                    f.write(LSHIM + macros.replace('defined(__aarch64__)', '1') + '\nnamespace was {\n%s}\nnamespace now {\n%s}\n' % (text, new) + LMAIN)
                p = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-msse4.1', '-ffp-contract=off', '-fno-strict-aliasing', '-static', '-I' + ROOT + '/sdk/thirdparty/simde', d + '/t.cpp', '-o',
                                    d + '/t.exe'], capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr[:1500])
                p = subprocess.run([d + '/t.exe'], capture_output=True, text=True)
                self.assertEqual((p.returncode, p.stdout), (0, '0 of 4096 differ\n'))


if __name__ == '__main__':
    unittest.main(verbosity=2, warnings='ignore')
