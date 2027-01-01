#!/usr/bin/env python3
"""Port 973 (spacemarine-nx 5b0e4333): tools/store_cards.py takes a D-form store through a register that an earlier line of
the same straight line set to r1 (with or without a constant) as a stack store: no card. Anything else keeps its card.
SPACEMARINE_CARDS_DFORM_DERIVED=0 (sc.DFORM_DERIVED) gives the stores their cards again, and the bare `mr r31, r1` is not
taken then.
  python tools/tests/store_cards_dform_derived_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import store_cards as sc  # noqa: E402

failures = 0


def run(text):
    lines = text.split('\n')
    sc._frame = sc.frame_pointers(lines)
    counts = {k: 0 for k in ('REX_STORE_D', 'REX_STORE', 'REX_STVLX', 'REX_STVRX', 'REX_MM_STORE', 'BANJO_HOT',
                             'vector', 'dcbz', 'cas', 'stack')}
    return '\n'.join(sc.apply_line(lines, k, counts) for k in range(len(lines)))


def check(name, text, carded, plain):
    global failures
    out = run(text)
    for s in carded:
        if s + '_C(' not in out:
            failures += 1
            print('FAIL (%s): expected a card on %s' % (name, s))
    for s in plain:
        if s + '_C(' in out:
            failures += 1
            print('FAIL (%s): expected no card on %s' % (name, s))


# r5 is written twice (the first from r30), so it is no frame pointer (idea 8: written once): only the straight-line rule
# of this port can take it
HEAD = 'DEFINE_REX_FUNC(sub_82000000) {\n\tPPCRegister r5{};\n\tPPCRegister r30{};\n\tr5.s64 = r30.s64;\n'
ST = 'REX_STORE_D_U32'

# r5 = r1 + 80 two lines up, then a D-form store through it: the stack
check('plus constant', HEAD + '\t// addi r5,r1,80\n\tr5.s64 = r1.s64 + 80;\n\tctx.r4.u64 = 1;\n'
      '\tREX_STORE_D_U32(r5.u32, 8, r30.u32);\n}\n', [], [ST])
# mr r5, r1: no constant
check('bare', HEAD + '\tr5.u64 = r1.u64;\n\tREX_STORE_D_U32(r5.u32, 8, r30.u32);\n}\n', [], [ST])
# a copy's name for r1
check('copy', HEAD + '\tr5.u64 = l_r1.u64 + -64;\n\tBANJO_HOT_STORE_D_U32(r5.u32, 8, r30.u32);\n}\n', [],
      ['BANJO_HOT_STORE_D_U32'])
# set from another register: not known
check('other', HEAD + '\tr5.s64 = r30.s64 + 80;\n\tREX_STORE_D_U32(r5.u32, 8, r30.u32);\n}\n', [ST], [])
# written again from another register between: not known
check('rewritten', HEAD + '\tr5.s64 = r1.s64 + 80;\n\tr5.s64 = r30.s64 + 4;\n\tREX_STORE_D_U32(r5.u32, 8, r30.u32);\n}\n',
      [ST], [])
# a label or a call between: the scan stops
check('label', HEAD + '\tr5.s64 = r1.s64 + 80;\nloc_82000010:\n\tREX_STORE_D_U32(r5.u32, 8, r30.u32);\n}\n', [ST], [])
check('call', HEAD + '\tr5.s64 = r1.s64 + 80;\n\tsub_82000100(ctx, base);\n\tREX_STORE_D_U32(r5.u32, 8, r30.u32);\n}\n',
      [ST], [])
# two registers in the address: not one derived register
check('two registers', HEAD + '\tr5.s64 = r1.s64 + 80;\n\tREX_STORE_U32(r5.u32 + r30.u32, r30.u32);\n}\n',
      ['REX_STORE_U32'], [])
# r1 itself is the stack, as before
check('r1', HEAD + '\tREX_STORE_D_U32(r1.u32, 8, r30.u32);\n}\n', [], [ST])

# the switch: the D-form store keeps its card, and the bare form is not taken
sc.DFORM_DERIVED = False
check('off, plus constant', HEAD + '\tr5.s64 = r1.s64 + 80;\n\tREX_STORE_D_U32(r5.u32, 8, r30.u32);\n}\n', [ST], [])
check('off, bare', HEAD + '\tr5.u64 = r1.u64;\n\tREX_STORE_D_U32(r5.u32, 8, r30.u32);\n}\n', [ST], [])
sc.DFORM_DERIVED = True
# with the scan off (SASRT_CARDS_STACK_DERIVED=0) the new rule is off too
sc.STACK_DERIVED = False
check('no stack derived', HEAD + '\tr5.s64 = r1.s64 + 80;\n\tREX_STORE_D_U32(r5.u32, 8, r30.u32);\n}\n', [ST], [])
sc.STACK_DERIVED = True

print('store_cards_dform_derived_test: %s' % ('OK' if failures == 0 else '%d FAILED' % failures))
sys.exit(1 if failures else 0)
