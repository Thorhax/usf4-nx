#!/usr/bin/env python3
"""The word of a call site (REX_CALL_INDIRECT_FUNC_AT) is filled at its first call, whichever rules of batch 9 wrote the text.

    python tools/tests/site_word_fill_test.py [-v]          (about 25 s)

A site asks its own word first. Rule 635 made the empty word 0xFFFFFFFE; rule 5601, behind it, asked whether a word is filled against 0: a site whose
target another site had looked up before kept its empty word and missed at every call. The right function was called, so no other test saw it (S14, 27 December 2026).
The header's text is made as a build makes it (tools/indirect_calls.py, batch 8's 380 to 382) and every rule of tools/batch9/order.txt that names the site
words works on it: each alone, each pair, and all, in the order of order.txt. For each text
  1. compiled for this PC and run: four sites with one target miss once each in 1,000 calls; again once each after Memory::SetFunction has emptied the
     words (with the value sdk/src/system/xmemory.cpp takes); a site whose target changes calls the right function; so does a call of address 0;
  2. the macro itself compiled for the Switch and its machine code run (a64_run.py): the word names the target after the first call, the second call does
     not go into RexSiteFind, and the registers a call keeps are kept.
A module of order.txt that names the site words in a rule this test does not find makes it fail. RENUT_B9_RULES=<folder>: other rules than tools/batch9;
RENUT_TOOLS=<folder>: other tools (when this file does not lie in tools/tests). Without a compiler its part is left out, with a note.
"""
import ast
import contextlib
import importlib.util
import io
import itertools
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
TOOLS = os.environ.get('RENUT_TOOLS') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9')
sys.path[:0] = [TOOLS, os.path.join(TOOLS, 'tests')]
DKP = next((d for d in (os.environ.get('DEVKITPRO') or '', 'C:/devkitPro') if os.path.isdir(d + '/devkitA64')), 'C:/devkitPro')
CXX = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or DKP + '/msys2/clang64/bin/clang++.exe'
A64 = DKP + '/devkitA64/bin/aarch64-none-elf-'
WORDS = re.compile(r'RexSiteFind|RexSiteFill|REX_SITE_(?!CALL)|rex_site_')      # what a rule that has to do with the site words names (REX_SITE_CALL: any call)


def rd(p):
    with open(p, encoding='utf-8', newline='') as f:
        return f.read().replace('\r\n', '\n')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    m.HOT = m.EVERY = lambda root=None: []
    m.IDEAS, m.IMAGE_PATH = {}, None
    spec.loader.exec_module(m)
    m.HOT = lambda root=None: []
    return m


def rules():
    """[(number, function)] of order.txt's rules that name the site words themselves or through what they use of their module; and the modules in which such a name was found but no rule"""
    order, found, lost = [l.split()[:2] for l in rd(RULES + '/order.txt').split('\n') if re.match(r'i\d', l)], [], []
    for mod in dict.fromkeys(m for _, m in order):
        text = rd('%s/%s.py' % (RULES, mod))
        code = '\n'.join(re.sub(r'^\s*#.*', '', l) for l in text.split('\n'))
        if not WORDS.search(code):
            continue
        parts = {}                                                     # top-level name -> (its text without the doc string, the names it uses)
        for n in ast.parse(text).body:
            for t in [n.name] if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else [x.id for a in getattr(n, 'targets', []) for x in ast.walk(a) if isinstance(x, ast.Name)]:
                body = n.body[1:] if isinstance(n, ast.FunctionDef) and ast.get_docstring(n) else [n]
                parts.setdefault(t, ['', set()])
                parts[t][0] += '\n'.join(ast.get_source_segment(text, b) or '' for b in body)
                parts[t][1] |= {x.id for b in body for x in ast.walk(b) if isinstance(x, ast.Name)}

        def names(t, seen):
            seen.add(t)
            return bool(WORDS.search(parts[t][0])) or any(names(u, seen) for u in parts[t][1] if u in parts and u not in seen and u != t)
        m, here = load('batch9_' + mod, '%s/%s.py' % (RULES, mod)), []
        for k, (r, of) in enumerate(order):
            f = next((t for t in parts if of == mod and re.match(r + r'(?![0-9a-z])', t) and callable(getattr(m, t, None))), None)
            if f and names(f, set()):
                here.append((k, r, getattr(m, f)))
        found += here
        if not here:
            lost.append(mod)
    return [(r, f) for _, r, f in sorted(found, key=lambda x: x[0])], lost


