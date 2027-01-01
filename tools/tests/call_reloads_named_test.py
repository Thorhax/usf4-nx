#!/usr/bin/env python3
"""Port 976 (banjo-nx's sync, 2026-12-19): tools/call_reloads.py sees every call, named functions too.
A small generated tree, on Banjo-Kazooie: Nuts & Bolts' case (sub_82C8AC28 reads 80(r1), calls sub_82C14958 = `li r6,0;
rex_strtoxl(ctx, base); return;` with r4 = r1 + 80, and strtol writes its end pointer through r4; then reads 80(r1) again):
  - the reload after it is NOT forwarded (the named function's write reaches it through sub_82C14958's summary);
  - a call of a name the tree does not define (a host function) ends the records;
  - two calls on one line: the second counts too;
  - a named function that writes nothing still lets a reload through (the speed-up kept);
  - hooked_named(): a named function a hook source names, or whose address is hooked, is hooked;
  - RENUT_CALL_RELOADS_NAMED=0: the old patterns (the strtol reload forwarded: the bug).
  python tools/tests/call_reloads_named_test.py
"""
import os
import re
import subprocess
import sys
import tempfile
import types

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


def fn(name, *body):
    return ['DEFINE_REX_FUNC(%s) {' % name, '\tREX_FUNC_PROLOGUE();'] + ['\t' + l for l in body] + ['}', '']


TREE = (fn('rex_strtoxl', 'REX_STORE_D_U32(ctx.r4.u32, 0, ctx.r3.u32);')        # writes through its r4
        + fn('rex_pure', 'ctx.r3.s64 = 0;')                                     # writes nothing
        + fn('sub_8FF14958', 'ctx.r6.s64 = 0;', 'rex_strtoxl(ctx, base);', 'return;')
        + fn('sub_8FF00000', 'ctx.r3.s64 = 1;')                                 # writes nothing
        # N&B's case: the reload after the strtol call must stay a load
        + fn('sub_8FF8AC28', 'r11.u64 = REX_LOAD_D_U32(ctx.r1.u32, 80);', 'sub_8FF00000(ctx, base);',
             'ctx.r4.s64 = ctx.r1.s64 + 80;', 'sub_8FF14958(ctx, base);', 'r10.u64 = REX_LOAD_D_U32(ctx.r1.u32, 80);')
        # a host function the tree does not define
        + fn('sub_8FF20000', 'r11.u64 = REX_LOAD_D_U32(ctx.r1.u32, 80);', 'sub_8FF00000(ctx, base);',
             'hostThing(ctx, base);', 'r10.u64 = REX_LOAD_D_U32(ctx.r1.u32, 80);')
        # two calls on one line, the second a host function
        + fn('sub_8FF30000', 'r11.u64 = REX_LOAD_D_U32(ctx.r1.u32, 80);', 'sub_8FF00000(ctx, base); hostThing(ctx, base);',
             'r10.u64 = REX_LOAD_D_U32(ctx.r1.u32, 80);')
        # the control: a named function that writes nothing
        + fn('sub_8FF40000', 'r11.u64 = REX_LOAD_D_U32(ctx.r1.u32, 80);', 'rex_pure(ctx, base);',
             'r10.u64 = REX_LOAD_D_U32(ctx.r1.u32, 80);'))


def run(named):
    d = tempfile.mkdtemp(prefix='call_reloads_named_')
    open(os.path.join(d, 'x_recomp.0.cpp'), 'w', newline='\n').write('\n'.join(TREE))
    open(os.path.join(d, 'x_pch.h'), 'w', newline='\n').write('#pragma once\n')
    env = dict(os.environ)
    env.pop('RENUT_CALL_RELOADS_NAMED', None)
    if named is not None:
        env['RENUT_CALL_RELOADS_NAMED'] = named
    r = subprocess.run([sys.executable, os.path.join(TOOLS, 'call_reloads.py'), '--gen', d], env=env,
                       capture_output=True, text=True)
    check(r.returncode == 0, 'call_reloads.py ran: ' + r.stderr[-300:])
    text = open(os.path.join(d, 'x_recomp.0.cpp')).read()
    out = {}
    for m in re.finditer(r'DEFINE_REX_FUNC\((\w+)\) \{(.*?)\n\}', text, re.S):
        out[m.group(1)] = 'REX_CALL_FWD_U32' in m.group(2)
    return out


got = run(None)
check(got.get('sub_8FF8AC28') is False, "N&B's case: the reload after the strtol call is not forwarded")
check(got.get('sub_8FF20000') is False, 'a host function (not defined in the tree) ends the records')
check(got.get('sub_8FF30000') is False, 'two calls on one line: the second counts')
check(got.get('sub_8FF40000') is True, 'a named function that writes nothing lets the reload through')

old = run('0')
check(old.get('sub_8FF8AC28') is True, 'RENUT_CALL_RELOADS_NAMED=0: the old patterns (the strtol reload forwarded)')
check(old.get('sub_8FF40000') is False, 'RENUT_CALL_RELOADS_NAMED=0: a named call is no call (nothing crossed)')

# hooked_named(): by a source naming it, and by its hooked address
os.environ.pop('RENUT_CALL_RELOADS_NAMED', None)
import importlib
import call_reloads
importlib.reload(call_reloads)
d = tempfile.mkdtemp(prefix='call_reloads_hooked_')
p = os.path.join(d, 'x_recomp.0.cpp')
open(p, 'w', newline='\n').write('\n'.join(fn('rex_hooked') + fn('rex_by_address') + fn('rex_free') + fn('sub_8FF50000')))
open(os.path.join(d, 'x_init.cpp'), 'w', newline='\n').write(
    '\t{ 0x8FF60000, rex_by_address },\n\t{ 0x8FF70000, rex_free },\n\t{ 0x8FF50000, sub_8FF50000 },\n')
src = os.path.join(d, 'hooks.cpp')
open(src, 'w', newline='\n').write('// rex_free is only named in a comment\nREX_HOOK_RAW(rex_hooked) { }\n')
fake = types.SimpleNamespace(names_only=lambda path: False, SOURCES=[src], CODE_SUFFIXES=('.cpp', '.h'),
                             CodeOnly=lambda t: re.sub(r'//[^\n]*', ' ', t))
h = call_reloads.hooked_named(d, [p], {'sub_8FF60000'}, fake)
check(h == {'rex_hooked', 'rex_by_address'}, f'hooked_named: by a source and by address, not by a comment (got {sorted(h)})')

print('call_reloads_named_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
