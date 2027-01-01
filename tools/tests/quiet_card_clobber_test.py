#!/usr/bin/env python3
"""Port 860 (watchdogs-nx 30c3e787): every inline `b RexQuietCardMark_%w0` (the quiet store cards, REX_QUIET_CARDS) lists x16
as clobbered next to x17.  RexQuietCardMark lives in sdk/src/core/quiet_calls_switch.cpp, far from the generated code in
a big NRO: a branch farther than +-128 MB goes through a linker veneer that builds its target in x16 (IP0), so the code
the compiler keeps a value in x16 across the asm would read the veneer's address.  The test reads every file that carries
the asm and fails for a block without "x16" in its clobbers (a copy of the macro in tools/store_cards.py counts: it is
written into the generated PCH).      Run: python tools/tests/quiet_card_clobber_test.py  (prints "0 failures")"""
import glob
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
FILES = ['app/src/cpu/banjo_hot_card_runs.h', 'app/src/cpu/banjo_hot_common.h', 'tools/store_cards.py']
ORDER = os.path.join(ROOT, 'tools', 'batch9', 'order.txt')  # (a rule file no line of the order names is not run)
USED = {l.split()[1] for l in open(ORDER, encoding='utf-8') if len(l.split()) > 1 and l[0] != '#'} if os.path.isfile(ORDER) else None
FILES += sorted(os.path.relpath(f, ROOT).replace(os.sep, '/') for f in glob.glob(os.path.join(ROOT, 'tools', 'batch9', '*.py'))
                if USED is None or os.path.basename(f)[:-3] in USED)  # the rules that write it anew
fails = 0
total = 0
for rel in FILES:
    text = open(os.path.join(ROOT, rel), encoding='utf-8').read()
    text = re.sub(r'\\+\n', ' ', text)  # (a macro over several lines is one block: its clobbers stand on the last)
    for line in text.split('\n'):
        if 'RexQuietCardMark_%w0' not in line or '__asm__' not in line or 're.sub' in line:  # (a rule's pattern is not a block)
            continue
        total += 1
        clobbers = line.rsplit(' : ', 1)[-1]
        if '"x16"' not in clobbers or '"x17"' not in clobbers:
            fails += 1
            print('FAIL', rel, ':', line.strip()[:160])
if not any('RexQuietCardMark_%w0' in open(os.path.join(ROOT, rel), encoding='utf-8').read() for rel in FILES[:3]) or not total:
    fails += 1
    print('FAIL: no quiet-card asm block found: a file moved?')
print('%d asm blocks checked, %d failures' % (total, fails))
sys.exit(1 if fails else 0)
