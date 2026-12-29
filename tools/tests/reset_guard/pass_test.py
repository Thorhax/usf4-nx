"""The generator pass (reset_guard.py) on loops with different ways back: each function is compiled as the pass leaves it and as it was, both run on the same
random memory and registers, and everything must be the same after. Also: the loops it must leave alone are left alone; twice is once; --restore gives the text back."""
import os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); UP = os.path.dirname(HERE)
# Beside the prototype (tests/), or in the base (tools/tests/reset_guard/): where the sources are.
SRC, TOOLS = (UP, UP) if os.path.isfile(UP + '/reset_guard.cpp') else (os.path.join(HERE, '..', '..', '..', 'app', 'src', 'cpu'), os.path.join(HERE, '..', '..'))
CXX = os.environ.get('CXX', 'C:/devkitPro/msys2/clang64/bin/clang++.exe')
OUT = os.environ.get('RESET_GUARD_OUT', UP + '/out' if SRC == UP else os.path.join(tempfile.gettempdir(), 'reset_guard'))
def source(f):
    d = HERE if f in ('host.h', 'one.cpp', 'two.cpp') else SRC
    return open(d + '/' + f, encoding='utf-8').read().replace('"cpu/reset_guard.h"', '"reset_guard.h"')
TOOL = TOOLS + '/reset_guard.py'
STORE = '''	if (__builtin_expect((%s) != 0, 0)) {
%s
		REX_CARD((u32)(%s.u32) + (u32)(%d));
%s	}'''
def cells(p, cs, keeps):
    t = ' | '.join('REX_CHANGED_D_U%d(%s.u32, %d, %s.u%d)' % (w, p, d, v, w) for w, d, v in cs)
    s = '\n'.join('\t\tif (REX_SILENT_D_U%d(%s.u32, %d, %s.u%d)) BANJO_HOT_STORE_D_U%d(%s.u32, %d, %s.u%d);\n\t\tif (s.Stopped()) return;' % (w, p, d, v, w, w, p, d, v, w) for w, d, v in cs)
    return STORE % (t, s, p, cs[0][1], ''.join('\t\t%s = %s;\n' % k for k in keeps))
K = [('rex_keep_0', 'REX_LOAD_D_U32(r31.u32, 16)'), ('rex_keep_1', 'REX_LOAD_D_U32(r31.u32, 12)')]
def fn(name, keeps, body, back, taken):
    return name, '\n'.join(['template <class S>', '[[gnu::always_inline]] static inline void f_%s(uint8_t* base, S& s, REGS) {' % name, '\t{  // game-code idea 272: the list and its count stay'] +
        ['\tu32 %s = %s;' % k for k in keeps] + ['loc_82000000:', '\ts.Hit(1);', '\tREX_LOOP_BARRIER_W();'] + body + ['\tif (%s) goto loc_82000000;' % back, '\t}', '}', '']), taken
