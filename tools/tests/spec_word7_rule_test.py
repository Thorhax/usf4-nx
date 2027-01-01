#!/usr/bin/env python3
"""Port 2005 (scconv-nx's find of 2026-12-22, by way of splatterhouse-nx; 2026-12-28): sasrt_words[7]'s bits 16 and 24-27 are constant 1402's and an older
mark's. render/spec_word7_rule.h against tools/deko3d_variant_cache.py over the keys and many words, what each must say, and that every place asks the rule.
    python tools/tests/spec_word7_rule_test.py
"""
import importlib.util
import os
import random
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CXX = os.path.join(os.environ.get('LLVM_BIN', r'C:\devkitPro\msys2\clang64\bin'), 'clang++.exe')
for name in ('ASURA_GLSL_FIXED16_BIAS', 'DMC_VARIANT_WIDE_ALPHA', 'DMC_TARGET_WIDE_ALPHA'):
    os.environ.pop(name, None)
spec = importlib.util.spec_from_file_location('vc', os.path.join(ROOT, 'tools', 'deko3d_variant_cache.py'))
vc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vc)
bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


# What the words mean. 3D sizes certain at fetch constants 5, 13 and 15, no key on: 927 is 1 (the game without either key).
word = (1 << 5 | 1 << 13 | 1 << 15) << 11
check(vc.target_bias_927(word) == 1 and vc.known_3d(word) == 1 << 5 | 1 << 13 | 1 << 15, 'no key: 927 is 1, the sizes are all there')
check(vc.target_bias_927(0x10000, True, False) == 2 and vc.known_3d(0x10000, True, False) == 0, "asura's key: the mark, and no word of fetch constant 5's size")
check(vc.target_bias_927(0x0A000000, False, True) == 1 | 10 << 4 and vc.known_3d(0x0A000000, False, True) == 0, "dmc's key: targets 1 and 3, and no word of 13-15's sizes")
check(vc.target_bias_927(0xF0000000, True, True) == 1, "the 7e3 clamp's bits are nobody else's")

PROGRAM = r"""
#include "renut_engine/gpu/render/spec_word7_rule.h"
#include <cstdio>
using namespace renut::gpu::spec_word7;
int main() {
  unsigned w, f, a;
  while (std::scanf("%x %u %u", &w, &f, &a) == 3) {
    const Marks m{f != 0, a != 0};
    std::printf("%u %u\n", TargetBias(w, m), Known3d(w, Known3dMask(m)));
  }
}
"""
if os.path.exists(CXX):
    rnd = random.Random(2005)
    asks = [(w, f, a) for w in [0, word, 0x10000, 0x0F000000, 0xFFFFFFFF] + [rnd.getrandbits(32) for _ in range(5000)] for f in (0, 1) for a in (0, 1)]
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(src, 'w').write(PROGRAM)
        subprocess.run([CXX, '-std=c++20', '-O1', '-static', '-I', os.path.join(ROOT, 'app', 'src'), src, '-o', exe], check=True,
                       env=dict(os.environ, PATH=os.path.dirname(CXX) + os.pathsep + os.environ['PATH']))
        out = subprocess.run([exe], input=''.join('%x %d %d\n' % k for k in asks), capture_output=True, text=True).stdout.split('\n')
    got = [tuple(map(int, l.split())) for l in out if l]
    want = [(vc.target_bias_927(w, bool(f), bool(a)), vc.known_3d(w, bool(f), bool(a))) for w, f, a in asks]
    check(got == want, 'the program and the tool agree over %d words' % len(asks))
    check(all((k & (0x20 if f else 0)) == 0 and (k & (0xE000 if a else 0)) == 0 for (w, f, a), (_, k) in zip(asks, want)), 'a mark is never read as a size')
else:
    print('SKIPPED: no %s' % CXX)

# Every place asks the rule: nothing reads bits 11-26 or the marks by itself.
G = os.path.join(ROOT, 'app/src/renut_engine/gpu/render/')
draw, pipe = (re.sub(r'//[^\n]*', '', open(G + f, encoding='utf-8').read()) for f in ('draw.cpp', 'pipeline.cpp'))
check(not re.search(r'(?:s\.w|words\.w|sasrt_words)\[7\]\s*>>\s*11', draw + pipe), 'constant 1402 is asked of the rule')
check(not re.search(r'sasrt_words\[7\]\s*&\s*0x(?:0F000000|10000)u', pipe) and 'spec_word7::TargetBias(' in pipe, 'constant 927 too')
check('out[1] = out1 & g_known3d_mask' in draw and 'g_known3d_mask = spec_word7::Known3dMask(' in draw, "a draw's words are made with it")
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
