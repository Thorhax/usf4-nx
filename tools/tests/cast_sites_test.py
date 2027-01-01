#!/usr/bin/env python3
"""cast_sites_test.py: port 1863 (tools/cast_sites.py, app/src/cpu/cast_sites.h).
1. The step on a small tree of its own: which calls it takes, which it leaves (a constant another way may change, one that is no type, one that may throw), twice the same.
2. The header and its cold half, compiled: 200,000 casts of random objects of random classes at random places against a walk written from the library's rules, on several
   threads, with an A/B's halves in between; a class with virtual bases, an object under construction, a class outside the read-only part: never kept.
3. The self-check's count finds a wrong answer that is put in."""
import os, shutil, struct, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(HERE); BASE = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import cast_sites as C  # noqa: E402

CXX = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)

CAST = '''DEFINE_REX_FUNC(sub_82001000) {
\tREX_FUNC_PROLOGUE();
\t// cmplwi cr6,r3,0
\t// lwz r11,0(r3)
\tr11.u64 = REX_LOAD_D_U32(ctx.r3.u32, 0);
\t// lwz r11,-4(r11)
\t// lwz r10,8(r11)
\t// lwz r8,4(r11)
\t// beq 0x82001080
loc_82001080:
\t// lwz r10,16(r11)
\t// lwz r10,4(r10)
\t// clrlwi. r8,r10,31
\t// bl 0x82002000
}
'''
CALL = '\t{ if (s.Open()) return; ctx.r1 = l_r1; ctx.r4 = l_r4; ctx.r5 = l_r5; ctx.r6 = l_r6; ctx.r7 = l_r7; REX_CARD_FLUSH(); sub_82001000(ctx, base); REX_FORGET(); l_r3 = ctx.r3; }'
FULL = '\tr11.s64 = -2113929216;\n\tl_r7.s64 = 0;\n\tl_r6.s64 = r11.s64 + 256;\n\tl_r4.s64 = 0;\n\tl_r5.s64 = r11.s64 + 512;\n'


class Step(unittest.TestCase):
    image = bytearray(4096)
    image[256 + 8:256 + 12] = b'.?AV'; image[512 + 8:512 + 12] = b'.?AU'

    def edit(self, body):
        return C.edit('\n'.join(['namespace x {', 'loc_1:', body]), ['82001000'], 0x82000600, 0x82100000, bytes(self.image), 0x82000000)

    def test_shape(self):
        d = tempfile.mkdtemp()
        try:
            for text, want in ((CAST, ['82001000']), (CAST.replace('// lwz r8,4(r11)', '// lwz r8,12(r11)'), []), (CAST.replace('31\n', '30\n'), []),
                               (CAST.replace('\t// lwz r10,8(r11)', '\t// bl 0x82003000\n\t// lwz r10,8(r11)'), [])):
                with open(d + '/t_recomp.0.cpp', 'w', newline='') as f:
                    f.write(text.replace('\n', '\r\n'))
                self.assertEqual(C.cast_functions(d), want)
        finally:
            shutil.rmtree(d)

    def test_taken(self):
        t, n, left = self.edit(FULL + CALL)
        self.assertEqual((n, left), (1, []))
        self.assertIn('ctx.r7 = l_r7; REX_CAST_SITE(0x82000600u, 0x82100000u, REX_CARD_FLUSH(); sub_82001000(ctx, base); REX_FORGET();); l_r3 = ctx.r3; }', t)
        self.assertEqual(self.edit(t.split('\n', 2)[2])[1:], (0, []))  # a second run
        self.assertEqual(C.include(t).count('cast_sites.h'), 1); self.assertEqual(C.include(C.include(t)), C.include(t))
        # a constant that stands in the context itself, not handed over in the line
        self.assertEqual(self.edit(FULL.replace('l_r7.s64', 'ctx.r7.s64') + CALL.replace('ctx.r7 = l_r7; ', ''))[1], 1)

    def test_left(self):
        for body, why in ((FULL.replace('l_r7.s64 = 0', 'l_r7.s64 = 1') + CALL, 'throw'), (FULL.replace('256', '300') + CALL, 'no types'),
                          (FULL.replace('\tl_r4.s64 = 0;\n', '') + CALL, 'not constant: r4'), (FULL + '\tl_r5.u64 = l_r9.u64;\n' + CALL, 'not constant: r5'),
                          (FULL + '\tREX_LOOP_IN(l_r6, r30);\n' + CALL, 'not constant: r6'), (FULL + 'loc_2:\n' + CALL, 'not constant'),
                          (FULL + '\tif (cr6.eq) goto loc_1;\n' + CALL, 'not constant'), (FULL + '\tsub_82003000(ctx, base);\n' + CALL, 'not constant'),
                          (FULL.replace('l_r7.s64 = 0;', 'ctx.r7.s64 = 0;') + CALL, 'not constant: r7'), (FULL + CALL + CALL[1:], 'two calls')):
            t, n, left = self.edit(body)
            self.assertEqual(n, 0, body); self.assertIn(why, left[0][1]); self.assertNotIn('REX_CAST_SITE', t)


