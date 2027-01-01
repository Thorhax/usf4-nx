#!/usr/bin/env python3
"""Port 1164: tools/hook_interp.py on a made-up library linked twice: the second time with other functions between, two
sizes changed and one hook wrongly matched.   python tools/tests/hook_interp_test.py"""
import os
import random
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import hook_interp as h  # noqa: E402

bad = []
rng = random.Random(7)
lib = [('F%02d' % i, rng.randrange(4, 200)) for i in range(60)]
table, here, truth = {}, {}, {}
a = 0x82300000
for name, n in lib:
    table[name] = {'address': '%08X' % a, 'instructions': n}
    a += 4 * n + 4 * (n & 1)
b = 0x824D0000
for i, (name, n) in enumerate(lib):
    if i % 9 == 4:      # a function the first game does not have
        here[b] = 21
        b += 88
    n += {17: 3, 40: 2}.get(i, 0)
    truth[name], here[b] = b, n
    b += 4 * n + 4 * (n & 1)

# The generated form, read back through the tool.
with tempfile.TemporaryDirectory() as d:
    with open(os.path.join(d, 'x_recomp.0.cpp'), 'w') as f:
        for s, n in here.items():
            f.write('DEFINE_REX_FUNC(sub_%08X) {\n%s}\n' % (s, '\t// nop\n\tx();\n' * n))
    size = h.sizes(d)
if size != here:
    bad.append('sizes')

text = '\n'.join(['%-20s %08X' % (n, truth[n]) for i, (n, _) in enumerate(lib) if i % 5 == 0 and n != 'F30'] +
                 ['F30                  %08X  (a lead: the table is XDK 1, the game 2)' % truth['F03'],   # a wrong match
                  'F31                  %08X, %08X  (read by hand)' % (truth['F31'], truth['F32']),
                  'F33                  not found', '3 of 60 found once, 1 more than once'])
found = h.read_found(text)
if len(found) != 12 or 'F31' in found or found['F30'] != truth['F03']:
    bad.append('read_found: %r' % found)
rows, anchors = h.leads(table, found, size)
if truth['F03'] in [b for _, b in anchors] or len(anchors) != 11:
    bad.append('the wrong match is an anchor')
wrong = [n for n, _, _, c in rows if not c or c[0][1] != truth[n]]
if wrong:
    bad.append('wrong first leads: %s' % wrong)
if [c[0][2] == n for name, _, n, c in rows if name == 'F17'] != [False]:
    bad.append('F17 changed its size')
print('hook_interp_test: %d leads from %d anchors:' % (len(rows), len(anchors)), 'PASS' if not bad else 'FAIL: ' + '; '.join(bad))
sys.exit(1 if bad else 0)
