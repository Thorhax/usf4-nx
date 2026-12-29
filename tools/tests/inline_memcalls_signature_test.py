#!/usr/bin/env python3
"""renut-ultimate (2026-12-09, game-code idea 59): tools/inline_memcalls.py finds the C runtime's memcpy and memset by
their first instructions (branch targets taken from the function's start), wherever the game's image put them, and
nothing else.
  python tools/tests/inline_memcalls_signature_test.py
"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import inline_memcalls as im  # noqa: E402

failures = 0


def body(addr, sig):
    out = ['DEFINE_REX_FUNC(sub_%08X) {' % addr]
    for ins in sig:
        op, _, args = ins.partition(' ')
        # back to absolute targets, as the generator writes them
        if args.startswith('+0x') or ',+0x' in args:
            head, _, off = args.rpartition('+0x')
            args = head + '0x%08x' % (addr + int(off, 16))
        out.append('\t// %s %s' % (op, args) if args else '\t// %s' % op)
        out.append('\tctx.r0.u64 = 0;')
    out.append('}')
    return '\n'.join(out)


tmp = tempfile.mkdtemp()
try:
    changed = list(im.SIG_MEMSET)
    changed[3] = 'b +0x20'  # one branch elsewhere: not the routine
    text = '\n'.join([body(0x827E6F50, im.SIG_MEMCPY), body(0x82C116F0, im.SIG_MEMSET), body(0x82000100, changed),
                      body(0x82000200, im.SIG_MEMCPY[:-1] + ['mtctr r7'])])
    open(os.path.join(tmp, 'renut_recomp.0.cpp'), 'w', encoding='utf-8').write(text)
    mc, ms = im.find_by_signature(tmp)
    if mc != {'827E6F50'}:
        failures += 1
        print('FAIL: memcpy found', mc)
    if ms != {'82C116F0'}:
        failures += 1
        print('FAIL: memset found', ms)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print('inline_memcalls_signature_test: %s' % ('OK' if failures == 0 else '%d FAILED' % failures))
sys.exit(1 if failures else 0)
