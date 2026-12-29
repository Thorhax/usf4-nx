#!/usr/bin/env python3
"""Port 1133 (clos2-nx): the plain vertex inputs as the stand-in of a raw-input variant (renut_deko3d_raw_inputs_no_wait).
What makes that exact, checked in the sources and on the pass's own output:
  - the raw constants (plume's rawInputConstant) are in no generic list, and hold every one pass rawvin declares
    (1430 + location for locations 0-31), but not the pipeline's attribute constants (1470-1477);
  - with every raw constant at its default the shader takes each input from its own attribute, whatever the others do;
  - a pipeline's attributes are the shader's own, then the raw ones, and a bind fetches those its bound variant reads.
  python tools/tests/raw_inputs_no_wait_test.py
"""
import os
import re
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import deko3d_glsl_opt as opt  # noqa: E402
import deko3d_variant_cache as vc  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


def source(*path):
    return open(os.path.join(ROOT, *path), encoding='utf-8').read()


plume = source('app', 'thirdparty', 'plume', 'plume_deko3d.cpp')
m = re.search(r'static bool rawInputConstant\(uint32_t id\) \{ return (.*?); \}', plume)
check(m, 'plume has rawInputConstant')
expr = m.group(1).replace('&&', 'and').replace('||', 'or') if m else 'False'
raw = [i for i in range(4096) if eval(expr, {'id': i})]
check(set(range(1430, 1462)) <= set(raw), '1430 + location, locations 0-31')
check(not any(1470 <= i <= 1477 for i in raw), "not the pipeline's attribute constants")
check(not any(vc.generic_drops(i) or vc.generic_drops_wide(i) for i in raw), 'in no generic list')

names = ['in_var_POSITION0', 'in_var_NORMAL0', 'in_var_TEXCOORD0', 'in_var_COLOR0']
vin = [0, 3, 7, 31]
glsl = ('#version 460\n// banjo-dk ubo=0x1 ssbo=0x0 vin=' + ','.join(map(str, vin)) + '\n' +
        ''.join(f'layout(location = {i}) in vec4 {n};\n' for i, n in enumerate(names)) +
        'layout(location = 0) out vec4 out_var_TEXCOORD0;\n'
        '\nvoid main()\n{\n    gl_Position = in_var_POSITION0 + in_var_NORMAL0;\n'
        '    out_var_TEXCOORD0 = in_var_TEXCOORD0 * in_var_COLOR0;\n}\n')
out = opt.pass_rawvin(glsl)
check(out != glsl and 'dk_vin(' in out, 'the pass takes the sample')
ids = {int(x) for x in re.findall(r'#ifndef SPIRV_CROSS_CONSTANT_ID_(\d+)', out)}
check(ids == {1430 + l for l in vin} and ids <= set(raw), f'the constants it declares: {sorted(ids)}')
for l, n in zip(vin, names):
    check(f'#define SPIRV_CROSS_CONSTANT_ID_{1430 + l} 0u\n' in out, f'{1430 + l}: 0 by default')
    check(re.search(rf'if \(g_rv{l} != 0u\)\s*\{{\s*dk_i{l} = dk_vin\(g_rv{l}\);\s*\}}\s*else\s*\{{\s*dk_i{l} = {n};', out),
          f'location {l}: raw or its own attribute, by its own constant')
check(re.search(r'layout\(location = 4\) in uvec4 dk_raw0;', out), "the raw attributes come after the shader's own")

pipe = source('app', 'src', 'renut_engine', 'gpu', 'render', 'pipeline.cpp')
check('RenderSpecConstant(1430 + e.location' in pipe and 'RenderSpecConstant(1470 + n' in pipe, 'AddRawVertexInputs writes the same')
check('const uint32_t a = uint32_t(vin.size()) + (id - 1470);' in plume, 'the pipeline adds the raw attributes after its own')
check('p->attribCount = uint32_t(std::min<size_t>(vin.size(), std::size(p->attribs)));' in plume, "it keeps the shader's own")
check('s && s->usage.rawInputs && Deko3DGetOptions().vsInputMask ?' in plume, 'raw inputs only with the input mask')
commands = source('app', 'thirdparty', 'plume', 'plume_deko3d_commands.cpp')
check('uint32_t used = want[0] ? Deko3DShaderVariant::of(want[0])->vsInputs : ~0u;' in commands and
      'drop = p->fetchedAttribs & ~used;' in commands, 'a bind fetches what its variant reads')
app = source('app', 'src', 'renut_engine', 'gpu', 'banjo_renut_deko3d.cpp')
check('REXCVAR_DEFINE_BOOL(renut_deko3d_raw_inputs_no_wait, true' in app and
      'options.rawInputsNoWait = REXCVAR_GET(renut_deko3d_raw_inputs_no_wait);' in app, 'the key, on')
check('bool rawInputsNoWait = false;' in source('app', 'thirdparty', 'plume', 'plume_deko3d.h'), 'the option')

print('raw_inputs_no_wait_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