Z = [(8, 40, 'r30'), (32, 48, 'r30')]
F = [
 fn('up', K, ['\tr9.u64 = rex_keep_0;', '\tr10.s64 = r10.s64 + 1;', '\tr9.u64 = REX_LOAD_U32(r9.u32 + r11.u32);', '\tr11.s64 = r11.s64 + 4;', cells('r9', Z, K), '\tr9.u64 = rex_keep_1;', '\tcr6.compare<int32_t>(r10.s32, r9.s32, xer);'], 'cr6.lt', 1),
 fn('count', K[:1], ['\tr8.u64 = REX_LOAD_U32(r11.u32 + rex_keep_0);'.replace('rex_keep_0', 'r7.u32'), '\tr11.s64 = r11.s64 + 4;', cells('r8', [(16, 2, 'r29')], K[:1]), '\t--ctr.u64;'], 'ctr.u32 != 0', 1),
 fn('down', [], ['\tr8.u64 = REX_LOAD_D_U32(r7.u32, 0);', '\tr7.s64 = r7.s64 + 4;', cells('r8', [(64, 8, 'r29')], []), '\tr6.s64 = r6.s64 + -1;', '\tcr6.compare<uint32_t>(r6.u32, 0, xer);'], '!cr6.eq', 1),
 fn('end', [], ['\tr8.u64 = REX_LOAD_D_U32(r7.u32, 0);', '\tr8.s64 = r8.s64 + 8;', '\tr7.s64 = r7.s64 + 4;', cells('r8', [(32, -4, 'r29'), (8, 1, 'r30')], []), '\tcr6.compare<uint32_t>(r7.u32, r5.u32, xer);'], 'cr6.lt', 1),
 fn('early', K, ['\tr9.u64 = rex_keep_0;', '\tcr6.compare<int32_t>(r10.s32, r4.s32, xer);', '\tr10.s64 = r10.s64 + 1;', '\tr9.u64 = REX_LOAD_U32(r9.u32 + r11.u32);', '\tr11.s64 = r11.s64 + 4;', cells('r9', Z, K)], 'cr6.lt', 1),
 fn('changing', K, ['\tr9.u64 = rex_keep_0;', '\tr10.s64 = r10.s64 + 1;', '\tr9.u64 = REX_LOAD_U32(r9.u32 + r11.u32);', '\tr11.s64 = r11.s64 + 4;', cells('r9', [(32, 48, 'r10')], K), '\tr9.u64 = rex_keep_1;', '\tcr6.compare<int32_t>(r10.s32, r9.s32, xer);'], 'cr6.lt', 0),
 fn('stride8', [], ['\tr8.u64 = REX_LOAD_D_U32(r7.u32, 0);', '\tr7.s64 = r7.s64 + 8;', cells('r8', Z, []), '\tr6.s64 = r6.s64 + -1;', '\tcr6.compare<uint32_t>(r6.u32, 0, xer);'], '!cr6.eq', 0),
 fn('chain', [], [cells('r8', Z, []), '\tr8.u64 = REX_LOAD_D_U32(r8.u32, 0);', '\tr6.s64 = r6.s64 + -1;', '\tcr6.compare<uint32_t>(r6.u32, 0, xer);'], '!cr6.eq', 0),
 fn('left', [], ['\tr5.s64 = r4.s64 + 1;', '\tr4.u64 = r3.u64;', '\tr3.u64 = r5.u64;', '\tr8.u64 = REX_LOAD_D_U32(r7.u32, 0);', '\tr7.s64 = r7.s64 + 4;', cells('r8', Z, []), '\tr6.s64 = r6.s64 + -1;', '\tcr6.compare<uint32_t>(r6.u32, 0, xer);'], '!cr6.eq', 0),
]
HEAD = '#pragma once\n'
CPP = r'''
#include "host.h"
#include <bit>
#include <random>
#include <type_traits>
using u8 = uint8_t; using u16 = uint16_t; using u32 = uint32_t; using u64 = uint64_t;
namespace banjo::renut_gpu { int g_ab_off_plain = 0; }
#include "reset_guard.cpp"
struct Reg { union { u64 u64_; }; };
struct R { union { uint64_t u64; int64_t s64; uint32_t u32; int32_t s32; uint16_t u16; uint8_t u8; }; };
struct CR { bool lt, gt, eq; template <class T> void compare(T a, T b, int) { lt = a < b, gt = a > b, eq = a == b; } };
#define REGS R& r3, R& r4, R& r5, R& r6, R& r7, R& r8, R& r9, R& r10, R& r11, R& r29, R& r30, R& r31, R& ctr, CR& cr6, int xer
template <class T> static T L(uint8_t* base, u32 ea) { T v; std::memcpy(&v, base + RgHost(ea), sizeof v); if constexpr (sizeof v == 1) return v; else return std::byteswap(v); }
template <class T> static void S_(uint8_t* base, u32 ea, T v) { if constexpr (sizeof v > 1) v = std::byteswap(v); std::memcpy(base + RgHost(ea), &v, sizeof v); }
#define REX_LOAD_U32(ea) L<u32>(base, ea)
#define REX_LOAD_D_U32(r, d) L<u32>(base, (r) + u32(d))
#define SIL(T, r, d, v) (L<T>(base, (r) + u32(d)) != T(v))
#define REX_CHANGED_D_U8(r, d, v) SIL(u8, r, d, v)
#define REX_CHANGED_D_U16(r, d, v) SIL(u16, r, d, v)
#define REX_CHANGED_D_U32(r, d, v) SIL(u32, r, d, v)
#define REX_CHANGED_D_U64(r, d, v) SIL(u64, r, d, v)
#define REX_SILENT_D_U8 REX_CHANGED_D_U8
#define REX_SILENT_D_U16 REX_CHANGED_D_U16
#define REX_SILENT_D_U32 REX_CHANGED_D_U32
#define REX_SILENT_D_U64 REX_CHANGED_D_U64
#define BANJO_HOT_STORE_D_U8(r, d, v) S_<u8>(base, (r) + u32(d), v)
#define BANJO_HOT_STORE_D_U16(r, d, v) S_<u16>(base, (r) + u32(d), v)
#define BANJO_HOT_STORE_D_U32(r, d, v) S_<u32>(base, (r) + u32(d), v)
#define BANJO_HOT_STORE_D_U64(r, d, v) S_<u64>(base, (r) + u32(d), v)
#define REX_CARD(ea) ((void)(base[(u32)(ea) >> 12] ? base[(u32)(ea) >> 12] = 0 : 0))
#define REX_LOOP_BARRIER_W() asm volatile("" ::: "memory")
namespace banjo::hot { struct Fast { void Hit(int) {} bool Stopped() { return false; } }; struct Counting : Fast { long hits = 0; void Hit(int) { ++hits; } }; }
#include "hot/n_test.h"
static std::mt19937_64 rng(7);
int main() {
  using namespace rex::reset_guard;
  g_on = true, g_settle = 0;
  u8 *M = (u8*)std::malloc(kAll), *N = (u8*)std::malloc(kAll);
  int bad = 0;
  const auto One = [&](const char* name, auto run) {
    for (int c = 0; c < 60 && !bad; ++c) {
      std::memset(M, 0, kAll);
      const u32 n = 1 + u32(rng() % (c % 3 ? 400 : 80)), first = u32(rng() % 3), list = c & 1 ? 0xA0300000u : 0x40002000u, o0 = 0xA0010000u + u32(rng() % 512) * 8;
      const u64 v = c % 5 == 4 ? rng() : 0;
      R r[14] = {};
      for (R& q : r) q.u64 = rng();
      for (u32 i = 0; i < 2 * n + 8; ++i) S_<u32>(M, list + 4 * i, o0 + i * 112), S_<u32>(M, o0 + i * 112, o0 + i * 112 + 112);
      S_<u32>(M, 0x40000010u, list), S_<u32>(M, 0x4000000Cu, n + first);
      for (int turn = 0; turn < 12; ++turn) {
        for (int k = 0; k < 3; ++k) { const u32 ea = o0 + u32(rng() % n) * 112 + 4 + u32(rng() % 52); M[RgHost(ea)] = u8(rng()); if (M[ea >> 12]) M[ea >> 12] = 0; }
        // r3..r6, r7..r11, r29..r31, ctr
        r[3].u64 = n, r[4].u64 = list, r[8].u64 = u64(int64_t(int32_t(first))), r[10].u64 = v, r[9].u64 = name[0] == 'u' ? 0 : 0;
        r[7].u64 = 0; r[11].u64 = 0x40000000u; r[12].u64 = n; r[2].u64 = list + 4 * n; r[1].u64 = name[0] == 'e' && name[1] == 'a' ? first + n - 1 : r[1].u64; r[13].u64 = v;
        if (name[0] == 'l') r[1].u64 = rng(), r[0].u64 = rng();
        if (name[0] == 'c' && name[1] == 'h' && name[2] == 'a' && name[3] == 'i') r[5].u64 = o0;
        std::memcpy(N, M, kAll);
        R q[14]; std::memcpy(q, r, sizeof r);
        CR a{}, b{};
        ::banjo::hot::Fast f; ::banjo::hot::Counting g;
        run(M, f, r, a), run(N, g, q, b);
        if (std::memcmp(M + 0x100000, N + 0x100000, kAll - 0x100000) || std::memcmp(q, r, sizeof r) || a.lt != b.lt || a.eq != b.eq || a.gt != b.gt) { std::printf("%s: case %d turn %d (n %u) differs\n", name, c, turn, n); ++bad; break; }
      }
    }
  };
#define RUN(f) One(#f, [](uint8_t* m, auto& s, R* r, CR& c) { f_##f(m, s, r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[8], r[9], r[10], r[13], r[11], r[12], c, 0); });
  RUNS
  auto& s = site<0x82000000u>;
  std::printf("%s: guard runs %llu, looked at %.1f %%\n", bad ? "FAILED" : "ok", (unsigned long long)s.runs, 100.0 * double(s.looked) / double(s.objects + !s.objects));
  return bad || s.runs < 1000;
}
'''
def main():
    d = OUT + '/pass'; os.makedirs(d + '/gen/hot', exist_ok=True)
    for f in ('host.h', 'reset_guard.h', 'reset_guard.cpp'): open(d + '/' + f, 'w', encoding='utf-8').write(source(f))
    h = d + '/gen/hot/n_test.h'; failed = 0
    text = HEAD + '\n'.join(f[1] for f in F); open(h, 'w', encoding='utf-8', newline='').write(text)
    env = dict(os.environ); env.pop('RENUT_RESET_GUARD', None)
    run = lambda *a: subprocess.run([sys.executable, TOOL, '--gen', d + '/gen', *a], capture_output=True, text=True, env=env).stdout
    print(run().strip()); new = open(h, encoding='utf-8').read()
    for name, _, taken in F:
        i = new.index('void f_%s(' % name); j = new.index('\n}\n', i)
        if ('reset_guard::Run' in new[i:j]) != bool(taken): print('FAILED: %s should %sbe taken' % (name, '' if taken else 'not ')); failed = 1
    run(); failed |= open(h, encoding='utf-8').read() != new
    run('--restore'); failed |= open(h, encoding='utf-8').read() != text
    print('twice and back:', 'FAILED' if failed else 'ok')
    # every loop in its own list of plans is not needed: they share the site, and its lists differ by loop only in values
    open(h, 'w', encoding='utf-8', newline='').write(new.replace('#include "cpu/reset_guard.h"', ''))
    open(d + '/pass.cpp', 'w', encoding='utf-8').write(re.sub(r'^  RUNS$', '\n'.join('  RUN(%s)' % f[0] for f in F), CPP, flags=re.M))
    c = subprocess.run([CXX, '-std=c++23', '-O2', '-static', '-w', '-DRENUT_RESET_GUARD', '-I' + d + '/gen', '-I' + os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'app', 'src'), '-o', d + '/pass.exe', d + '/pass.cpp'], capture_output=True, text=True)
    if c.returncode: print(c.stderr[:3000]); return 1
    r = subprocess.run([d + '/pass.exe'], capture_output=True, text=True, timeout=100); print(r.stdout.strip()); return failed or r.returncode
if __name__ == '__main__': sys.exit(main())
