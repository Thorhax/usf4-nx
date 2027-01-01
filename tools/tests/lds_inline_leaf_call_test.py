#!/usr/bin/env python3
"""renut-ultimate (2026-12-10, the blacklight_reswitch audit): tools/inline_leaves.py's `REX_INL(sub_X)(ctx, base);` is
a call of sub_X for the register analyses (leaf_dead_stores.parse_function, shared by dead_ctx_defs.py, reg_liveness.py,
lr_preserve.py and r1_preserve.py). Before, it was no call on a finished tree, so a `lis r4,1` the leaf reads could be
dropped as dead. Run: python tools/tests/lds_inline_leaf_call_test.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import leaf_dead_stores as lds  # noqa: E402


def main():
    bad = []
    for text, want in (('\tREX_INL(sub_824266F0)(ctx, base); REX_R1_KEEP();', ('824266F0', None)),
                       ('\tsub_824266F0(ctx, base);', ('824266F0', None)),
                       ('\t__imp__sub_824266F0(ctx, base);', ('824266F0', '__imp__')),
                       ('\tREX_MEMCPY_CONST(8, sub_824266F0(ctx, base));', ('824266F0', None))):
        m = lds.CALL.search(text)
        if not m or (m.group(2), m.group(1)) != want:
            bad.append('%r: %s' % (text, m.groups() if m else None))
    for text in ('\tFOO(sub_824266F0)(ctx, base);', '\tsub_824266F0(ctx);'):
        if lds.CALL.search(text):
            bad.append('%r matched' % text)
    lines = ['\t// lis r4,1', '\tctx.r4.s64 = 65536;', '\t// bl 0x82000100',
             '\tREX_INL(sub_82000100)(ctx, base);', '\t// blr', '\treturn;']
    try:
        nodes = lds.parse_function(lines)
        calls = [n.call for n in nodes if getattr(n, 'call', None) and n.call[0] == 0x82000100]
        if not calls:
            bad.append('parse_function: no call node for the REX_INL line')
        elif not calls[0][1]:
            bad.append('parse_function: the REX_INL call is not a known call (it runs the leaf own body)')
    except Exception as e:  # (the parser's input form changed: say so)
        bad.append('parse_function failed on the sample: %s' % e)
    if bad:
        sys.exit('FAIL:\n  ' + '\n  '.join(bad))
    print('lds_inline_leaf_call_test: OK')


if __name__ == '__main__':
    main()
