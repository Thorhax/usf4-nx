#!/usr/bin/env python3
"""Port 1039 (clos2-nx and burnout-nx, 2026-12-25): three places where an analysis took something known for "reads every register" or
"may leave any mode": fres / frsqrte / nand and nine vector forms, an indirect call of a constant target, the save / restore helpers
in flush_mode_flow. And what stays: an empty list for r1_local means every function (app/config/r1_local_choice.json is `{}`).
    python tools/tests/liveness_more_forms_test.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import leaf_dead_stores as lds  # noqa: E402
import reg_liveness as rl  # noqa: E402
import flush_mode_flow as fm  # noqa: E402

bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


F, R, V = rl.F, rl.R, rl.V
for mn, ops, wrote, read in (('fres', 'f1,f2', F(1), F(2)), ('frsqrte', 'f0,f13', F(0), F(13)), ('nand', 'r3,r4,r5', R(3), R(4) | R(5)),
                             ('vrfip128', 'v5,v6', V(5), V(6)), ('vrfip', 'v5,v6', V(5), V(6)), ('vlogefp', 'v1,v2', V(1), V(2)),
                             ('vexptefp', 'v1,v2', V(1), V(2)), ('vsubuwm', 'v3,v4,v5', V(3), V(4) | V(5)),
                             ('vsro128', 'v64,v65,v66', V(64), V(65) | V(66)), ('vslo', 'v3,v4,v5', V(3), V(4) | V(5))):
    check(rl.defuse(mn, ops) == (wrote, read), '%s %s writes and reads its operands only' % (mn, ops))
check(lds.defuse('fres', 'f1,f2') == (lds.F(1), lds.F(2)), 'leaf_dead_stores: fres the same')
check(rl.defuse('vrlimi128', 'v5,v6,2,2')[1] & V(5), 'vrlimi128 still reads its destination')
off = subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, %r); import leaf_dead_stores as l, reg_liveness as r;'
                      'print(l.defuse("fres", "f1,f2")[1] == l.ALL, "vlogefp" in r.VPURE)' % os.path.join(ROOT, 'tools')],
                     env=dict(os.environ, RENUT_LIVENESS_MORE_FORMS='0'), capture_output=True, text=True)
check(off.stdout.split() == ['True', 'False'], 'RENUT_LIVENESS_MORE_FORMS=0: as before' + off.stderr[-300:])

# An indirect call of a constant target (node.hook, node.indirect off): the assumption lowers its reads, and what its target reads
# on entry still counts (the target's address is taken).
def nodes(*what):
    out = []
    for use, defn in what:
        n = rl.NodeX(use, defn)
        n.own = use
        out.append(n)
    for i, n in enumerate(out):
        n.succ = [i + 1] if i + 1 < len(out) else []
    return out


scratch = V(5)
site = nodes((0, 0))
site[0].call, site[0].hook = (0x82000100, False), True
parsed = {0x82000000: site, 0x82000100: nodes((R(3), 0))}


def exposed():
    out = {}
    for a, ns in parsed.items():
        m = 0
        for n, s in zip(ns, rl.lds_forward(ns)):
            m |= n.use & s
        out[a] = m
    return out


held, ue, _ = rl.settle_indirect_assumption(parsed, {0x82000000, 0x82000100}, exposed, scratch, [rl.HOOK_USE])
check(held == scratch and not ue[0x82000000] & scratch, 'a constant-target call no longer keeps every register read')
parsed[0x82000100] = nodes((scratch, 0))
held, ue, _ = rl.settle_indirect_assumption(parsed, {0x82000000, 0x82000100}, exposed, scratch, [rl.HOOK_USE])
check(held == 0 and ue[0x82000000] & scratch, 'its target reads the register on entry: the assumption ends, the call reads it')
chain = nodes((0, 0), (V(5), 0))
chain[0].call = (0x82000300, True)
loop = nodes((0, 0), (0, 0))
loop[0].call, loop[1].call = (0x82000200, True), (0x82000400, True)
calls = {0x82000200: nodes((0, 0)), 0x82000300: loop, 0x82000400: nodes((V(5), 0))}
calls[0x82000200][0].call = (0x82000300, True)
check(rl.why_read(calls, {a: V(5) for a in calls}, next(b for b in range(rl.NBITS) if V(5) >> b & 1), 0x82000200) ==
      ['82000200', '82000300', '82000400', 'node 0'], 'why_read gets out of a loop of calls to the instruction')

# flush_mode_flow: a call of a helper with a known summary keeps the mode; a hooked one, or the switch off, does not.
BODY = ['\t' + fm.ENABLE, '\t__restgprlr_29(ctx, base);', '\t' + fm.ENABLE, '\treturn;']


def second_known(hooked, summaries):
    fm.HOOKED_HELPERS = hooked
    flow = fm.Flow(BODY)
    return flow.run(fm.UNKNOWN, summaries)[0][2] == fm.ON


KEEPS = {'__restgprlr_29': fm.KEEP}
check(second_known(set(), KEEPS), 'the mode stays across __restgprlr_29')
check(not second_known({'__restgprlr_29'}, KEEPS), 'not when a hook replaces it')
check(not second_known(set(), {}), 'not without a summary')
check(not second_known(None, KEEPS), 'not with RENUT_FLUSH_HELPERS=0')
check(fm.direct_callee('__imp__sub_82000000(ctx, base);') == 'sub_82000000', 'a direct call as before')

# r1_local --only-file with an empty list: every function (burnout-nx's `only is not None` turned the step off for Katamari).
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, 'x_recomp.0.cpp')
    text = ('DEFINE_REX_FUNC(sub_82000000) {\n\tREX_FUNC_PROLOGUE();\n\tuint32_t ea{};\n\t// stwu r1,-112(r1)\n\tea = -112 + ctx.r1.u32;\n'
            '\tREX_STORE_U32(ea, ctx.r1.u32);\n\tctx.r1.u32 = ea;\n\t// stw r3,80(r1)\n\tREX_STORE_U32(ctx.r1.u32 + 80, ctx.r3.u32);\n'
            '\t// bl 0x82000000\n\t__imp__sub_82000000(ctx, base);\n\t// lwz r4,80(r1)\n\tctx.r4.u64 = REX_LOAD_U32(ctx.r1.u32 + 80);\n\t// addi r1,r1,112\n'
            '\tctx.r1.s64 = ctx.r1.s64 + 112;\n\t// blr \n\treturn;\n}\n')
    results = []
    for names in ('[]', '["sub_82000000"]'):
        open(path, 'w', newline='\n').write(text)
        open(os.path.join(d, 'x_pch.h'), 'w').write(
            '// rexglue ports: dead stack-frame traffic (tools/frame_traffic.py)\n')
        open(os.path.join(d, 'only.json'), 'w').write(names)
        proof = os.path.join(d, 'proof.json')
        open(proof, 'w').write('{"preserving": ["sub_82000000"], "delta": [], "not": []}')
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'r1_local.py'), '--gen', d, '--only-file',
                            os.path.join(d, 'only.json'), '--proof-strict', proof, '--proof-assumed', proof], capture_output=True, text=True)
        results.append((r.returncode, open(path).read() == text, (r.stdout + r.stderr)[-200:]))
    check(results[0][:2] == (0, False), 'r1_local: an empty list means every function %s' % (results[0],))
    check(results[1][:2] == (0, False), 'r1_local: with its name on the list the function is changed')
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
