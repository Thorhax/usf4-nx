#!/usr/bin/env python3
"""Port 916 (evil_within-nx dbd9f88a): setGradientsH / setGradientsV and useRegGradients fetches
(RENUT_RECOMP_REG_GRADIENTS, default on; =0 as before). Source checks of shader_recompiler.cpp and shader_common.h.
Run: python tools/tests/peers_tew_916_reg_gradients_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
D = os.path.join(ROOT, 'app/thirdparty/reblue-XenosRecomp/XenosRecomp')
rec = open(os.path.join(D, 'shader_recompiler.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
com = open(os.path.join(D, 'shader_common.h'), encoding='utf-8').read().replace('\r\n', '\n')
fails = 0


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


check('getenv("RENUT_RECOMP_REG_GRADIENTS"); return !(v && v[0] == \'0\');' in rec, 'env switch, default on')
# every new behaviour is behind RegGradientsOn()
check(rec.count('RegGradientsOn()') >= 5, 'the helper guards the set, the fetch, the variables and the vertex-index rule')
check('if (RegGradientsOn() &&\n        (instr.opcode == FetchOpcode::SetTextureGradientsHorz' in rec, 'setGradients handling behind the switch')
check('explicitGrad = RegGradientsOn() && isTextureFetch && instr.useRegGradients && instr.useCompLod' in rec,
      'sampling behind the switch, and only for a computed-LOD fetch (an explicit LOD stays as it was; hardened at the merge)')
check('const bool explicitLod = !explicitGrad &&' in rec and 'const bool biasedLod = !explicitGrad &&' in rec, 'a gradient fetch is neither explicit-LOD nor biased')
check(rec.index('out += "Grad";') < rec.index('out += "Level";'), 'Grad suffix chosen first')
check('printGradVec("gradH");' in rec and 'printGradVec("gradV");' in rec, 'both gradients passed')
# hardened at the merge: declared only in a shader that uses them, so the other shaders' text is unchanged
check('usesRegGradients ? "\\tfloat3 gradH = 0.0;\\n\\tfloat3 gradV = 0.0;\\n" : ""' in rec, 'the variables declared only where used')
check('out += REG_GRADIENTS_PLACEHOLDER;' in rec and 'out.find(REG_GRADIENTS_PLACEHOLDER)' in rec, 'the placeholder is emitted and filled')
check(rec.count('usesRegGradients = true;') == 2, 'set by a setGradients and by a gradient fetch')
h = open(os.path.join(D, 'shader_recompiler.h'), encoding='utf-8').read()
check('bool usesRegGradients = false;' in h, 'the flag starts false for each shader (recompiler = {})')
check('exp2(lod + {:.4f})' in rec and '" * exp2(lod)"' in rec, 'register LOD and bias scale the gradients')
for fn in ('tfetch2DGrad', 'tfetch3DGrad', 'tfetchCubeGrad', 'tfetchStackedGrad'):
    check(re.search(r'float4 %s\(' % fn, com) is not None, fn + ' in shader_common.h')
check(com.index('float4 tfetchStackedGrad(') < com.index('float4 tfetch3DGrad('), 'stacked helper before its user')
check(rec.count('SetTextureGradientsHorz') >= 3, 'both opcodes known')
if not fails:
    print('peers_tew_916_reg_gradients_test: ok')
sys.exit(1 if fails else 0)
