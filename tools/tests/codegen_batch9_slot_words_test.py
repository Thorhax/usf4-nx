"""Batch 10, idea 5809 (tools/batch9/ca.py): the slots of class tables have words of their own (rex_slots, sdk/src/system/xmemory.cpp).

    python tools/tests/codegen_batch9_slot_words_test.py            (about 5 s)

The pch's own text (tools/indirect_calls.py, after batch 8's edits 380 to 384, idea 5601's shorter look and idea 5358's look by slot) with the rule on it, compiled for this PC and
run: every call by a slot reaches the slot's function, with empty words, full ones, clashing ones and emptied ones; two slots next to each other keep a word each, which
they do not without the rule; a slot outside the read-only data is read at every call. Compiled for the Switch: RexCallSlot gets shorter and has no frame.
Without a compiler only the text is looked at. RENUT_B9_RULES=<folder>: other rules than tools/batch9. RENUT_XMEMORY=<file>: another xmemory.cpp than the tree's.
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
TOOLS = os.environ.get('RENUT_TOOLS') or os.path.dirname(HERE)
RULES = os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9')
XMEMORY = os.environ.get('RENUT_XMEMORY') or os.path.join(os.path.dirname(TOOLS), 'sdk', 'src', 'system', 'xmemory.cpp')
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
uint32_t GuestWord(uint32_t a);
#define REX_LOAD_U32(a) GuestWord(a)
#define REX_LOOKUP_FUNC(base, t) Lookup(t)
namespace rex::runtime { PPCFunc* ResolveIndirectFunction(uint32_t t); }
extern "C" { extern unsigned char g_rex_site_cache_dirty; }
#define REX_INDIRECT_SHARED 1
extern "C" __attribute__((visibility("hidden"))) void RexSiteAnchor(PPCContext& ctx, uint8_t* base);
'''
RUN = '''
unsigned char g_rex_site_cache_dirty; uint64_t rex_targets[2048]; SLOTS static int reads;
extern "C" void RexSiteAnchor(PPCContext& c, uint8_t*) { ++c.calls; c.went = 0; }
template <int K> void F(PPCContext& c, uint8_t*) { ++c.calls; c.went = K; }
template <int... K> PPCFunc* Pick(int k, std::integer_sequence<int, K...>) { static PPCFunc* const f[] = {F<K + 1>...}; return f[k]; }
constexpr int kN = 512;
static uint32_t Guest(int k) { return 0x82300000u + uint32_t(k) * 0x18u; }
static uint32_t Slot(int k) { return k < 256 ? 0x82001000u + uint32_t(k) * 4u : k < 448 ? 0x82002000u + uint32_t(k) * 0x7FCu : 0x82F00000u + uint32_t(k) * 4u; }  // side by side, wide apart, outside the read-only data
uint32_t GuestWord(uint32_t a) { ++reads; for (int k = 0; k < kN; ++k) if (Slot(k) == a) return Guest((k * 7) % kN); return 0; }
PPCFunc* Lookup(uint32_t t) { for (int k = 0; k < kN; ++k) if (Guest(k) == t) return Pick(k, std::make_integer_sequence<int, kN>{}); return nullptr; }
PPCFunc* rex::runtime::ResolveIndirectFunction(uint32_t) { return RexSiteAnchor; }
#define CHECK(x) do { if (!(x)) { std::printf("line %d: %s (slot %d)\\n", __LINE__, #x, k); return 1; } } while (0)
int main() {
  PPCContext c{}; uint8_t* base = nullptr; int k = 0, kept = 0, again = 0;
  for (int round = 0; round < 4; ++round) {
    if (round == 2) { std::memset(rex_targets, 0, sizeof rex_targets); EMPTY }  // what Memory::SetFunction does
    for (int i = 0; i < kN; ++i) {
      k = (i * 37 + round) % kN; const int c0 = c.calls, r0 = reads;
      REX_CALL_INDIRECT_SLOT_AT(0, 0, Slot(k) - 84u, 84u);
      CHECK(c.calls == c0 + 1); CHECK(c.went == uint32_t((k * 7) % kN + 1)); CHECK(reads == r0 || reads == r0 + 1); if (k >= 448) CHECK(reads == r0 + 1);
      if (reads == r0) ++kept;
    }
    for (k = 0; k < 255; ++k) {      // two neighbours in turn: the second time round neither is read, where each has a word
      auto& ctx = c; (void)ctx; for (int j = 0; j < 4; ++j) { const int r0 = reads; RexCallSlot(c, base, Slot(k + (j & 1)) + 1u); CHECK(c.went == uint32_t(((k + (j & 1)) * 7) % kN + 1)); if (j > 1 && reads != r0) ++again; }
    }
  }
  std::printf("ok: %d kept, %d read again\\n", kept, again); return 0;
}
'''


class SlotWords(unittest.TestCase):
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
            t = t.replace('[[gnu::noinline]] inline ' + x, '[[gnu::noinline, gnu::cold]] inline ' + x)
        self.write(self.pch, t)
        self.ca = load('batch9_ca', os.path.join(RULES, 'ca.py'))
        self.ca.HOT = self.ca.EVERY = lambda root: []
        load('batch9_mo2', os.path.join(TOOLS, 'batch9', 'mo2.py')).i5601_target_look_is_shorter(self.dir)
        self.assertTrue(self.ca._table_macros(self.dir, ('_NC',), (0x82000600, 0x1CFD20)))
        self.before = self.read(self.pch)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def read(self, p):
        with open(p, encoding='utf-8', newline='') as f:
            return f.read()

    def write(self, p, t):
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(t)

    def after(self):
        self.ca.i5809_a_slots_own_word(self.dir)
        return self.read(self.pch)

    def test_text(self):
        t = self.after()
        self.assertNotIn('rex_target_place_(k)', t)
        self.assertEqual(t.count('rex_slots[rex_slot_place_(k)]'), 2)
        self.assertEqual(t.count('rex_slot_word_(k)'), 1)
        self.assertEqual(self.after(), t)  # twice is once
        self.write(self.pch, '#pragma once\n')
        self.assertEqual(self.after(), '#pragma once\n')
        self.write(self.pch, self.before.replace('\n', '\r\n'))
        self.assertEqual(self.after(), t.replace('\n', '\r\n'))

    def test_the_sdk_has_the_words(self):
        s = open(XMEMORY, encoding='utf-8').read()
        self.assertRegex(s, r'__attribute__\(\(section\("rex_site_cache"\), used, visibility\("hidden"\), aligned\(64\)\)\) uint64_t rex_slots\[2048\] = \{\};')
        os.makedirs(self.dir + '/sdk/src/system')
        self.write(self.dir + '/sdk/src/system/xmemory.cpp', s.replace('rex_slots', 'rex_other'))
        self.assertEqual(self.after(), self.before, 'an SDK without the words: nothing changes')
        self.write(self.dir + '/sdk/src/system/xmemory.cpp', s)
        self.assertNotEqual(self.after(), self.before)

    def test_places(self):
        t = self.after()
        f = eval('lambda k: ' + re.search(r'rex_slot_place_\(uint32_t k\) \{ return (.*?); \}', t)[1].replace('2047u', '2047'))
        for a in (0x82000600, 0x82001000, 0x821C0000):
            self.assertEqual(len({f(a + 4 * i + 1) for i in range(2048)}), 2048, 'slots side by side never share a word')
        self.assertLess(max(f(a) for a in range(0, 1 << 32, 0x10001)), 2048)

    def build_and_run(self, text, slots, empty):
        if not os.path.isfile(CXX):
            self.skipTest('no compiler for this PC')
        src = self.dir + '/a.cpp'
        self.write(src, '#include <utility>\n' + text + RUN.replace('SLOTS', slots).replace('EMPTY', empty).replace('PPCContext c{};', 'PPCContext c{}; auto& ctx = c;', 1))
        p = subprocess.run([CXX, '-std=c++20', '-O2', '-w', src, '-o', self.dir + '/a.exe'], capture_output=True, text=True, errors='replace')
        self.assertEqual(p.returncode, 0, p.stderr[-3000:])
        env = dict(os.environ, PATH=os.path.dirname(CXX) + os.pathsep + os.environ.get('PATH', ''))
        p = subprocess.run([self.dir + '/a.exe'], capture_output=True, text=True, env=env)
        self.assertEqual((p.returncode, p.stdout[:3]), (0, 'ok:'), p.stdout)
        return [int(x) for x in re.findall(r'\d+', p.stdout)]

    def test_run_here(self):
        kept0, again0 = self.build_and_run(self.before, '', '')
        kept, again = self.build_and_run(self.after(), 'uint64_t rex_slots[2048];', 'std::memset(rex_slots, 0, sizeof rex_slots);')
        self.assertEqual(again, 0)
        self.assertGreater(again0, 500, 'as it was: neighbours push each other out')
        self.assertGreater(kept, kept0)
        print('neighbours read again: %d -> %d' % (again0, again))

    def test_length_on_the_switch(self):
        if not os.path.isfile(A64 + 'g++.exe'):
            self.skipTest('no devkitA64')
        out = {}
        for k, t in (('before', self.before), ('after', self.after())):
            src = '%s/%s.cpp' % (self.dir, k)
            self.write(src, t + '\nvoid Use(uint32_t x, PPCContext& ctx, uint8_t* base) { REX_CALL_INDIRECT_SLOT_AT(0, 0, x, 84u); }\n')
            p = subprocess.run([A64 + 'g++.exe', '-std=c++20', '-O3', '-mcpu=cortex-a57', '-fPIE', '-w', '-c', src, '-o', src + '.o'], capture_output=True, text=True, errors='replace')
            self.assertEqual(p.returncode, 0, p.stderr[-3000:])
            d = subprocess.run([A64 + 'objdump.exe', '-d', '--no-show-raw-insn', '-C', src + '.o'], capture_output=True, text=True).stdout
            m = re.search(r'(?m:^)[0-9a-f]+ <RexCallSlot\([^\n]*>:\n(.*?)(?:\n\n|\Z)', d, re.S)
            out[k] = [l.split('\t', 1)[1] for l in m[1].split('\n') if '\t' in l]
        self.assertLess(len(out['after']), len(out['before']), out)
        self.assertFalse([l for l in out['after'] if 'sp' in l], out)
        print('RexCallSlot %d -> %d instructions' % (len(out['before']), len(out['after'])))


if __name__ == '__main__':
    unittest.main(warnings='ignore')
