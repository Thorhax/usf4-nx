"""Port 1551 (tools/batch9/mo2.py, rule i5601): the shared look-up of a call's target, one shift shorter.

    python tools/tests/target_look_test.py            (about 5 s)

The pch's own text (tools/indirect_calls.py, after batch 8's edits 380 to 384 and batch 9's 531) with the rule on it: the two ways to say a word's place are one;
compiled for this PC and run: every call reaches its own function, with an empty table, a full one, words of other targets, a cleared one, target 0 and
targets the dispatch table does not have; the slow way runs exactly when the word is another's. Compiled for the Switch: RexCallTarget's length and no frame.
Without a compiler only the text is looked at. RENUT_B9_RULES=<folder>: other rules than tools/batch9.
"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings

sys.dont_write_bytecode = True
warnings.simplefilter('ignore', ResourceWarning)
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
RULE = os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9')
DKP = next((d for d in (os.environ.get('DEVKITPRO') or '', 'C:/devkitPro') if os.path.isdir(d + '/devkitA64')), 'C:/devkitPro')
CXX = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or DKP + '/msys2/clang64/bin/clang++.exe'
A64 = DKP + '/devkitA64/bin/aarch64-none-elf-'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


FRONT = '''#include <atomic>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
struct PPCContext { uint32_t last_indirect_target; int calls; uint32_t went; };
using PPCFunc = void(PPCContext&, uint8_t*);
#define REX_CODE_BASE 0x82000000u
#define REX_DISPATCH_CHECK_SIZE 0x800000u
PPCFunc* Lookup(uint32_t t);
#define REX_LOOKUP_FUNC(base, t) Lookup(t)
namespace rex::runtime { PPCFunc* ResolveIndirectFunction(uint32_t t); }
extern "C" { extern unsigned char g_rex_site_cache_dirty; }
#define REX_INDIRECT_SHARED 1
extern "C" __attribute__((visibility("hidden"))) void RexSiteAnchor(PPCContext& ctx, uint8_t* base);
'''
RUN = '''
unsigned char g_rex_site_cache_dirty; uint64_t rex_targets[2048]; static int slow, nothing;
extern "C" void RexSiteAnchor(PPCContext& c, uint8_t*) { ++c.calls; c.went = 0; }
template <int K> void F(PPCContext& c, uint8_t*) { ++c.calls; c.went = K; }
template <int... K> PPCFunc* Pick(int k, std::integer_sequence<int, K...>) { static PPCFunc* const f[] = {F<K + 1>...}; return f[k]; }
constexpr int kN = 256;
static uint32_t Guest(int k) { return 0x82000000u + uint32_t(k) * (k % 10 == 9 ? 0x2004u : k % 3 ? 0x2008u : 0x1FF8u); }  // (many clash)
PPCFunc* Lookup(uint32_t t) { ++slow; for (int k = 0; k < kN; ++k) if (Guest(k) == t) return Pick(k, std::make_integer_sequence<int, kN>{}); return nullptr; }
static void Nothing(PPCContext& c, uint8_t*) { ++c.calls; c.went = 9999; ++nothing; }
PPCFunc* rex::runtime::ResolveIndirectFunction(uint32_t) { return Nothing; }
#define CHECK(x) do { if (!(x)) { std::printf("line %d: %s (t %08x)\\n", __LINE__, #x, t); return 1; } } while (0)
int main() {
  PPCContext c{}; uint8_t* base = nullptr; static uint64_t slot[kN + 1]; uint32_t t = 0; int hits = 0, clashes = 0;
  for (int round = 0; round < 6; ++round) {
    if (round == 3) { std::memset(rex_targets, 0, sizeof rex_targets); std::memset(slot, 0, sizeof slot); }  // what Memory::SetFunction does
    for (int i = 0; i < kN; ++i) {
      const int k = (i * 37 + round) % kN; t = Guest(k);
      for (int again = 0; again < 2; ++again) {
        const uint64_t word = rex_targets[rex_target_place_(t)]; const int s0 = slow, c0 = c.calls; const bool mine = uint32_t(word) == t;
        CHECK(rex_target_word_(t) == word);
        if ((i + round / 2) & 1) RexCallTarget(c, base, t);
        else { uint64_t& s = slot[(i + round) % 5 ? k : kN]; PPCFunc* f = uint32_t(s) == t ? rex_word_function_(s) : RexSiteFind(&s, t, c, base); f(c, base);
               CHECK(s != 0); CHECK((s == slot[kN] && &s == &slot[kN]) || uint32_t(s) == t); }
        CHECK(c.calls == c0 + 1); CHECK(c.went == uint32_t(k + 1));
        if ((i + round / 2) & 1) { CHECK((slow != s0) == !mine); CHECK(uint32_t(rex_targets[rex_target_place_(t)]) == t); mine ? ++hits : ++clashes; }
      }
    }
  }
  for (uint32_t u : {0x82400000u, 0x12345678u, 0xFFFFFFFCu, 0x82000002u}) { t = u; RexCallTarget(c, base, t); CHECK(c.went == 9999 && c.last_indirect_target == t); }
  t = 0; rex_targets[0] = 0; RexCallTarget(c, base, 0); CHECK(c.went == 0);
  t = 1; CHECK(nothing == 4 && hits > 300 && clashes > 300 && g_rex_site_cache_dirty == 1);
  std::printf("ok: %d hits, %d looks in the table\\n", hits, clashes); return 0;
}
'''


class TargetLook(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        text = open(os.path.join(TOOLS, 'indirect_calls.py'), encoding='utf-8').read().replace('\\\\', '\\')
        a = text.index('extern "C" __attribute__((visibility("hidden"))) uint64_t rex_targets[2048];')
        b = text.index('#define REX_CALL_INDIRECT_FUNC_AT_COLD(function, site, x) RexCallTarget(ctx, base, (uint32_t)(x))')
        gen = self.dir + '/app/generated'
        os.makedirs(gen + '/hot')
        self.pch = gen + '/renut_pch.h'
        self.write(self.pch, FRONT + text[a:text.index('\n', b) + 1])
        sys.path.insert(0, TOOLS)
        b8 = load('codegen_batch8', os.path.join(TOOLS, 'codegen_batch8.py'))
        tree = b8.Tree(gen)
        for f in (b8.i380_site_word_key_low, b8.i382_call_target_tail):
            self.assertGreater(f(tree), 0)
        t = tree.text(tree.pch)
        for x in ('PPCFunc* RexTargetFind(', 'PPCFunc* RexSiteFind(', 'void RexCallTargetMiss('):  # batch 9's i531
            self.assertIn('[[gnu::noinline]] inline ' + x, t)
            t = t.replace('[[gnu::noinline]] inline ' + x, '[[gnu::noinline, gnu::cold]] inline ' + x)
        self.write(self.pch, t)
        self.before = t
        self.m = load('batch9_mo2', os.path.join(RULE, 'mo2.py'))

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write(self, p, t):
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(t)

    def after(self):
        self.m.i5601_target_look_is_shorter(self.dir)
        return self.m.rd(self.pch)

    def test_text(self):
        t = self.after()
        self.assertNotIn('__atomic_load_n(&rex_targets', t)
        self.assertEqual(t.count('= rex_target_word_(t);'), 4)
        self.assertEqual(t.count('RexSiteFill('), 2)
        self.assertEqual(t.count('[[gnu::noinline, gnu::cold]]'), 4)
        self.assertEqual(self.after(), t)  # twice is once
        for other in (self.before.replace('t >> 2)', 't >> 4)'), self.before.replace('(uint32_t)word == t', '(word >> 32) == t'), '#pragma once\n'):
            self.write(self.pch, other)
            self.assertEqual(self.after(), other)
        self.write(self.pch, self.before.replace('\n', '\r\n'))
        self.assertEqual(self.after(), t.replace('\n', '\r\n'))

    def test_the_two_places_are_one(self):
        t = self.after()
        place = re.search(r'rex_target_place_\(uint32_t t\) \{ return (.*?); \}', t)[1]
        byte = re.search(r'\(const char\*\)rex_targets \+ \(size_t\)\((.*)\)\);', t)[1]
        f = [eval('lambda t: ' + x.replace('2047u', '2047').replace('8u', '8')) for x in (place, byte)]
        for u in list(range(0x82000000, 0x82000000 + 0x40000, 4)) + [0, 1, 2, 3, 0xFFFFFFFF, 0x12345678] + list(range(0x82000000, 0x83000000, 0x1FFC)):
            self.assertEqual(f[0](u) * 8, f[1](u))
            self.assertLess(f[0](u), 2048)

    def test_run_here(self):
        if not os.path.isfile(CXX):
            self.skipTest('no compiler for this PC')
        src = self.dir + '/a.cpp'
        self.write(src, '#include <utility>\n' + self.after() + RUN)
        p = subprocess.run([CXX, '-std=c++20', '-O2', '-w', src, '-o', self.dir + '/a.exe'], capture_output=True, text=True, errors='replace')
        self.assertEqual(p.returncode, 0, p.stderr[-3000:])
        env = dict(os.environ, PATH=os.path.dirname(CXX) + os.pathsep + os.environ.get('PATH', ''))
        p = subprocess.run([self.dir + '/a.exe'], capture_output=True, text=True, env=env)
        self.assertEqual((p.returncode, p.stdout[:3]), (0, 'ok:'), p.stdout)

    def test_length_on_the_switch(self):
        if not os.path.isfile(A64 + 'g++.exe'):
            self.skipTest('no devkitA64')
        out = {}
        for k, t in (('before', self.before), ('after', self.after())):
            src = '%s/%s.cpp' % (self.dir, k)
            self.write(src, t + '\nPPCFunc* Use(uint64_t* s, uint32_t t, PPCContext& c, uint8_t* b) { RexCallTarget(c, b, t); return RexSiteFind(s, t, c, b); }\n')
            p = subprocess.run([A64 + 'g++.exe', '-std=c++20', '-O3', '-mcpu=cortex-a57', '-fPIE', '-w', '-c', src, '-o', src + '.o'], capture_output=True, text=True, errors='replace')
            self.assertEqual(p.returncode, 0, p.stderr[-3000:])
            d = subprocess.run([A64 + 'objdump.exe', '-d', '--no-show-raw-insn', '-C', src + '.o'], capture_output=True, text=True).stdout
            for f in ('RexCallTarget', 'RexSiteFind'):
                m = re.search(r'(?m:^)[0-9a-f]+ <%s\([^\n]*>:\n(.*?)(?:\n\n|\Z)' % f, d, re.S)
                out[k, f] = [l.split('\t', 1)[1] for l in m[1].split('\n') if '\t' in l]
        look, find = out['after', 'RexCallTarget'], out['after', 'RexSiteFind']
        self.assertLess(len(look), len(out['before', 'RexCallTarget']))
        self.assertFalse([l for l in look + find if 'sp' in l], (look, find))
        self.assertTrue([l for l in look if re.match(r'ldr\s+x\d+, \[x\d+, (?:x\d+|w\d+, uxtw)\]', l)], look)
        print('RexCallTarget %d -> %d instructions, RexSiteFind %d -> %d' % tuple(len(out[k, f]) for f in ('RexCallTarget', 'RexSiteFind') for k in ('before', 'after')))


if __name__ == '__main__':
    unittest.main(warnings='ignore')