FRONT = '''#include <cstddef>
#include <initializer_list>
#include <cstdint>
struct PPCContext { uint32_t last_indirect_target; uint32_t went; };
using PPCFunc = void(PPCContext&, uint8_t*);
#define REX_CODE_BASE 0x82000000u
#define REX_DISPATCH_CHECK_SIZE 0x800000u
PPCFunc* Lookup(uint32_t t);
#define REX_LOOKUP_FUNC(base, t) Lookup(t)
namespace rex::runtime { PPCFunc* ResolveIndirectFunction(uint32_t t); }
extern "C" { extern __attribute__((visibility("hidden"))) unsigned char g_rex_site_cache_dirty; extern __attribute__((visibility("hidden"))) unsigned char* rex_quiet_base; }
#define REX_INDIRECT_SHARED 1
#define REX_QUIET_CARDS 1
extern "C" __attribute__((visibility("hidden"))) void RexSiteAnchor(PPCContext& ctx, uint8_t* base);
'''
OWN = '''
extern "C" { unsigned char g_rex_site_cache_dirty; unsigned char* rex_quiet_base; uint64_t rex_targets[2048]; }
namespace rex::runtime { [[gnu::noinline]] void Nothing(PPCContext& c, uint8_t*) { c.went = 9; } PPCFunc* ResolveIndirectFunction(uint32_t) { return Nothing; } }
extern "C" [[gnu::aligned(4096), gnu::noinline]] void RexSiteAnchor(PPCContext& c, uint8_t* base) { c.last_indirect_target = 0; rex::runtime::ResolveIndirectFunction(0)(c, base); }
[[gnu::noinline]] void F1(PPCContext& c, uint8_t*) { c.went = 1; }
[[gnu::noinline]] void F2(PPCContext& c, uint8_t*) { c.went = 2; }
[[gnu::noinline]] PPCFunc* Lookup(uint32_t t) { return t == 0x82001000u ? F1 : t == 0x82002008u ? F2 : nullptr; }
'''
RUN = '''#include <cstdio>
constexpr uint64_t kFirst = %(first)s, kEmptied = %(emptied)s;
static uint64_t site[5]; static int miss[5];
static void Call(PPCContext& c, int i, uint32_t t) {
  const uint64_t w = site[i];
  PPCFunc* f;
  if ((uint32_t)w == t) f = %(function)s; else { ++miss[i]; f = RexSiteFind(&site[i], t, c, nullptr); }
  f(c, nullptr);
}
int main() {
  PPCContext c{}; int bad = 0;
  for (uint64_t& w : site) w = kFirst;
  for (int round = 0; round < 3; ++round) {
    for (int k = 0; k < 1000; ++k) for (int i = 0; i < 4; ++i) { c.went = 0; Call(c, i, 0x82001000u); bad += c.went != 1; }
    for (int i = 0; i < 4; ++i) { if (miss[i] != 1) { std::printf("round %%d, site %%d: %%d misses in 1000 calls\\n", round, i, miss[i]); ++bad; } miss[i] = 0; }
    for (int k = 0; k < 100; ++k) { c.went = 0; Call(c, 4, k & 1 ? 0x82002008u : 0x82001000u); bad += c.went != 1u + (k & 1); }
    for (uint32_t t : {0u, 0x82400000u}) for (int i = 0; i < 5; i += 4) { c.went = 0; Call(c, i, t); bad += c.went != 9; }
    for (uint64_t& w : site) w = kEmptied;                              // Memory::SetFunction: the sites' words and the shared ones
    for (uint64_t& w : rex_targets) w = kEmptied;
    for (int& m : miss) m = 0;
  }
  if (bad) { std::printf("%%d wrong\\n", bad); return 1; }
  std::puts("ok"); return 0;
}
'''
SWITCH = '''
extern "C" [[gnu::section(".text.sites")]] void sites(PPCContext& ctx, uint8_t* base, uint32_t t, uint64_t* a) {
  uint64_t v0 = a[0], v1 = a[1], v2 = a[2]; double d = ((double*)a)[3];
  __asm__("" : "+r"(v0), "+r"(v1), "+r"(v2), "+w"(d));
  REX_CALL_INDIRECT_FUNC_AT(0x82000000, 0, t);
  __asm__("" : "+r"(v0), "+r"(v1), "+r"(v2), "+w"(d));
  a[0] = v0; a[1] = v1; a[2] = v2; ((double*)a)[3] = d;
}
'''


