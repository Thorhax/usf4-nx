#!/usr/bin/env python3
"""Port 890 (ncaa14-nx 14df6486): the translator writes getGradients' destination.

The shader translator (app/thirdparty/reblue-XenosRecomp) skipped every fetch opcode but tfetch, getWeights and
getCompTexLOD, so a getGradients destination kept the register's old value. This checks the source keeps the rule:
  - the opcode is handled before the early return that drops the other fetch opcodes;
  - it writes (ddx_coarse(s.x), ddy_coarse(s.x), ddx_coarse(s.y), ddy_coarse(s.y)) in a pixel shader, zeros in a vertex one;
  - RENUT_RECOMP_GRADIENTS=0 turns it off (default on);
  - a predicated fetch keeps its predicate, and the destination's constant 0 / 1 swizzles are written.
Run: python tools/tests/xenos_gradients_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, 'app/thirdparty/reblue-XenosRecomp/XenosRecomp/shader_recompiler.cpp')
CODE = os.path.join(ROOT, 'app/thirdparty/reblue-XenosRecomp/XenosRecomp/shader_code.h')

failures = 0


def check(ok, what):
    global failures
    if not ok:
        print('FAIL:', what)
        failures += 1


def main():
    text = open(SRC, 'rb').read().decode('utf-8').replace('\r\n', '\n')
    enum = open(CODE, 'rb').read().decode('utf-8')
    check(re.search(r'GetTextureGradients\s*=\s*18\b', enum) is not None, 'the opcode is fetch opcode 18')

    handled = text.find('instr.opcode == FetchOpcode::GetTextureGradients && gradients')
    early = text.find('if (instr.opcode != FetchOpcode::TextureFetch && instr.opcode != FetchOpcode::GetTextureWeights')
    check(handled > 0 and early > 0 and handled < early, 'handled before the early return of the other fetch opcodes')

    check('RENUT_RECOMP_GRADIENTS' in text and "!(v && v[0] == '0')" in text, 'RENUT_RECOMP_GRADIENTS=0 turns it off, default on')

    start = text.find('GetTextureGradients && gradients')
    body = text[start:text.find('return;', start)]
    check('ddx_coarse(gradSrc.x), ddy_coarse(gradSrc.x), ddx_coarse(gradSrc.y), ddy_coarse(gradSrc.y)' in body,
          'a pixel shader gets the coarse gradients of x then y')
    check('if (isPixelShader)' in body and 'float4(0.0, 0.0, 0.0, 0.0)' in body, 'a vertex shader gets zeros')
    check('instr.isPredicated' in body and 'instr.predCondition' in body, 'the predicate is kept')
    check('printDstSwizzle01(instr.dstRegister, instr.dstSwizzle)' in body, 'the 0 / 1 destination swizzles are written')
    check('any' in body and 'FetchDestinationSwizzle::X' in body, 'no assignment when no component is written')

    # The block is inside RENUT_RECOMP, as the other renut-only fetch handling.
    before = text[:handled]
    check(before.rfind('#ifdef RENUT_RECOMP') > before.rfind('#endif'), 'inside #ifdef RENUT_RECOMP')

    print('xenos_gradients_test: %s' % ('ok' if not failures else '%d failures' % failures))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
