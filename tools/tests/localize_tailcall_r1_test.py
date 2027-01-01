#!/usr/bin/env python3
"""Port 739 (Project G.E.C.K., 2026-12-11; its Fallout 3 crashed at boot): tools/localize_native.py must write the guest
stack pointer back at a tail call's return. The call-join step (game-code idea 120) moved a line's `ctx.r1 = l_r1;`
onto the join's edges from the whole line, so the return's write-back block lost it too: a copy whose tail call goes to
a by-reference member returned with the member's lowered r1 left in ctx, and its caller's loop walked down the guest
stack. join_split() now gives the join step only what stands in front of the call, and R1_RET writes r1 back at every
tail call's return.
  python tools/tests/localize_tailcall_r1_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import localize_native as ln  # noqa: E402
import tail_calls  # noqa: E402

bad = []


def check(cond, what):
    if not cond:
        bad.append(what)


def move(line, regs):
    """What the join step does to a call line: the stores in front of the call, for these registers, taken away."""
    head, tail = ln.join_split(line)
    for r in regs:
        head = head.replace(f'ctx.{r} = l_{r}; ', '')
    return head + tail


# sub_8220AF98's shape: the hand-over stores r1 and r5, the call, then the return's own write-back block.
tail_call = ('\t{ ctx.r1 = l_r1; ctx.r5 = l_r5; sub_8220AFD0(ctx, base); '
             '{ ctx.r1 = l_r1; ctx.r3 = l_r3; return; } }')
got = move(tail_call, ('r1', 'r5'))
check('sub_8220AFD0(ctx, base); { ctx.r1 = l_r1; ctx.r3 = l_r3; return; }' in got, f'the return kept r1: {got}')
check(not re.search(r'ctx\.r[15] = l_r[15]; .*sub_8220AFD0', got), f'the hand-over moved: {got}')
# With the card run flushed in the return's block.
flushed = ('\t{ ctx.r1 = l_r1; sub_8220AFD0(ctx, base); { ctx.r1 = l_r1; REX_CARD_FLUSH(); return; } }')
check('{ ctx.r1 = l_r1; REX_CARD_FLUSH(); return; }' in move(flushed, ('r1',)), 'a flushed return keeps r1')
# A call without a return on its line: the whole line is the hand-over, as before.
plain = '\tctx.r1 = l_r1; ctx.r5 = l_r5; sub_8220AFD0(ctx, base);'
check(move(plain, ('r1', 'r5')) == '\tsub_8220AFD0(ctx, base);', 'a plain call line moves as before')
# The switch off: the old behaviour (the return's block loses its store too).
saved, ln.JOIN_KEEP_RET = ln.JOIN_KEEP_RET, False
check(ln.join_split(tail_call) == (tail_call, ''), 'JOIN_KEEP_RET=0: as before')
ln.JOIN_KEEP_RET = saved
check(ln.JOIN_KEEP_RET and ln.R1_RET, 'both fixes are on by default')
# The rule and the join step use them.
src = open(os.path.join(ROOT, 'tools', 'localize_native.py'), encoding='utf-8').read()
check("head_, tail_ = join_split(l)" in src and "l = head_ + tail_" in src, 'the join step splits the line')
check("'r1' not in here_ret and RETURN.search(untail(l)) and CALL.search(l):" in src, "a tail call's return writes r1")

# The late tail calls come out again before the copies are made (a second post_codegen.py run on one tree).
first = ('DEFINE_REX_FUNC(sub_82000000) {\n\tctx.r3.s64 = 1;\n\t// b 0x82000100\n\tsub_82000100(ctx, base);\n\treturn;\n'
         '\tif (cr6.eq) {\n\t\t__imp__NtClose(ctx, base);\n\t\treturn;\n\t}\n\tsub_82000200(ctx, base);\n'
         '\tctx.r4.s64 = 2;\n\treturn;\n}\n')
made, n = tail_calls.rewrite(first)
check(n == 2 and made.count('REX_MUSTTAIL') == 2, f'two tail calls made: {n}')
check(tail_calls.restore(made) == (first, 2), 'the tail calls come out as they went in')
check(tail_calls.restore(first) == (first, 0), 'a fresh tree is left alone')
pc = open(os.path.join(ROOT, 'tools', 'post_codegen.py'), encoding='utf-8').read()
out_at, copies_at = pc.find("tool('tail_calls.py'), '--gen', gen, '--restore'"), pc.find("tool('localize_native.py'), '--gen'")
check(0 < out_at < copies_at, 'post_codegen.py takes them out before the copies')

print('localize_tailcall_r1_test:', 'PASS' if not bad else 'FAIL: ' + '; '.join(bad))
sys.exit(1 if bad else 0)