class SiteWords(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp().replace('\\', '/')
        text = load('indirect_calls', TOOLS + '/indirect_calls.py').MACROS
        a = text.index('extern "C" __attribute__((visibility("hidden"))) uint64_t rex_targets[2048];')
        b = text.index('#define REX_CALL_INDIRECT_FUNC_AT_COLD(function, site, x) RexCallTarget(ctx, base, (uint32_t)(x))')
        gen = cls.dir + '/app/generated'
        os.makedirs(gen + '/hot')
        cls.pch = gen + '/renut_pch.h'
        cls.put(cls.pch, FRONT + text[a:text.index('\n', b) + 1])
        b8 = load('codegen_batch8', TOOLS + '/codegen_batch8.py')
        tree = b8.Tree(gen)
        done = [f(tree) for f in (b8.i380_site_word_key_low, b8.i382_call_target_tail)]
        assert all(done), 'batch 8 finds its text no more: %s' % done
        cls.before = tree.text(tree.pch)
        cls.rules, cls.lost = rules()
        cls.texts = {}                                                  # header text -> the first set of rules that gives it
        R = cls.rules
        cls.sets = [()] + [(r,) for r in R] + list(itertools.combinations(R, 2)) + [tuple(R)]
        for s in cls.sets:
            cls.put(cls.pch, cls.before)
            with contextlib.redirect_stdout(io.StringIO()):
                for _, f in s:
                    f(cls.dir)
            cls.texts.setdefault(rd(cls.pch), ' '.join(r for r, _ in s) or 'no rule')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir)

    @staticmethod
    def put(p, t):
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(t)

    def words(self, text, name):
        """what the header's text says of an empty word: (as the program starts, after SetFunction has emptied it)"""
        m = re.search(r'#define REX_CALL_INDIRECT_FUNC_AT\(function, site, x\)(?:[^\n]*\\\n)*[^\n]*', text)
        self.assertIsNotNone(m, name)
        first = re.search(r'rex_site_cache_ __attribute__\(\(section\("rex_site_cache"\)\)\)(?: = (\w+))?;', m[0])
        self.assertIsNotNone(first, '%s: the site\'s word is not declared as this test knows it' % name)
        value = lambda x: re.search(r'(?m)^#define %s (\w+)$' % x, text)[1] if x and not x[0].isdigit() else x or '0'
        given = re.search(r'\bconst uint64_t rex_site_empty_word = (\w+);', text)
        return m[0], value(first[1]), value(given and given[1])

    def test_every_module_is_seen(self):
        self.assertEqual(self.lost, [], 'names the site words, but this test finds no rule of order.txt that does')
        if RULES == os.path.join(TOOLS, 'batch9'):
            self.assertGreaterEqual({r for r, _ in self.rules}, {'i560', 'i635', 'i531', 'i5418', 'i5601'})
        self.assertGreater(len(self.texts), 5)

    def test_the_sdk_empties_with_the_headers_word(self):
        x = os.path.join(os.path.dirname(TOOLS), 'sdk/src/system/xmemory.cpp')
        if os.path.isfile(x):
            self.assertEqual(len(re.findall(r'const uint64_t empty = &rex_site_empty_word \? rex_site_empty_word : 0;\s*\n\s*for \(uint64_t\* p = __start_rex_site_cache; p < __stop_rex_site_cache; \+\+p\) '
                                            r'__atomic_store_n\(p, empty, __ATOMIC_RELAXED\);', rd(x))), 1, 'Memory::SetFunction empties the words otherwise: change this test with it')
        for text, name in self.texts.items():
            _, first, emptied = self.words(text, name)
            self.assertEqual(first, emptied, name)

    def here(self, text, name):
        env = dict(os.environ, PATH=os.path.dirname(CXX) + os.pathsep + os.environ.get('PATH', ''))
        macro, first, emptied = self.words(text, name)
        own = 'rex_site_p_' in macro                                    # (635: the offset counts from the word's own page)
        src = self.dir + '/a.cpp'
        self.put(src, text + OWN + RUN % {'first': first, 'emptied': emptied, 'function': '(PPCFunc*)(((intptr_t)&site[i] & ~(intptr_t)0xFFF) + ((int64_t)w >> 32))' if own else 'rex_word_function_(w)'})
        p = subprocess.run([CXX, '-std=c++20', '-O1', '-w', src, '-o', self.dir + '/a.exe'], capture_output=True, text=True, errors='replace', env=env)
        self.assertEqual(p.returncode, 0, p.stderr[-2000:])
        p = subprocess.run([self.dir + '/a.exe'], capture_output=True, text=True, env=env)
        return p.returncode, p.stdout.strip()

    def test_run_here(self):
        if not os.path.isfile(CXX):
            self.skipTest('no compiler for this PC')
        for text, name in self.texts.items():
            with self.subTest(rules=name):
                self.assertEqual(self.here(text, name), (0, 'ok'))

    def test_the_old_question_is_seen(self):
        """the control: 5601 behind 635 as it was, asking against 0"""
        if not os.path.isfile(CXX):
            self.skipTest('no compiler for this PC')
        ask = '(uint32_t)__atomic_load_n(slot, __ATOMIC_RELAXED) != REX_SITE_EMPTY'
        texts = [(t, n) for t, n in self.texts.items() if ask in t]
        self.assertTrue(texts or not {'i635', 'i5601'} <= {r for r, _ in self.rules}, 'the question is written otherwise: change this test with it')
        for text, name in texts[:1]:
            code, said = self.here(text.replace(ask, '__atomic_load_n(slot, __ATOMIC_RELAXED) != 0'), name)
            self.assertEqual(code, 1)
            self.assertIn('round 0, site 1: 1000 misses in 1000 calls', said)
            self.assertNotIn('site 0:', said.split('round 1')[0])

    def test_the_macro_on_the_switch(self):
        if not os.path.isfile(A64 + 'g++.exe'):
            self.skipTest('no devkitA64')
        import a64_run
        ARRAY, CTX, BASE, STACK = 0x40000000, 0x41000000, 0x50000000, 0x60000000
        for text, name in self.texts.items():
            with self.subTest(rules=name):
                src, out = self.dir + '/s.cpp', self.dir + '/s.elf'
                self.put(src, '#define __SWITCH__ 1\n' + text + OWN + SWITCH)
                for c in (['g++.exe', '-std=gnu++20', '-O3', '-mcpu=cortex-a57', '-fPIE', '-ffixed-x27', '-fno-exceptions', '-w', '-c', src, '-o', out + '.o'], ['ld.exe', '-Ttext=0x10000000', '-e', '0', out + '.o', '-o', out]):
                    p = subprocess.run([A64 + c[0], *c[1:]], capture_output=True, text=True, errors='replace')
                    self.assertEqual(p.returncode, 0, p.stderr[-2000:])
                img = a64_run.Image(out, A64 + 'objdump.exe')
                at = {}
                for l in subprocess.run([A64 + 'objdump.exe', '-t', out], capture_output=True, text=True, check=True).stdout.splitlines():
                    w = l.split()
                    if len(w) > 3 and re.match(r'[0-9a-f]{16}$', w[0]):
                        at[w[-1]] = int(w[0], 16)
                slot = [v for k, v in at.items() if re.search(r'rex_site_cache_(?!dirty)', k)]
                self.assertEqual(len(slot), 1, at)
                mem, seen = dict(img.mem), []
                step = img.step
                img.step = lambda pc, mn, o: (seen.append(pc), step(pc, mn, o))[1]
                find = {v for k, v in at.items() if re.search(r'RexSiteFind|RexSiteFill|rex_site_find|RexTargetFind', k)}
                self.assertTrue(find)
                get = lambda a, n: int.from_bytes(bytes(mem.get(a + k, 0) for k in range(n)), 'little')

                def call(t):
                    seen.clear()
                    for i in range(4):
                        mem.update((ARRAY + 8 * i + k, 17 * i + k + 1) for k in range(8))
                    mem.update((CTX + k, 0) for k in range(8))
                    mem.update((at['rex_quiet_base'] + k, BASE >> 8 * k & 255) for k in range(8))
                    for s in ('rex_targets', 'g_rex_site_cache_dirty'):
                        mem.update((a, 0) for a in range(at[s], at[s] + (2048 * 8 if s == 'rex_targets' else 1)) if a not in mem)
                    img.run('sites', mem, {0: CTX, 1: BASE, 2: t, 3: ARRAY, 27: CTX}, STACK, 4000)
                    for i in range(4):
                        self.assertEqual(get(ARRAY + 8 * i, 8), int.from_bytes(bytes(17 * i + k + 1 for k in range(8)), 'little'), 'a value kept over the call')
                    return get(CTX + 4, 4), bool(find & set(seen))
                # another site has looked the target up before: the shared word knows it, this site's own is empty
                self.assertEqual(call(0x82001000), (1, True))
                own = get(slot[0], 8)
                self.assertEqual(own & 0xFFFFFFFF, 0x82001000, 'filled at the first call of all')
                first = int(self.words(text, name)[1].rstrip('ulUL'), 0)
                mem.update((slot[0] + k, first >> 8 * k & 255) for k in range(8))
                went, asked = call(0x82001000)
                self.assertEqual(went, 1)
                self.assertEqual(get(slot[0], 8), own, 'the shared word knows the target: the site\'s own is filled all the same')
                self.assertEqual(call(0x82001000), (1, False), 'found by the site\'s own word')
                self.assertEqual(call(0x82002008)[0], 2, 'another target')
                self.assertEqual(call(0x82002008)[0], 2)
                self.assertEqual(get(slot[0], 8), own, 'a filled word stays')
                self.assertEqual(call(0)[0], 9, 'a call of nothing')


if __name__ == '__main__':
    print('site_word_fill_test: rules', ' '.join(r for r, _ in rules()[0]), flush=True)
    unittest.main()
