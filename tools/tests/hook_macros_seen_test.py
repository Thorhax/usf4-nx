#!/usr/bin/env python3
"""Port 2021 (juiced2-nx, 2026-12-28): the hook list's own macros (RENUT_D3DQUERY_GETDATA_HOOK(sub_X) and the like) are hooks to
tools/hook_bypass_check.py, whose list keeps a hooked function out of the bulk copies (tools/localize_native.py), and to
tools/hook_collisions.py; their definitions and comments are none.
    python tools/tests/hook_macros_seen_test.py
"""
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import hook_bypass_check  # noqa: E402
import hook_collisions  # noqa: E402

STATE = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'd3d', 'hooks', 'state.cpp')
macros = re.findall(r'^#define (RENUT_\w*HOOK\w*)\(subroutine\)', open(STATE, encoding='utf-8').read(), re.M)
bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


check(len(macros) >= 5, f'the hook list defines {len(macros)} macros of its own')
with tempfile.TemporaryDirectory() as d:
    hook_bypass_check.ROOT = d  # (it names a file from there: no path from one drive to another)
    lines = ['#define RENUT_X_HOOK(sub_82900000) nothing', '// RENUT_D3DQUERY_GETDATA_HOOK(sub_82900004);',
             'BANJO_RENUT_HOOK(sub_82800000, f);  // as before']
    lines += [f'{m}(sub_{0x82100000 + 4 * i:08X});' for i, m in enumerate(macros)]
    open(os.path.join(d, 'hooks.cpp'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    want = {'82800000'} | {f'{0x82100000 + 4 * i:08X}' for i in range(len(macros))}
    check(set(hook_bypass_check.hooked(d)) == want, 'hook_bypass_check.hooked: each of them, no comment, no definition')
for m in macros + ['BANJO_RENUT_HOOK', 'BANJO_RENUT_HOOK_RAW']:
    found = hook_collisions.HOOK.search(f'{m}(sub_82100000)')
    check(bool(found) and found.group(1) == m, f'hook_collisions.HOOK: {m}')
sys.exit(1 if bad else 0)
