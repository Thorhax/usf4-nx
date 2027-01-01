#!/usr/bin/env python3
"""Port 813 (mua-nx 53c8f885): tools/localize_native.py's write-back fixes.
  - an exit "{ stores; { REX_CARD_FLUSH_G(); return; } }" (port 709's inline card mark) loses its stores and keeps the flush
    and the return (unleaf_numbered);
  - a label right above a shared-return label carries paths no goto edge names: shared_returns moves no write-backs there
    (before: it moved them onto the two goto edges and the third path, through the upper label, never wrote them back);
  - with LOCALIZE_MUA_FIXES=0 (ln.MUA_FIXES = False) the earlier rules are back.
  python tools/tests/localize_mua_fixes_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import localize_native as ln  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


exit_line = '\t{ REX_LEAF_STORE(l_r3, r3); { REX_CARD_FLUSH_G(); return; } }'
pairs = [(0, '\tREX_LEAF_LOCAL(PPCRegister, l_r3, r3);'), (1, '\tl_r3 = 5;'), (2, exit_line)]
for on in (True, False):
    ln.MUA_FIXES = on
    try:
        out = ln.unleaf_numbered(list(pairs))
        text = [t for _, t in out]
        if on:
            check(text == ['\tctx.r3 = 5;', '\t{ REX_CARD_FLUSH_G(); return; }'], 'card flush exit: stores gone, flush and return kept: %r' % text)
    except SystemExit:
        check(not on, 'the earlier rule does not know the card flush form (it stops)')
ln.MUA_FIXES = True

lines = ['\tgoto loc_82000020;',        # 0: edge A
         '\tgoto loc_82000020;',        # 1: edge B
         'loc_82000010:',               # 2: the label right above
         'loc_82000020:',               # 3: the shared label
         '\treturn;']                   # 4
R3, R4 = frozenset({'r3'}), frozenset({'r4'})
outs = [R3, R4, R3 | R4, R3 | R4, R3 | R4]
dirty = [R3, R4, R3 | R4, R3 | R4, R3 | R4]
writes = [set() for _ in lines]
for on in (True, False):
    ln.MUA_FIXES = on
    at_return, on_edge = ln.shared_returns(lines, dirty, writes, outs)
    if on:
        check(not at_return and not on_edge, 'label above: no moved write-backs: %r %r' % (at_return, on_edge))
    else:
        check(bool(on_edge), 'earlier rule: the goto edges got write-backs')
ln.MUA_FIXES = True

# no label above: the earlier behaviour stays (the fall-through line is an edge)
lines2 = ['\tgoto loc_82000020;', '\tx = 1;', 'loc_82000020:', '\treturn;']
outs2 = [R3, R4, R3 | R4, R3 | R4]
dirty2 = [R3, R4, R3 | R4, R3 | R4]
at_return, on_edge = ln.shared_returns(lines2, dirty2, [set() for _ in lines2], outs2)
check(bool(on_edge), 'no label above: write-backs still moved onto the edges')

print('localize_mua_fixes_test: %s' % ('ok' if not failures else '%d FAILED' % failures))
sys.exit(1 if failures else 0)
