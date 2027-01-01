#!/usr/bin/env python3
"""Port 1225: tools/check_inlined_args.py names a call of an inlined leaf whose argument's definition was taken out, and no other.
  python tools/tests/check_inlined_args_test.py"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import check_inlined_args as c  # noqa: E402

LEAF = '''DEFINE_REX_FUNC(sub_82000100) {
\t// stw r4,0(r3)
\tREX_STORE_D_U32(ctx.r3.u32, 0, ctx.r4.u32);
\t// li r5,0
\tctx.r5.u64 = 0;
\t// lfs f0,0(r5)
\tctx.f0.f64 = double(REX_LOAD_D_F32(ctx.r5.u32, 0));
\tREX_DEAD_DEF(r6, ctx.r6.u64 = 1);
}'''.split('\n')
CALL = '\tREX_INL(sub_82000100)(ctx, base); REX_R1_KEEP();'
DEAD3, DEAD5 = '\tREX_DEAD_DEF(r3, ctx.r3.u64 = r31.u64);', '\tREX_DEAD_DEF(r5, ctx.r5.u64 = r31.u64);'
bad = []


def lost(*body):
    return c.check({'leaf': LEAF, 'caller': ['DEFINE_REX_FUNC(sub_82000200) {', *body, CALL, '}']})


def check(name, ok, seen=''):
    print('%-72s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


check('what the leaf reads before it sets it', c.reads_first(LEAF[1:-1]) == {'r3', 'r4'}, c.reads_first(LEAF[1:-1]))
# `rotlwi. r7,r4,0` whose number nobody reads: the line names the register it no longer sets, and reads only r4
RECORD = '\tREX_DEAD_REC(r7, ctx.r7.u64 = __builtin_rotateleft32(ctx.r4.u32, 0), rex_dead.u64 = __builtin_rotateleft32(ctx.r4.u32, 0), cr0.compare<int32_t>(rex_dead.s32, 0, xer));'
check('a dead result with its record bit: what it reads, not what it set', c.reads_first([RECORD]) == {'r4'}, c.reads_first([RECORD]))
DEADREC = RECORD.replace('ctx.r4', 'r31').replace('r7', 'r3')
check('an argument lost in that form', len(lost(DEADREC)[0]) == 1, lost(DEADREC))
check('its argument lost', lost(DEAD3) == ([('caller', 3, 'sub_82000100', 'r3')], 1), lost(DEAD3))
check('defined again behind it', lost(DEAD3, '\tctx.r3.u64 = r30.u64;') == ([], 1))
check('half of it again: still lost', len(lost(DEAD3, '\tctx.r3.u32 = 5;')[0]) == 1)
check('a register the leaf sets itself', lost(DEAD5) == ([], 1))
check('in front of a label or another call: not told from here',
      lost(DEAD3, 'loc_82000210:') == ([], 1) and lost(DEAD3, '\t__imp__sub_82000300(ctx, base);') == ([], 1))
with tempfile.TemporaryDirectory() as tmp:
    for name, body, rc in (('good', '\tctx.r3.u64 = r31.u64;', 0), ('bad', DEAD3, 1)):
        with open(os.path.join(tmp, 'game_recomp.0.cpp'), 'w') as f:
            f.write('\n'.join(LEAF + ['DEFINE_REX_FUNC(sub_82000200) {', body, CALL, '}', '']))
        p = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'check_inlined_args.py'), '--gen', tmp], capture_output=True, text=True)
        check('the tool on a %s tree ends with %d' % (name, rc), p.returncode == rc and '1 calls' in p.stdout, p.stdout + p.stderr)
post = open(os.path.join(ROOT, 'tools', 'post_codegen.py'), encoding='utf-8').read()
check('post_codegen asks after its last step', post.index("tool('codegen_batch8.py')") < post.index("tool('check_inlined_args.py')")
      < post.index('codegen_stamp.note('))
print('check_inlined_args_test: %s' % ('WRONG: ' + ', '.join(bad) if bad else 'all ok'))
sys.exit(1 if bad else 0)
