"""Game-code idea 93 (tools/lr_preserve.py): a link-register write-back is proven when the callees in between preserve
ctx.lr; a call the proof cannot follow (an indirect call, a promoted call's indirect fallback) breaks it without the
assumption and keeps it with it; tools/post_codegen.py runs the proof, checked, before the copies.

    python tools/tests/lr_preserve_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import leaf_dead_stores as lds  # noqa: E402
import dead_ctx_defs as dcd  # noqa: E402
import lr_preserve as lp  # noqa: E402


def body(call_line, call_comment='bl 0x82000100'):
    return ['\t// mflr r12',
            '\tREX_LR_READ(ctx.r12);',
            '\t// stw r12,-8(r1)',
            '\tREX_DEAD_LR_SAVE(REX_STORE_D_U32(ctx.r1.u32, -8, ctx.r12.u32));',
            '\t// ' + call_comment,
            '\t' + call_line,
            '\t// lwz r12,-8(r1)',
            '\tctx.r12.u64 = REX_LOAD_D_U32(ctx.r1.u32, -8);',
            '\t// mtlr r12',
            '\tREX_LR_WRITE(ctx.r12);',
            '\t// blr',
            '\treturn;']


def proven(lines, pres, assume):
    lds.load_mid_asm_hooks(None) if lds.MID_ASM_HOOKS is None else None
    nodes = lds.parse_function(lines)
    ok, p, u = lp.flow(nodes, lp.instructions(lines), dcd.chunks_of(lines), pres, assume)
    return ok, bool(p), bool(u)


def main():
    bad = []
    direct = body('__imp__sub_82000100(ctx, base);')  # (the tree's plain direct call; sub_X goes through a hook)
    if proven(direct, lambda x: True, False) != (True, True, False):
        bad.append('a direct call of a preserving callee: not proven')
    if proven(direct, lambda x: False, False)[1]:
        bad.append('a direct call of a callee that does not preserve: proven')
    hooked = body('sub_82000100(ctx, base);')
    if proven(hooked, lambda x: True, False)[1] or not proven(hooked, lambda x: True, True)[1]:
        bad.append('a call through a hook: proven without the assumption, or not with it')
    indirect = body('REX_CALL_INDIRECT_FUNC_AT(0x82000000, 0, ctr.u32);', 'bctrl')
    if proven(indirect, lambda x: True, False)[1]:
        bad.append('an indirect call without the assumption: proven')
    if not proven(indirect, lambda x: True, True)[1]:
        bad.append('an indirect call with the assumption: not proven')
    promoted = body('if (REX_PROMOTED_IS(ctr.u32, 0x82000100u)) [[likely]] { REX_PROMOTED_CALL(0x82000100, sub_82000100); '
                    'sub_82000100(ctx, base); } else { REX_CALL_INDIRECT_FUNC_AT(0x82000000, 0, ctr.u32); }', 'bctrl')
    if proven(promoted, lambda x: True, False)[1]:
        bad.append('a promoted call\'s indirect fallback ignored without the assumption')
    pc = open(os.path.join(ROOT, 'tools', 'post_codegen.py'), encoding='utf-8').read()
    at = pc.index("'--assume-indirect', '--validate-indirect', IMAGE, '--rewrite'")
    if not at < pc.index("run(tool('localize_native.py'), '--gen', gen, '--list', '--bulk')") or \
            not pc.index("run(tool('stack_stores.py'), '--gen', gen, '--image', IMAGE)") < at < \
            pc.index("run(tool('reg_liveness.py'), '--gen', gen, '--image', IMAGE)"):
        bad.append('the proof is not run before the stamped steps and the copies')
    if bad:
        sys.exit('FAIL: ' + '; '.join(bad))
    print('lr_preserve_test: OK')


if __name__ == '__main__':
    main()
