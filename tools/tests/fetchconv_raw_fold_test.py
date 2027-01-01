#!/usr/bin/env python3
"""Port 861 (watchdogs-nx 6382280f): tools/deko3d_glsl_opt.py pass_fetchconv folds an unmasked `>> 16u` (signs) or `>> 13u`
(gamma) read of a fetch constant's word into the draw's known conversion word when every use of the variable takes only the
low bits.  Its check of those uses (_fc_raw_uses_ok) matched with a '^' pattern at the variable's end, where '^' never holds:
the fold was refused for any variable that was used.  This test makes tiny shaders:
  - a signs variable used only through `& 15u` / `& 1u` / `(x >> 2u) & 1u`: folded
  - the same with one use `x & 255u` (reads bits the known word does not carry): not folded
  - a gamma variable used through `& 7u`: folded; used whole (`x + 1u`): not folded
  - RENUT_GLSL_FETCHCONV_RAW=0: nothing is folded (the answer before the port)
Run: python tools/tests/fetchconv_raw_fold_test.py   (prints "0 failures")."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load(raw_on):
    if raw_on:
        os.environ.pop('RENUT_GLSL_FETCHCONV_RAW', None)
    else:
        os.environ['RENUT_GLSL_FETCHCONV_RAW'] = '0'
    os.environ.pop('ASURA_GLSL_FETCH_FORMS', None)
    spec = importlib.util.spec_from_file_location('glslopt', os.path.join(HERE, '..', 'deko3d_glsl_opt.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def shader(signs_uses, gamma_uses):
    return ('#version 460\nlayout(std140) uniform U { uvec4 v[97]; } g_UboShared;\nvoid main()\n{\n'
            '    uint _10 = g_UboShared.v[24u].x >> 16u;\n'
            '    uint _11 = g_UboShared.v[24u].x >> 13u;\n'
            + signs_uses + gamma_uses + '}\n')


fails = 0


def check(what, ok):
    global fails
    if not ok:
        fails += 1
        print('FAIL', what)


GOOD_S = '    uint _20 = _10 & 15u;\n    bool _21 = ((_10 >> 2u) & 1u) != 0u;\n    uint _22 = _10 & 1u;\n'
BAD_S = '    uint _20 = _10 & 255u;\n'
GOOD_G = '    uint _30 = _11 & 7u;\n'
BAD_G = '    uint _30 = _11 + 1u;\n'
SIGNS_FOLDED = 'g_sasrtConvKnown0 ? (g_sasrtConv0 & 15u) : (g_UboShared.v[24u].x >> 16u)'
GAMMA_FOLDED = 'g_sasrtConvKnown0 ? ((g_sasrtConv0 >> 4u) & 7u) : (g_UboShared.v[24u].x >> 13u)'

on = load(True)
check('FETCH_FORMS on (default)', on.FETCH_FORMS and on.FETCHCONV_RAW)
for name, s_uses, g_uses, want_s, want_g in (
        ('good/good', GOOD_S, GOOD_G, True, True),
        ('bad/good', BAD_S, GOOD_G, False, True),
        ('good/bad', GOOD_S, BAD_G, True, False)):
    out = on.pass_fetchconv(shader(s_uses, g_uses))
    check(name + ': signs fold ' + ('on' if want_s else 'off'), (SIGNS_FOLDED in out) == want_s)
    check(name + ': gamma fold ' + ('on' if want_g else 'off'), (GAMMA_FOLDED in out) == want_g)
    check(name + ': decl only when used', ('const uint g_sasrtConv0' in out) == (want_s or want_g))
off = load(False)
check('key off: FETCHCONV_RAW false', not off.FETCHCONV_RAW)
out = off.pass_fetchconv(shader(GOOD_S, GOOD_G))
check('key off: no raw fold', SIGNS_FOLDED not in out and GAMMA_FOLDED not in out)
# a variable with no use at all is still folded with the key off (the old behaviour: nothing to check)
out = off.pass_fetchconv(shader('', ''))
check('key off: unused raw read folded as before', SIGNS_FOLDED in out and GAMMA_FOLDED in out)
print('%d failures' % fails)
sys.exit(1 if fails else 0)
