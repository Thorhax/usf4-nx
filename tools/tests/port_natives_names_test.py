#!/usr/bin/env python3
"""Port 980 (rr6-nx's sync, 2026-12-19): tools/port_natives.py's three changes from porting PGR3's natives to Ridge Racer 6.
Checks:
  - import_names(): a generated tree's import thunks by address (the init table names them __imp__<import>), and no
    other function;
  - source_macros(): the source umbrella's own <X>_ON(k) and <X>_CALL_VIRTUAL macros (PGR3's names), pushed / undefined /
    redefined and popped at the tail; names UMBRELLA_MACROS has already (PGR4's) left out; nothing with
    RENUT_PORT_NATIVES_SOURCE_MACROS=0, nothing for a missing file;
  - the name options: block_re() and umbrella_head() follow NAMES; the defaults give the base's PGR4 -> Katamari text.
  python tools/tests/port_natives_names_test.py
"""
import importlib
import os
import re
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


def load(**env):
    for k in ('RENUT_PORT_NATIVES_SOURCE_MACROS', 'RENUT_PORT_NATIVES_IMPORT_PAIRS'):
        os.environ.pop(k, None)
    os.environ.update(env)
    import port_natives
    return importlib.reload(port_natives)


pn = load()
check(pn.IMPORT_PAIRS and pn.SOURCE_MACROS, 'both switches on by default')

d = tempfile.mkdtemp(prefix='pn_names_')
open(os.path.join(d, 'x_init.cpp'), 'w').write('\t{ 0x82000100, __imp__KeRaiseIrqlToDpcLevel },\n'
                                                '\t{ 0x82000200, sub_82000200 },\n\t{ 0x82000300, rex_named },\n')
imp = pn.import_names(d, {})
check(imp == {0x82000100: '__imp__KeRaiseIrqlToDpcLevel'} or imp == {'82000100': '__imp__KeRaiseIrqlToDpcLevel'},
      f'import_names: the import thunk only (got {imp})')

umb = os.path.join(d, 'pgr3_sdk_natives.h')
open(umb, 'w').write('#define PGR3_CRT_ON(k) (::banjo::hand::SdkOn(0u))\n#define PGR4_CRT_ON(k) (::banjo::hand::SdkOn(0u))\n'
                     '#define PGR3_CALL_VIRTUAL(fn) REX_CALL_INDIRECT_FUNC(fn)\n')
head = pn.source_macros(umb)
check('#define PGR3_CRT_ON(k)' in head, 'the source\'s own _ON macro carried over')
check('PGR4_CRT_ON' not in head, 'a name UMBRELLA_MACROS has already left out')
check('#pragma push_macro("PGR3_CALL_VIRTUAL")' in head and '#define PGR3_CALL_VIRTUAL(fn) REX_CALL_INDIRECT_FUNC(fn)' in head,
      'the source\'s _CALL_VIRTUAL pushed and redefined')
check(pn.source_macros(umb, tail=True) == '#pragma pop_macro("PGR3_CALL_VIRTUAL")\n', 'popped at the tail')
check(pn.source_macros(os.path.join(d, 'missing.h')) == '', 'a missing umbrella: nothing')

check(pn.umbrella_head() == pn.UMBRELLA_HEAD, 'the defaults give the base\'s umbrella head')
check(re.search(pn.block_re(), '# >>> katamari SDK natives x\n# <<< katamari SDK natives\n', re.S) is not None,
      'the default block marker is katamari\'s')
pn.NAMES.update(src_game='Project Gotham Racing 3', src_short='pgr3', src_tag='PGR3', dst_game='Ridge Racer 6', dst_short='rr6')
h = pn.umbrella_head()
check(h.startswith('// Ridge Racer 6: ') or 'Ridge Racer 6' in h.split('\n')[0], 'umbrella_head names the target game')
check(re.search(pn.block_re(), '# >>> rr6 SDK natives x\n# <<< rr6 SDK natives\n', re.S) is not None and
      re.search(pn.block_re(), '# >>> katamari SDK natives x\n# <<< katamari SDK natives\n', re.S) is None,
      'block_re follows dst_short')

pn = load(RENUT_PORT_NATIVES_SOURCE_MACROS='0', RENUT_PORT_NATIVES_IMPORT_PAIRS='0')
check(not pn.IMPORT_PAIRS and pn.source_macros(umb) == '', 'the switches at 0: the import pairs off, no source macros')
load()

print('port_natives_names_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
