#!/usr/bin/env python3
"""Ports 635-637 (nier-nx's tool fixes) and port 612's macros in the early-alpha tool.
  - 635: tools/deko3d_glsl_opt.py's vskill pass with the stage given: a vertex shader that writes no position gets no
    pixel discard (nier-nx: it got one, and did not build); a vertex shader with the NaN kill still gets its flag; a
    pixel shader still gets its discard; without a stage the text decides, as before.
  - 636: tools/early_alpha.py refuses a componentwise call without arguments (Unsupported) instead of stopping.
  - 612: early_alpha.py reads renutXMul / renutXDot (shader_common.h) as a product and a dot, writes them back as the
    macros, and evaluates them in the Xenos rule (0 times anything is 0), a plain dot as before.
  - 637: the tools' names without .exe off Windows.
  python tools/tests/nier_tool_ports_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_glsl_opt as opt  # noqa: E402
import early_alpha as ea  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


VS_NO_POSITION = '''#version 460
layout(location = 0) out vec4 o0;
void main()
{
    o0 = vec4(1.0);
}
'''
VS_KILL = '''#version 460
layout(location = 0) in vec4 p;
void main()
{
    vec4 _1 = p;
    bool _2 = p.x > 0.0;
    gl_Position = mix(_1, vec4(uintBitsToFloat(0x7fc00000u /* nan */)), bvec4(_2));
}
'''
PS = '''#version 460
layout(location = 0) out vec4 c;
void main()
{
    c = vec4(1.0);
}
'''

# 635
out = opt.pass_vskill(VS_NO_POSITION, 'vert')
check('discard' not in out and 'dk_kill_v' not in out, 'a vertex shader without a position gets no pixel discard')
out = opt.pass_vskill(VS_KILL, 'vert')
check('dk_kill_v = _2 ? 1.0 : 0.0;' in out and 'out float dk_kill_v' in out, 'a vertex shader with the kill gets its flag')
out = opt.pass_vskill(PS, 'frag')
check('discard;' in out and 'in float dk_kill_v' in out, 'a pixel shader gets its discard')
out = opt.pass_vskill(VS_NO_POSITION)
check('discard;' in out, 'without a stage, the text decides (as before): no position reads as a pixel shader')

# 636
try:
    ea.width(('call', 'saturate', ()))
    check(False, 'an argumentless componentwise call is refused')
except ea.Unsupported:
    pass

# 612 in the early-alpha tool
n = ea.Parser('renutXMul(r0.x, r1.y) + renutXDot(r1.xyz, r2.xyz)').expr()
check(n[2][:2] == ('bin', '*z'), 'renutXMul parses as the Xenos product')
text = ea.emit(ea.comp(n, 0))
check(text == '(renutXMul(r0.x, r1.y) + renutXDot(float3(r1.x, r1.y, r1.z), float3(r2.x, r2.y, r2.z)))',
      'written back as the macros: ' + text)
plain = ea.emit(ea.comp(('call', 'dot', (('var', 'r1'), ('var', 'r2'))), 0))
check(plain.startswith('dot(float4('), 'a plain dot stays a dot: ' + plain)
scalar = ea.emit(ea.comp(ea.Parser('renutXDot(r0.x, r1.x)').expr(), 0))
check(scalar == 'renutXMul(r0.x, r1.x)', 'a one-component Xenos dot is the Xenos product: ' + scalar)


def ev(node, values):
    run = ea.Run.__new__(ea.Run)
    run.values = values
    run.bools = {}
    return run.ev(node)


# The evaluator (the tool's self check): the Xenos product and dot give 0 for 0 * inf, the plain product NaN.
check(ev(('bin', '*z', ('num', '0.0'), ('num', 'inf')), {}) == 0.0, 'the evaluator: 0 *z inf = 0')
plain_nan = ev(('bin', '*', ('num', '0.0'), ('num', 'inf')), {})
check(plain_nan != plain_nan, 'the evaluator: 0 * inf = NaN for a plain product')
check(ev(('dot', (('num', '0.0'), ('num', '2.0')), (('num', 'inf'), ('num', '3.0')), 'z'), {}) == 6.0,
      'the evaluator: a Xenos dot zeroes 0 * inf')

# 637
import deko3d_shaders as ds  # noqa: E402
import deko3d_variant_cache as dvc  # noqa: E402
want = '.exe' if os.name == 'nt' else ''
check(ds.UAM.endswith('uam' + want) and ds.SPIRV_CROSS.endswith('spirv-cross' + want), 'deko3d_shaders.py tool names')
check(dvc.UAM.endswith('uam' + want), 'deko3d_variant_cache.py tool name')

print('nier_tool_ports_test:', 'PASS' if not failures else f'{failures} FAILED')
sys.exit(1 if failures else 0)
