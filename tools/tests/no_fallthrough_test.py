#!/usr/bin/env python3
"""Port 494 (pgr3-nx's tools/pgr3_no_fallthrough.py, hardened 2026-12-02): the dispatcher rewrite on a made-up shader.

A case that falls into the next gets `pc = N; continue;` before `case N:`; a case already ending in continue, return or
break gets nothing; case 0 is never a target; a second run changes nothing (the jumps it added end their cases); the
statements themselves are left as they were, in order.

  python tools/tests/no_fallthrough_test.py   (exit 0: all pass)
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('nf', os.path.join(HERE, '..', 'pgr3_no_fallthrough.py'))
nf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nf)

SHADER = '\n'.join([
    'void main()',
    '{',
    '\tuint pc = 0;',
    '\twhile (true)',
    '\t{',
    '\t\tswitch (pc)',
    '\t\t{',
    '\t\tcase 0:',
    '\t\t\tr0 = c0;',
    '\t\t\tif (p0) { pc = 3; continue; }',
    '\t\tcase 1:',
    '\t\t\tr1 = r0 * c1;',
    '\t\t\tpc = 3;',
    '\t\t\tcontinue;',
    '\t\tcase 2:',
    '\t\t\tr2 = r1;',
    '\t\tcase 3:',
    '\t\t\toC0 = r0;',
    '\t\t\treturn;',
    '\t\tcase 4:',
    '\t\t\toC0 = r2;',
    '\t\t}',
    '\t}',
    '}',
])

failures = 0


def check(ok, what):
    global failures
    if not ok:
        print('FAIL:', what)
        failures += 1


out, changed = nf.rewrite(SHADER)
lines = out.split('\n')
# Fall-throughs: 0 -> 1 (an if's continue is not the case's end) and 2 -> 3; 1 ends in continue, 3 in return.
check(changed == 2, f'two fall-throughs made jumps (got {changed})')
i1, i3 = lines.index('\t\tcase 1:'), lines.index('\t\tcase 3:')
check(lines[i1 - 2:i1] == ['\t\t\tpc = 1;', '\t\t\tcontinue;'], 'case 0 jumps to case 1')
check(lines[i3 - 2:i3] == ['\t\t\tpc = 3;', '\t\t\tcontinue;'], 'case 2 jumps to case 3')
i2, i4 = lines.index('\t\tcase 2:'), lines.index('\t\tcase 4:')
check(lines[i2 - 1] == '\t\t\tcontinue;' and lines[i2 - 2] == '\t\t\tpc = 3;', 'case 1 left as it was')
check(lines[i4 - 1] == '\t\t\treturn;', 'case 3 left as it was')
check('\t\t\tpc = 0;' not in lines, 'case 0 is never a jump target')
# The original statements, in order, with only the added jumps between them.
added = {'\t\t\tpc = 1;', '\t\t\tpc = 3;', '\t\t\tcontinue;'}
kept = [l for l in lines if l not in added]
orig = [l for l in SHADER.split('\n') if l not in added]
check(kept == orig, 'every other line kept, in order')
again, changed2 = nf.rewrite(out)
check(changed2 == 0 and again == out, 'a second run changes nothing')
# A text without a dispatcher is left alone.
plain = 'void main()\n{\n\toC0 = c0;\n}'
check(nf.rewrite(plain) == (plain, 0), 'no dispatcher: unchanged')

if failures == 0:
    print('no_fallthrough_test: all pass')
sys.exit(1 if failures else 0)
