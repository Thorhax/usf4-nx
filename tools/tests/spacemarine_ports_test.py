#!/usr/bin/env python3
"""Ports 971-973 (spacemarine-nx's general items): source checks of the wiring a standalone test cannot reach.
  971 spacemarine_renut_lut_tall (on): a tall LUT strip takes port 937's copy-back; render/lut_shape.h
  972 spacemarine_renut_resolve_alt_cache (OFF): alternate-format resolve destinations parked; render/alt_resolve_rule.h
  973 SPACEMARINE_CARDS_DFORM_DERIVED (on): tools/store_cards.py (its own test: store_cards_dform_derived_test.py)
Run: python tools/tests/spacemarine_ports_test.py   (the rule tests: lut_shape_test.cpp, alt_resolve_rule_test.cpp)
"""
import os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print('FAIL:', what)


d = read('app/src/renut_engine/gpu/render/draw.cpp')
t = read('app/src/renut_engine/gpu/render/textures.cpp')

# 971
check(re.search(r'REXCVAR_DEFINE_BOOL\(spacemarine_renut_lut_tall, true, "SpaceMarine/GPU"', d), '971: the key, on')
check('#include "renut_engine/gpu/render/lut_shape.h"' in d, '971: the rule header is included')
check('if (tall && LutTallShape(d->width, d->height) && LutAliasPage(d->base_page))' in d,
      '971: the tall rule asks LutAliasPage (only destinations a 3D fetch was noted over)')
check('return d->width <= 1024 && d->height <= 64 && LutAliasPage(d->base_page);' in d, '971: port 937\'s own rule is untouched')
sm = d[d.index('bool SmallReadbackDestination'):d.index('void QueueSmallReadbackLocked')]
check(sm.count('LutAliasPage(') == 2 and 'ssasr_resolve_readback_small' in sm and 'handed_from || d->held_current' in sm,
      '971: the format, scale and hand-over refusals come before both rules')
check('offset + row_pitch * dest->height > kSmallReadbackBytes' in d, '971: an entry past the buffer is refused')

# 972
check(re.search(r'REXCVAR_DEFINE_BOOL\(spacemarine_renut_resolve_alt_cache, false, "SpaceMarine/GPU"', t), '972: the key, OFF')
check('#include "renut_engine/gpu/render/alt_resolve_rule.h"' in t, '972: the rule header is included')
check('AltResolveEligible(AltResolveOn(), depth, keep_other_format,' in t, '972: eligibility from the rule header')
check('TakeAltResolveLocked(texture_va, format, scale, desc, slot);' in t, '972: taken back before the remake')
check('ParkAltResolveLocked(texture_va, slot);  // port 972' in t, '972: parked instead of retired')
check('DrainAltResolveLocked();  // port 972' in t, '972: everything goes with the parked textures')
check('DropAltResolveForVaLocked(texture_va);  // port 972' in t, '972: an address\'s go when its texture is released')
check('AltResolveMayPark(bytes)' in t and 'AltResolveOverBudget(g_rt_alt.size(), g_rt_alt_bytes)' in t, '972: the budget rules are used')

check('if (i >= g_rt_alt.size())' in t, '972: eviction checks the index')

# 973
s = read('tools/store_cards.py')
check("os.environ.get('SPACEMARINE_CARDS_DFORM_DERIVED', '1') != '0'" in s, '973: the switch, on')
check('DFORM_DERIVED and STACK_DERIVED and derived_from_r1(lines, k, arg)' in s, '973: only with the stack-derived scan')

# docs
f = read('docs/ultimate-fixes.md')
for n in (971, 972, 973):
    check(re.search(r'^\| %d \|' % n, f, re.M) is not None, '%d: a row in ultimate-fixes.md' % n)
check('spacemarine_renut_resolve_alt_cache' in read('docs/off-by-default.md'), '972: listed in off-by-default.md')

print('spacemarine_ports_test: %s' % ('OK' if not FAILS else '%d FAILED' % len(FAILS)))
sys.exit(1 if FAILS else 0)
