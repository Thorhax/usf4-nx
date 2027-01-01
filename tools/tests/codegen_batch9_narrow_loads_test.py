#!/usr/bin/env python3
"""codegen_batch9_narrow_loads_test.py: idea 5570 (bytes and halfwords inside eight bytes of one object are read at once), module cc24 (tools/batch9): text cases; made-up stretches side by side (registers, memory, and that
no byte is read outside of the span the old loads touch); planted faults."""
import os, random, shutil, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.environ.get('RENUT_TOOLS') or os.path.join(HERE, '..'); sys.path[:0] = [os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9'), TOOLS]
import cc24
CLANG = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
new = lambda t, m=cc24: m._file70(t)
HEAD = '[[gnu::always_inline]] static inline void f_sub_82000000(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s) {\n'
one = lambda b: HEAD + b + '}\n'
def ld(d, z, b, o, form=0):
    r = ('REX_RQ(%s)', 'REX_RQZ(%s)', '%s.u32', 'REX_RQN(%s, 0)')[form % 4] % b; x = 'REX_LOAD_I_U%d(%s)' % (z, r) if o == 0 and form % 4 == 0 and form & 4 else 'REX_LOAD_D_U%d(%s, %d)' % (z, r, o)
    if z == 16 and form & 8: x = 'REX_Q16(%s)' % x
    return '\t%s.u64 = %s;\n' % (d, 'REX_VALUE_LOAD(%s)' % x if form & 16 else x)

class TestNarrowLoads(unittest.TestCase):
    def test_taken(self):
        t, n, k = new(one(ld('l_r3', 16, 'r11', 0) + '\tl_r5.u64 = l_r3.u64 + 1;\n' + ld('l_r4', 8, 'r11', 7) + '\tl_r6.u64 = l_r4.u64;\n')); self.assertEqual((n, k), (1, 1)); self.assertIn('rex_nw_ = REX_LOAD_D_U64(REX_RQ(r11), 0); l_r3.u64 = (uint32_t)(uint16_t)(rex_nw_ >> 48); l_r4.u64 = (uint32_t)(uint8_t)(rex_nw_);', t)
        t, n, k = new(one(ld('l_r3', 16, 'r11', -2, 3) + ld('l_r4', 8, 'r11', 7) + ld('l_r5', 16, 'r11', 0))); self.assertEqual((n, k), (2, 1) if n == 2 else (1, 1)); self.assertIn('REX_LOAD_D_U32(REX_RQ(r11), -2)', t)
        t, n, k = new(one(''.join(ld('l_r%d' % (3 + i), 8, 'r11', 3 - i) for i in range(4)))); self.assertEqual((n, k), (1, 3)); self.assertIn('__builtin_bswap32(REX_LOAD_D_U32(REX_RQ(r11), 0)); l_r3.u64 = (uint32_t)(uint8_t)(rex_nw_ >> 24);', t)

    def test_left_alone(self):
        a, b = ld('l_r3', 16, 'r11', 0), ld('l_r4', 8, 'r11', 7)
        for x in (a + ld('l_r4', 8, 'r11', 8), a + ld('l_r4', 8, 'r11', 2), a + '\tr11.u64 = r11.u64 + 1;\n' + b, a + '\tl_r5.u64 = l_r4.u64;\n' + b, a + '\tBANJO_HOT_STORE_D_U8(REX_RQ(r30), 0, l_r3.u8);\n' + b, a + 'loc_82000010:\n' + b, a + '\tREX_LOOP_BARRIER();\n' + b,
                  a + '\tif (cr6.eq) goto loc_82000010;\n' + b, ld('r11', 16, 'r11', 0) + b, a + ld('l_r3', 8, 'r11', 7), ld('l_r3', 16, 'l_r1', 0) + ld('l_r4', 8, 'l_r1', 7), ld('l_r3', 8, 'r11', 0) + ld('l_r4', 8, 'r11', 1), a + '\tl_r3.u64 = 5;\n\tl_r4.u64 = 7;\n' + b, a + '\tl_r5.u64 = ctx.r4.u64;\n' + b, a.replace('r11', 'l_r11') + '\tctx.r11.u64 = 5;\n' + b.replace('r11', 'l_r11'),      # (l_r4 may be the context's own word)
                 
                  '\tBANJO_HOT_STORE_D_U8(REX_RQ(r11), 3, l_r9.u8);\n' + a + b, a + '\t{ f_sub_82000100(ctx, base, s); }\n' + b, a.replace('REX_LOAD_', 'REX_LOADV_') + b):
            self.assertEqual(new(one(x)), (one(x), 0, 0), x)
        self.assertEqual(new(one(a + b).replace('f_sub', 'o_sub'))[1], 0)

    def copy(self, R):
        T = []; D = ['l_r%d' % i for i in range(3, 10)]; B = ['r11', 'r10', 'l_r3']
        for _ in range(R.randrange(3, 14)):
            x = R.random(); b = R.choice(B[:2] if R.random() < 0.8 else B); z = R.choice((8, 16, 8, 16, 32))
            if x < 0.7: T.append(ld(R.choice(D + B[:1] * (R.random() < 0.2)), z, b, R.choice((0, 1, 2, 3, 4, 5, 6, 7, -1, -2, 8)), R.randrange(32)))
            elif x < 0.8: a = R.choice(D); T.append('\t%s.u64 = %s.u64 * 3 + %s.u64;\n' % (a, R.choice(D), a))
            elif x < 0.85: T.append('\t%s.s64 = %s.s64 + %d;\n' % (b, b, R.choice((1, 2, -4))))
            elif x < 0.92: T.append('\tBANJO_HOT_STORE_D_U%d(REX_RQ(%s), %d, %s.u%d);\n' % (z, R.choice(B), R.randrange(-2, 9), R.choice(D), z))
            else: T.append('\tREX_SAY(%s);\n' % R.choice(D))
        T += ['\tREX_SAY(%s);\n' % r for r in D + B[:2]]
        return HEAD + '\tPPCRegister r11 = ctx.r11, r10 = ctx.r10, l_r3 = ctx.r3, l_r4 = ctx.r4, l_r5 = ctx.r5, l_r6 = ctx.r6, l_r7 = ctx.r7, l_r8 = ctx.r8, l_r9 = ctx.r9;\n' + ''.join(T) + '}\n'

    def differ(self, seed, count, m=cc24):
        R = random.Random(seed); T = []; n = k = 0
        while len(T) < count:
            old = self.copy(R); t, a, b = new(old, m); n += a; k += b
            if a: T.append((old, t))
        t = SHIM + ''.join('namespace a%d {\ntemplate <class S> %s}\nnamespace b%d {\ntemplate <class S> %s}\n' % (i, o.replace('[[gnu::always_inline]] ', ''), i, w.replace('[[gnu::always_inline]] ', '')) for i, (o, w) in enumerate(T)) + \
            'static void (*F[][2])(PPCContext&, uint8_t*, Fast&) = {%s};\n' % ', '.join('{a%d::f_sub_82000000<Fast>, b%d::f_sub_82000000<Fast>}' % (i, i) for i in range(len(T))) + MAIN
        d = tempfile.mkdtemp(prefix='b9t_')
        try:
            with open(d + '/t.cpp', 'w') as f: f.write(t)
            p = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-fno-strict-aliasing', '-static', '-D__restrict=', d + '/t.cpp', '-o', d + '/t.exe'], capture_output=True, text=True); self.assertEqual(p.returncode, 0, p.stderr[:3000])
            return int(subprocess.run([d + '/t.exe'], capture_output=True, text=True, check=True, timeout=300).stdout), n, k
        finally: shutil.rmtree(d, ignore_errors=True)

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_side_by_side(self):
        bad, n, k = self.differ(5570, 400); print('400 stretches, %d windows, %d loads less; %d differ' % (n, k, bad)); self.assertEqual(bad, 0); self.assertGreater(k, 500)

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_faults_are_found(self):
        with open(cc24.__file__, encoding='utf-8') as f: code = f.read()
        for what, a, b in (('a byte behind the last one', "        if lo + size > hi and lo == min(p[0] for p in W): continue", "        if 0: continue"), ('the wrong end first', "sh = 8 * (d - lo) if low else", "sh = 8 * (lo + size - d - z) if low else"),
                           ('the base stepped between', "            if x and _same(x[1], (b0,)): break\n        P = [", "        P = ["), ('a store between', "_HARD70 = re.compile(r'STORE|", "_HARD70 = re.compile(r'"), ('the register read before', "q['d'], used | wrote | {b0})", "q['d'], wrote | {b0})"),
                           ('two loads into one register', "q['d'], used | wrote | {b0})", "q['d'], used | {b0})"), ('the load into its own base', "q['d'], used | wrote | {b0})", "q['d'], used | wrote)")):
            self.assertEqual(code.count(a), 1, what); c = code.replace(a, b)
            if what == 'a store between': c = c.replace("ea = [^;{}]*;)?\\Z' % _R)\n_HARD70", "ea = [^;{}]*;|BANJO_HOT_STORE[^;]*;)?\\Z' % _R)\n_HARD70"); self.assertNotEqual(c, code.replace(a, b))
            m = type(sys)('cc24_fault'); m.__file__ = cc24.__file__; exec(compile(c, 'cc24', 'exec'), m.__dict__); bad = next((x for x in (self.differ(q, 200, m)[0] for q in (71, 72, 73, 74, 75, 76)) if x), 0); print('%s: %d of 200 stretches differ' % (what, bad)); self.assertGreater(bad, 0, what)
        for q in (71, 72, 73): self.assertEqual(self.differ(q, 200)[0], 0)      # (the same stretches without a fault)

SHIM = r'''#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64;
union PPCRegister { ::u64 u64; int64_t s64; uint32_t u32; int32_t s32; uint16_t u16; uint8_t u8; };
struct PPCContext { PPCRegister r3, r4, r5, r6, r7, r8, r9, r10, r11; };
static std::vector<u64> said; static bool touched[0x1000]; struct Fast {};
#define REX_CTX_NAME ctx
#define REX_RQ(r) ((r).u32)
#define REX_RQZ(r) ((r).u32)
#define REX_RQN(r, k) ((r).u32)
template <class T> static inline T sw(T v) { if constexpr (sizeof(T) == 8) return __builtin_bswap64(v); else if constexpr (sizeof(T) == 4) return __builtin_bswap32(v); else if constexpr (sizeof(T) == 2) return __builtin_bswap16(v); else return v; }
template <class T> static T ld(uint8_t* base, u32 a) { T v; for (u32 i = 0; i < sizeof v; ++i) touched[(a + i) & 0xFFF] = true, ((uint8_t*)&v)[i] = base[(a + i) & 0xFFF]; return sw(v); }
template <class T> static void st(uint8_t* base, u32 a, T v) { v = sw(v); for (u32 i = 0; i < sizeof v; ++i) base[(a + i) & 0xFFF] = ((uint8_t*)&v)[i]; }
#define REX_LOAD_D_U8(q, d) ld<uint8_t>(base, (q) + (d))
#define REX_LOAD_D_U16(q, d) ld<uint16_t>(base, (q) + (d))
#define REX_LOAD_D_U32(q, d) ld<uint32_t>(base, (q) + (d))
#define REX_LOAD_D_U64(q, d) ld<uint64_t>(base, (q) + (d))
#define REX_LOAD_I_U8(q) REX_LOAD_D_U8(q, 0)
#define REX_LOAD_I_U16(q) REX_LOAD_D_U16(q, 0)
#define REX_LOAD_I_U32(q) REX_LOAD_D_U32(q, 0)
#define BANJO_HOT_STORE_D_U8(q, d, v) st<uint8_t>(base, (q) + (d), (uint8_t)(v))
#define BANJO_HOT_STORE_D_U16(q, d, v) st<uint16_t>(base, (q) + (d), (uint16_t)(v))
#define BANJO_HOT_STORE_D_U32(q, d, v) st<uint32_t>(base, (q) + (d), (uint32_t)(v))
#define REX_VALUE_LOAD(v) ((uint64_t)(uint32_t)(v))
#define REX_Q16(v) ((uint64_t)(uint16_t)(v))
#define REX_SAY(r) said.push_back((r).u64)
'''
# (a byte may be read that lies between two of the old loads' bytes at most six bytes apart, none in front of the first or behind the last)
MAIN = r'''
int main() { u64 X = 88172645463325252ull; auto rnd = [&] { X ^= X << 13; X ^= X >> 7; X ^= X << 17; return X; }; int bad = 0; static uint8_t mem[2][0x1010], start[0x1010]; Fast s;
  for (auto& f : F) { bool d = false; for (int k = 0; k < 200 && !d; ++k) { for (auto& b : start) b = (uint8_t)(rnd() >> 24); PPCContext c{}; for (auto r : {&PPCContext::r3, &PPCContext::r4, &PPCContext::r5, &PPCContext::r6, &PPCContext::r7, &PPCContext::r8, &PPCContext::r9}) (c.*r).u64 = rnd();
      c.r11.u64 = 0x100 + (rnd() & 0x3FF); c.r10.u64 = c.r11.u64 + (rnd() & 1 ? 0x400 : rnd() & 15); c.r3.u64 = 0x100 + (rnd() & 0xFF); std::vector<u64> v[2]; bool t[2][0x1000];
      for (int w = 0; w < 2; ++w) { said.clear(); memset(touched, 0, sizeof touched); memcpy(mem[w], start, sizeof start); PPCContext e = c; f[w](e, mem[w], s); v[w] = said; memcpy(t[w], touched, sizeof touched); }
      d = v[0] != v[1] || memcmp(mem[0], mem[1], sizeof start);
      for (int a = 8; a < 0xFF8 && !d; ++a) if (t[1][a] && !t[0][a]) { bool l = false, r = false; for (int i = 1; i < 8; ++i) { l |= t[0][a - i]; r |= t[0][a + i]; } d = !l || !r; } }
    bad += d; }
  printf("%d", bad); }
'''

if __name__ == '__main__': unittest.main(verbosity=2)
