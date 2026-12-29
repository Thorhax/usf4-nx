#!/usr/bin/env python3
"""Port 900: tools/ssasr_native_gen.py writes_vector knows every element view of a vector register.

An lvx / stvx pair is copied as raw bytes only when nothing writes the register between; a write through the u16, s16,
s32, u64 ... views (vpkd3d128, vctsxs ...) must end the span. SSASR_NATIVE_VEC_VIEWS=0 gives the old, narrower rule.
Run: python tools/tests/ssasr_vec_views_test.py
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
failures = 0


def load(env):
    os.environ['SSASR_NATIVE_VEC_VIEWS'] = env
    spec = importlib.util.spec_from_file_location('ssasr_native_gen_' + env, os.path.join(ROOT, 'tools/ssasr_native_gen.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check(ok, what):
    global failures
    if not ok:
        print('FAIL:', what)
        failures += 1


def main():
    new = load('1')
    old = load('0')
    cases = [
        ('\tl_v63.u16[3] = f16;', True, False, 'an element write through the u16 view (vpkd3d128)'),
        ('\tsimde_mm_store_si128((simde__m128i*)l_v63.s32, x);', True, False, 'a vector store through the s32 view (vctsxs)'),
        ('\tsimde_mm_store_pd(l_v63.f64, x);', True, False, 'a double store'),
        ('\tl_v63.s16[1] = 3;', True, False, 'an element write through the s16 view'),
        ('\tsimde_mm_store_si128((simde__m128i*)l_v63.u32, x);', True, True, 'a u32 store ends it in both'),
        ('\tl_v63.u32[1] = 3;', True, True, 'a u32 element write ends it in both'),
        ('\tl_v63 = other;', True, True, 'a whole assignment ends it in both'),
        ('\tx = l_v63.u16[3];', False, False, 'a READ of an element does not end it'),
        ('\tl_v64.u16[3] = f16;', False, False, 'another register does not end it'),
        ('\tif (l_v63.u16[3] == 1) y = 2;', True, False, 'a comparison with == also ends it (the rule is conservative: a shorter raw span, never a wrong one)'),
    ]
    for line, want_new, want_old, what in cases:
        check(bool(new.writes_vector(line, 'l_v63')) == want_new, 'new rule: ' + what)
        check(bool(old.writes_vector(line, 'l_v63')) == want_old, 'old rule (SSASR_NATIVE_VEC_VIEWS=0): ' + what)
    print('ssasr_vec_views_test: %s' % ('ok' if not failures else '%d failures' % failures))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
