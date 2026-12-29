#!/usr/bin/env python3
"""Port 987 (spacemarine-nx's pull request 4, reworked): tools/codegen_batch8.py's REX_LOAD_UNALIGNED for ideas 355, 358, 359.
  - a pch without the macro (tools/vec_unaligned_loads.py off) gets tools/vec_unaligned_loads.py's own definition, token for
    token, under #ifndef, with its include; once, however many ideas ask;
  - a pch that has it (that tool on: the base's default) is left exactly as it was;
  - nothing when no idea wrote it (n = 0), and nothing with RENUT_BATCH8_LOAD_UNALIGNED=0;
  - ideas 355, 358 and 359 call it.
  python tools/tests/batch8_load_unaligned_test.py
"""
import os
import re
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import codegen_batch8 as b8  # noqa: E402
import vec_unaligned_loads as vu  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


class T:
    pch = 'pch'

    def __init__(self, text):
        self.files = {'pch': text}

    def text(self, p):
        return self.files[p]

    def put(self, p, s):
        self.files[p] = s


os.environ.pop('RENUT_BATCH8_LOAD_UNALIGNED', None)
vu_def = re.search(r'#define REX_LOAD_UNALIGNED\(ea\) [^\n]*', vu.MACROS).group(0)
b8_def = re.search(r'#define REX_LOAD_UNALIGNED\(ea\) [^\n]*', b8._B_LU).group(0)
check(vu_def == b8_def, f'the same definition token for token ({b8_def!r} / {vu_def!r})')
check('#ifndef REX_LOAD_UNALIGNED' in b8._B_LU and '#include <rex/ppc/vec_unaligned_loads.h>' in b8._B_LU, 'guarded, with its include')

t = T('#pragma once\n')
check(b8.need_load_unaligned(t, 3) == 3 and t.text('pch').count('#define REX_LOAD_UNALIGNED') == 1, 'added to a pch without it')
b8.need_load_unaligned(t, 5)
check(t.text('pch').count('#define REX_LOAD_UNALIGNED') == 1, 'once only')
have = '#pragma once\n' + vu.MACROS
t = T(have)
b8.need_load_unaligned(t, 3)
check(t.text('pch') == have, 'a pch that has it is unchanged')
t = T('#pragma once\n')
b8.need_load_unaligned(t, 0)
check(t.text('pch') == '#pragma once\n', 'nothing when no idea wrote it')
os.environ['RENUT_BATCH8_LOAD_UNALIGNED'] = '0'
b8.need_load_unaligned(t, 3)
check(t.text('pch') == '#pragma once\n', 'RENUT_BATCH8_LOAD_UNALIGNED=0: nothing')
os.environ.pop('RENUT_BATCH8_LOAD_UNALIGNED')

src = open(os.path.join(TOOLS, 'codegen_batch8.py'), encoding='utf-8').read()
for name in ('i355_lvsl_pair_unaligned_load', 'i358_unaligned_copy_loop', 'i359'):
    i = src.index('def ' + name)
    j = src.index('\ndef ', i + 5) if '\ndef ' in src[i + 5:] else len(src)
    check('need_load_unaligned(' in src[i:j] or (name == 'i359' and src.count('need_load_unaligned(t, n)') == 1),
          f'{name} calls it')

print('batch8_load_unaligned_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