HARNESS = r'''
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <thread>
#include <vector>
static int g_mode = 1; static int Mode() { return g_mode; }
#define RENUT_CAST_LOG(...) (void)0
static std::atomic<int> g_warned{0};
#define RENUT_CAST_WARN(...) (void)++g_warned
#define RENUT_CAST_SITES_TEST
#include "cpu/cast_sites.cpp"
union Reg { uint64_t u64; int64_t s64; uint32_t u32; };
struct Ctx { Reg r3; };
static std::vector<uint8_t> memory(0x40000);
static uint32_t rd(const uint8_t *b, uint32_t a) { uint32_t v; memcpy(&v, b + a, 4); return __builtin_bswap32(v); }
static void wr(uint32_t a, uint32_t v) { v = __builtin_bswap32(v); memcpy(&memory[a], &v, 4); }
#define REX_LOAD_U32(a) rd(base, a)
constexpr uint32_t kFirst = 0x10000, kLast = 0x20000, kClasses = 40, kPlaces = 12;
struct Class { uint32_t table, offset; int kind; };  // kind: 0 plain, 1 virtual bases, 2 under construction, 3 its data not read-only
static Class classes[kClasses];
static std::atomic<uint64_t> walks{0};
static bool g_wrong = false;
// the library's answer: a step of the class and the types; with virtual bases or under construction it hangs on the object too
static uint64_t Walk(const uint8_t *base, uint64_t p64, int place) {
  ++walks;
  const uint32_t p = uint32_t(p64); if (!p) return 0;
  const uint32_t table = rd(base, p), loc = rd(base, table - 4), h = rd(base, loc + 16);
  uint32_t x = (table * 2654435761u ^ uint32_t(place) * 40503u) >> 7;
  if (rd(base, loc + 8) || (rd(base, h + 4) & 2)) x += rd(base, p + 4);
  if (g_wrong && walks % 1000 == 0) x += 1;
  if (x % 5 == 0) return 0;
  return p64 - rd(base, loc + 4) + (x % 7) * 4;
}
template <int N> static uint64_t Place(uint8_t *base, uint64_t p) {
  Ctx c; Ctx &ctx = c; ctx.r3.u64 = p;
  REX_CAST_SITE(kFirst, kLast, ctx.r3.u64 = Walk(base, p, N););
  return ctx.r3.u64;
}
template <int... N> static uint64_t At(int n, uint8_t *base, uint64_t p, std::integer_sequence<int, N...>) { uint64_t r = 0; ((n == N ? (r = Place<N>(base, p), 0) : 0), ...); return r; }
// what the step writes, compiled as it stands
struct S { bool Open() { return false; } };
#define REX_CARD_FLUSH() ((void)0)
#define REX_FORGET() ((void)0)
struct Ctx5 { Reg r1, r3, r4, r5, r6, r7; };
static void sub_82001000(Ctx5 &ctx, uint8_t *base) { ctx.r3.u64 = Walk(base, ctx.r3.u64, 3); }
[[maybe_unused]] static void Written(Ctx5 &ctx, uint8_t *base, S s) {
  Reg l_r1{}, l_r3{}, l_r4{}, l_r5{}, l_r6{}, l_r7{};
@SITE@
  (void)l_r3;
}
int main(int argc, char **argv) {
  std::mt19937 rnd(7);
  for (uint32_t i = 0; i < kClasses; ++i) {
    const int kind = i < 28 ? 0 : 1 + int(i % 3); const uint32_t at = (kind == 3 ? 0x24000 : kFirst + 0x100) + i * 0x80;
    classes[i] = {at + 4, uint32_t(rnd() % 3) * 8, kind};
    wr(at, at + 0x20); wr(at + 0x24, classes[i].offset); wr(at + 0x28, kind == 2 ? 4 : 0); wr(at + 0x30, at + 0x40); wr(at + 0x44, kind == 1 ? 3 : i & 1);
  }
  constexpr uint32_t kObjects = 600;
  for (uint32_t i = 0; i < kObjects; ++i) { wr(0x30000 + i * 64, classes[rnd() % kClasses].table); wr(0x30004 + i * 64, rnd()); }
  if (argc > 1) { g_mode = 2; g_wrong = argv[1][0] == 'w'; }
  std::atomic<uint64_t> bad{0}, done{0}; std::atomic<bool> stop{false};
  auto run = [&](uint32_t seed) {
    std::mt19937 r(seed); uint32_t o[kPlaces] = {};
    for (int i = 0; i < 50000; ++i) {
      const int n = int(r() % kPlaces); if (r() % 8 == 0) o[n] = r() % (kObjects + 1);   // mostly the object's class of the last time
      const uint64_t p = o[n] == kObjects ? 0 : 0x30000u + o[n] * 64u; const bool high = p && r() % 64 == 0;
      const uint64_t got = At(n, memory.data(), high ? p | 5ull << 32 : p, std::make_integer_sequence<int, kPlaces>());
      const bool wrong = g_wrong; if (!wrong) { const uint64_t want = Walk(memory.data(), high ? p | 5ull << 32 : p, n); if (got != want) ++bad; }
      ++done;
    }
  };
  std::thread ab([&] { bool on = false; while (!stop) { renut::cast_sites::Apply(on); on = !on; std::this_thread::sleep_for(std::chrono::microseconds(300)); } renut::cast_sites::Apply(true); });
  if (g_mode == 2) { stop = true; ab.join(); run(1); }
  else { std::vector<std::thread> t; for (uint32_t s = 0; s < 4; ++s) t.emplace_back(run, s + 1); for (auto &x : t) x.join(); stop = true; ab.join(); }
  if (g_mode == 1) { walks = 0; run(99); printf("%llu bad, one thread: %llu of 50000 walked\n", (unsigned long long)bad, (unsigned long long)(walks - 50000)); if (bad || walks - 50000 > 25000) return 1;
    renut::cast_sites::Apply(false); walks = 0; run(98); if (bad || walks != 100000) { printf("the off half still remembers\n"); return 1; } }
  else printf("self-check: %llu casts, %d warnings\n", (unsigned long long)done, (int)g_warned);
  if (g_mode == 2 && (g_wrong ? g_warned == 0 : g_warned != 0 || bad)) return 1;
  return 0;
}
'''


@unittest.skipUnless(CXX, 'no compiler')
class Runs(unittest.TestCase):
    def test_runs(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
            with open(src, 'w', encoding='utf-8') as f:
                f.write(HARNESS.replace('@SITE@', Step().edit(FULL + CALL)[0].split('\n')[-1]))
            r = subprocess.run([CXX, '-std=c++20', '-O2', '-Wall', '-I', os.path.join(BASE, 'app/src'), src, '-o', exe] + (['-static'] if os.name == 'nt' else ['-pthread']), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr[-3000:]); self.assertNotIn('warning', r.stderr)
            for args in ([], ['v'], ['w']):
                r = subprocess.run([exe] + args, capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 0, '%s: %s%s' % (args, r.stdout, r.stderr))
                sys.stderr.write(r.stdout)


if __name__ == '__main__':
    unittest.main()
