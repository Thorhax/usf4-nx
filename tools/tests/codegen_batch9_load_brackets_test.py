#!/usr/bin/env python3
"""Port 2099 (sasrt-nx, 2026-12-29): a load that batch 9 guards (wide_guard in tools/batch9/r.py and rn.py: two tests in a row made one, the loads between them read the stack's word when the
first test has decided) keeps its brackets, whatever it stands in: call_reloads.py's `(rex_cf0 = REX_LOAD_U32(x))` lost its own, and the copy did not compile.
  python tools/tests/codegen_batch9_load_brackets_test.py"""
import importlib.util
import os
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(TOOLS, 'batch9'), TOOLS]


def rules(name):
    """a rule file as tools/codegen_batch9.py loads it: with a list of its ideas"""
    spec = importlib.util.spec_from_file_location(name, os.path.join(TOOLS, 'batch9', name + '.py'))
    m = importlib.util.module_from_spec(spec)
    m.IDEAS = {}
    spec.loader.exec_module(m)
    return m


r, rn = rules('r'), rules('rn')

CASES = [  # (the statement, what the guard makes of it: v is the flag, l_r1 the stack pointer)
    ('\tr11.u64 = REX_LOAD_U32(r26.u32);', '\tr11.u64 = REX_LOAD_U32(v ? l_r1.u32 : r26.u32);'),
    ('\tr11.u64 = REX_LOAD_D_U32(r26.u32, 20);', '\tr11.u64 = REX_LOAD_U32(v ? l_r1.u32 : r26.u32 + 20);'),
    ('\tr11.u64 = (rex_cf0 = REX_LOAD_U32(r26.u32));', '\tr11.u64 = (rex_cf0 = REX_LOAD_U32(v ? l_r1.u32 : r26.u32));'),
    ('\tr11.u64 = (rex_cf0 = REX_LOAD_D_U16(r26.u32, -4));', '\tr11.u64 = (rex_cf0 = REX_LOAD_U16(v ? l_r1.u32 : r26.u32 - 4));'),
    ('\tr11.u64 = (rex_cf0 = REX_LOAD_U32(r26.u32 + r5.u32));', '\tr11.u64 = (rex_cf0 = REX_LOAD_U32(v ? l_r1.u32 : r26.u32 + r5.u32));'),
    ('\tr11.s64 = int64_t(int32_t(REX_LOAD_U32(l_r9.u32)));', '\tr11.s64 = int64_t(int32_t(REX_LOAD_U32(v ? l_r1.u32 : l_r9.u32)));'),
    ('\tr11.u64 = REX_LOAD_D_U32(REX_R1(l_r1.u32), 80);', '\tr11.u64 = REX_LOAD_D_U32(REX_R1(l_r1.u32), 80);'),  # (the stack itself: left)
    ('\tr11.u64 = (rex_cf0 = REX_LOAD_D_U32(REX_R1(l_r1.u32), 80));', '\tr11.u64 = (rex_cf0 = REX_LOAD_D_U32(REX_R1(l_r1.u32), 80));'),
    ('\tr11.u64 = (rex_cf0 = REX_LOAD_U32(REX_R1(l_r1.u32)));', '\tr11.u64 = (rex_cf0 = REX_LOAD_U32(REX_R1(l_r1.u32)));'),
]
bad = 0
for rule in (r, rn):
    for line, want in CASES:
        got = rule.wide_guard(line, 'v', 'l_r1', None, set())
        if got != want or got.count('(') != got.count(')') or len(rule.WLOAD.findall(line)) != 1:
            bad += 1
            print('FAIL (%s): %s -> %s' % (rule.__name__, line.strip(), got.strip()))
print('codegen_batch9_load_brackets_test: ' + ('ok (%d cases, two rules)' % len(CASES) if not bad else 'FAILED'))
sys.exit(1 if bad else 0)
