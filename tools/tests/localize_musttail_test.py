#!/usr/bin/env python3
"""Port 623 (f3-nx v1.0.2): tools/localize_native.py's untail() writes a generated tail call,
`REX_MUSTTAIL return sub_X(ctx, base);`, as a call and a return, `{ sub_X(ctx, base); return; }`, so the copy's call rule
(CALL) and return rule (RETURN) each see a statement of their own. Checks the forms the generator writes (a direct call,
an indirect call, the body of a one-line `if`), that other lines are left alone, and that the two rules then match.
  python tools/tests/localize_musttail_test.py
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


cases = [
    ('\tREX_MUSTTAIL return sub_8269A600(ctx, base);', '\t{ sub_8269A600(ctx, base); return; }'),
    ('\tREX_MUSTTAIL return __imp__sub_82423920(ctx, base);', '\t{ __imp__sub_82423920(ctx, base); return; }'),
    ('\tif (ctx.cr6.eq) REX_MUSTTAIL return sub_82000000(ctx, base);',
     '\tif (ctx.cr6.eq) { sub_82000000(ctx, base); return; }'),
    ('\tREX_MUSTTAIL return REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);', '\t{ REX_CALL_INDIRECT_FUNC(ctx.ctr.u32); return; }'),
    ('\tsub_82000000(ctx, base);', '\tsub_82000000(ctx, base);'),  # not a tail call: as it is
    ('\treturn;', '\treturn;'),
    ('\t// REX_MUSTTAIL in a comment', '\t// REX_MUSTTAIL in a comment'),
]
for line, want in cases:
    got = ln.untail(line)
    check(got == want, f'untail({line!r}) = {got!r}, want {want!r}')

# After untail the call rule finds the call as a statement and the return rule a bare return.
out = ln.untail('\tREX_MUSTTAIL return sub_8269A600(ctx, base);')
check(ln.CALL.search(out) is not None, 'CALL finds the call after untail')
check(ln.RETURN.search(out) is not None, 'RETURN finds the return after untail')
check('REX_MUSTTAIL' not in out, 'no REX_MUSTTAIL left')

# The switch off (RENUT_LOCALIZE_MUSTTAIL=0): the line as it is.
saved = ln.MUSTTAIL
ln.MUSTTAIL = False
check(ln.untail(cases[0][0]) == cases[0][0], 'MUSTTAIL off: the line as it is')
ln.MUSTTAIL = saved

print('localize_musttail_test:', 'PASS' if not failures else f'{failures} FAILED')
sys.exit(1 if failures else 0)
