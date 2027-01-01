#!/usr/bin/env python3
"""Port 915 (evil_within-nx dbd9f88a): a loop constant's count and start are unsigned bytes
(RENUT_RECOMP_LOOP_UNSIGNED, default on; =0 gives the old signed form).
Checks the macros in shader_common.h and both emit sites in shader_recompiler.cpp, with a model of the word split.
Run: python tools/tests/peers_tew_915_loop_constants_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
D = os.path.join(ROOT, 'app/thirdparty/reblue-XenosRecomp/XenosRecomp')
common = open(os.path.join(D, 'shader_common.h'), encoding='utf-8').read().replace('\r\n', '\n')
rec = open(os.path.join(D, 'shader_recompiler.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
fails = 0


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


check('#define g_LoopConstantSigned(n) int4(int(g_LoopConstantWord(n) << 24) >> 24' in common, 'the old form kept as g_LoopConstantSigned')
m = re.search(r'#define g_LoopConstant\(n\) int4\(int\(g_LoopConstantWord\(n\) & 0xFFu\), int\(\(g_LoopConstantWord\(n\) >> 8\) & 0xFFu\)', common)
check(m is not None, 'g_LoopConstant: count and start unsigned')
check('LoopCountUnsigned() ? "g_LoopConstant" : "g_LoopConstantSigned"' in rec, 'device constants: macro chosen by the switch')
check('getenv("RENUT_RECOMP_LOOP_UNSIGNED"); return !(v && v[0] == \'0\');' in rec, 'env switch, default on')
check('unsignedCountStart ? int(uint8_t(x)) : int(x)' in rec and 'unsignedCountStart ? int(uint8_t(y)) : int(y)' in rec,
      "the shader's own definition: count and start by the switch, step signed")
check(rec.index('static bool LoopCountUnsigned()') < rec.index('unsignedCountStart'), 'helper before use')


def split(word, unsigned=True):
    s8 = lambda v: v - 256 if v >= 128 else v
    cnt, start = word & 0xFF, (word >> 8) & 0xFF
    return (cnt if unsigned else s8(cnt), start if unsigned else s8(start), s8((word >> 16) & 0xFF), s8(word >> 24))


check(split(0x00FF_C8C8) == (200, 200, -1, 0), 'count 200, start 200, step -1 (unsigned)')
check(split(0x00FF_C8C8, False)[:2] == (-56, -56), 'the signed form turned them negative (the bug)')
check(split(0x0001_0405)[:3] == (5, 4, 1), 'small values equal in both forms')
check(all(split(w)[:2] == split(w, False)[:2] for w in (0x0001_0405, 0x007F_7F7F)), 'values below 128 do not change')
if not fails:
    print('peers_tew_915_loop_constants_test: ok')
sys.exit(1 if fails else 0)
