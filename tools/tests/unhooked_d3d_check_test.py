#!/usr/bin/env python3
"""tools/unhooked_d3d_check.py (port 772): the two XDKs' forms found, near misses not, and a binding seen wherever it is written.

    python tools/tests/unhooked_d3d_check_test.py
"""
import os
import subprocess
import sys
import tempfile

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, TOOLS)
import unhooked_d3d_check as u  # noqa: E402

bad = 0


def check(what, ok):
    global bad
    print(('ok      ' if ok else 'FAILED  ') + what)
    bad += not ok


# the function's instructions, from the instructions' meaning; the offsets are the XDK's
def form(count, elements, size=12):
    return ['mflr r12', 'bl 0x82001000', 'stwu r1,-112(r1)', 'lwz r31,%d(r3)' % count, 'mr r30,r4', 'lwz r29,0(r5)', 'mr r11,r31',
            'cmplw cr6,r31,r29', 'blt cr6,0x82000228', 'mr r11,r29', 'addi r10,r31,1', 'cmplwi cr6,r30,0', 'stw r10,0(r5)', 'beq cr6,0x82000278',
            'addi r4,r3,%d' % elements, 'mulli r5,r11,%d' % size, 'mr r3,r30', 'bl 0x82001100', 'cmplw cr6,r29,r31', 'ble cr6,0x82000278',
            'lis r11,-32241', 'mulli r10,r31,%d' % size, 'addi r11,r11,-32504', 'add r10,r10,r30', 'lwz r9,0(r11)', 'stw r9,0(r10)',
            'addi r1,r1,112', 'b 0x82001200']


check('XDK 2.0.2099', u.get_declaration(form(8, 36)) == (8, 36))
check('XDK 2.0.11164', u.get_declaration(form(24, 52)) == (24, 52))
check('elements of another size', u.get_declaration(form(24, 52, 8)) is None)
check('elements elsewhere', u.get_declaration(form(24, 56)) is None)
check('the count not given back', u.get_declaration([c for c in form(24, 52) if c != 'stw r10,0(r5)']) is None)
check('a short function', u.get_declaration(['lwz r3,24(r3)', 'blr']) is None)
check('an empty one', u.get_declaration([]) is None)


def text(name, code):
    return 'DEFINE_REX_FUNC(%s) {\n\tREX_FUNC_PROLOGUE();\n' % name + ''.join('\t// %s\n\tctx.r3.u64 = 0;\n' % c for c in code) + '}\n\n'


def run(gen, hooks, *more):
    p = subprocess.run([sys.executable, os.path.join(TOOLS, 'unhooked_d3d_check.py'), '--gen', gen, '--hooks', hooks, *more], capture_output=True, text=True)
    return p.returncode, p.stdout


with tempfile.TemporaryDirectory() as t:
    gen, hooks = os.path.join(t, 'gen'), os.path.join(t, 'src', 'd3d')
    os.makedirs(gen)
    os.makedirs(hooks)

    def write(path, s):
        open(path, 'w', encoding='utf-8', newline='').write(s)

    write(os.path.join(gen, 'renut_recomp.0.cpp'), text('sub_82000200', form(24, 52)) +
          'DEFINE_REX_FUNC(sub_82000400) {\n\t// bl 0x82000200\n\tsub_82000200(ctx, base);\n\t// blr\n}\n')
    # the base's own file: the hook's body, and its binding only in a comment
    write(os.path.join(hooks, 'shader.cpp'), '//   BANJO_RENUT_HOOK(sub_82000200, D3DVertexDeclaration_GetDeclaration_hook);\n')
    code, out = run(gen, os.path.join(t, 'src'))
    check('linked and not bound: said, with its address and callers', code == 0 and 'WARNING' in out and 'sub_82000200, 1 direct calls' in out)
    check('the line to add', 'BANJO_RENUT_HOOK(sub_82000200, D3DVertexDeclaration_GetDeclaration_hook);' in out)
    check('--strict fails', run(gen, os.path.join(t, 'src'), '--strict')[0] == 1)
    for macro in ('BANJO_RENUT_UNHOOKED_HOOK', 'BANJO_HOT_HOOK', 'BANJO_D3D_CENSUS_HOOK', 'if (BANJO_RENUT_HOOK_RUNS'):
        write(os.path.join(hooks, 'game.cpp'), macro + '(sub_82000200, D3DVertexDeclaration_GetDeclaration_hook);\n')
        check(macro + ' is no binding', run(gen, os.path.join(t, 'src'), '--strict')[0] == 1)
    for macro in ('BANJO_RENUT_HOOK_SHARED', 'BANJO_RENUT_HOOK_RAW', 'REX_HOOK'):
        write(os.path.join(hooks, 'game.cpp'), macro + '(sub_82000200, D3DVertexDeclaration_GetDeclaration_hook);\n')
        check(macro + ' is one', run(gen, os.path.join(t, 'src'), '--strict')[0] == 0)
    write(os.path.join(hooks, 'game.cpp'), 'BANJO_RENUT_HOOK(sub_82000200, D3DVertexDeclaration_GetDeclaration_hook);  // bound\n')
    code, out = run(gen, os.path.join(t, 'src'), '--strict')
    check('bound: quiet', code == 0 and 'WARNING' not in out and 'hooked' in out)
    write(os.path.join(gen, 'renut_recomp.0.cpp'), text('sub_82000200', ['li r3,1', 'blr']))
    code, out = run(gen, os.path.join(t, 'src'), '--strict')
    check('a game without it', code == 0 and 'none that needs' in out)
    os.remove(os.path.join(gen, 'renut_recomp.0.cpp'))
    check('no generated code: said, no failure of a build', run(gen, os.path.join(t, 'src'))[0] == 0)

print('ALL OK' if not bad else 'FAILED: %d' % bad)
sys.exit(1 if bad else 0)
