#!/usr/bin/env python3
"""Port 986 (spacemarine-nx's pull request 4, reworked): plume's generic variant lists and tools/deko3d_variant_cache.py's.
Checks, for every constant id 0-2047:
  - plume's genericDrops (the classic list) and the tool's generic_drops agree (port 253's "keep the two lists the same");
  - plume's genericDrops || genericDropsWideOnly and the tool's generic_drops_wide agree;
  - 945 (the export experiments: their values draw differently on purpose) is in neither list, nor 907, 908, 910-913
    (the configuration ones), 1360 or 1378 (kept by their own rules);
  - the wide list holds the rounds' run-time constants (926, 932-944, 946, 950-973, 1300-1355, 1403);
  - plume reads genericDropsWide from Deko3DOptions, the app sets it from renut_deko3d_generic_drops_wide.
  python tools/tests/generic_drops_lists_test.py
"""
import os
import re
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
os.environ.pop('RENUT_GENERIC_DROPS_WIDE', None)
import deko3d_variant_cache as vc  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


src = open(os.path.join(ROOT, 'app', 'thirdparty', 'plume', 'plume_deko3d.cpp'), encoding='utf-8').read()


def body(name):
    m = re.search(r'static bool ' + name + r'\(uint32_t id\) \{(.*?)\n    \}', src, re.S)
    ret = re.search(r'return (.*?);\s*$', m.group(1), re.S).group(1)
    ret = re.sub(r'//[^\n]*', ' ', ret)
    return ret.replace('&&', ' and ').replace('||', ' or ').replace('\n', ' ')


classic = body('genericDrops')
wide_only = body('genericDropsWideOnly')
plume_classic = lambda id: eval(classic, {'id': id})  # noqa: E731
plume_wide = lambda id: plume_classic(id) or eval(wide_only, {'id': id})  # noqa: E731

diff_c = [i for i in range(2048) if bool(plume_classic(i)) != bool(vc.generic_drops(i))]
diff_w = [i for i in range(2048) if bool(plume_wide(i)) != bool(vc.generic_drops_wide(i))]
check(not diff_c, f'classic lists agree (differ at {diff_c[:8]})')
check(not diff_w, f'wide lists agree (differ at {diff_w[:8]})')
for i in (945, 907, 908, 910, 911, 912, 913, 1360, 1378):
    check(not plume_wide(i) and not vc.generic_drops_wide(i), f'{i} is in no list')
for i in [926, 946, 1403] + list(range(932, 945)) + list(range(950, 974)) + list(range(1300, 1356)):
    check(plume_wide(i) and vc.generic_drops_wide(i), f'{i} is in the wide list')
check('genericDropsActive(d.id)' in src and 'g_deko3dOptions.genericDropsWide' in src, 'plume reads the option')
h = open(os.path.join(ROOT, 'app', 'thirdparty', 'plume', 'plume_deko3d.h'), encoding='utf-8').read()
check('bool genericDropsWide = false;' in h, 'the option, off unless the app sets it')
app = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'banjo_renut_deko3d.cpp'), encoding='utf-8').read()
check('options.genericDropsWide = REXCVAR_GET(renut_deko3d_generic_drops_wide);' in app and
      'REXCVAR_DEFINE_BOOL(renut_deko3d_generic_drops_wide, true' in app, 'the app sets it from its key (on)')

print('generic_drops_lists_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
