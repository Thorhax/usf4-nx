#!/usr/bin/env python3
"""Port 1601: FastDrawLocked is made twice, once for the switches as the keys' defaults have them (kFwUsualOn / kFwUsualOff and kFtUsualOn /
kFtUsualOff in render/draw.cpp are constants there). This holds the masks against the defaults (tools/key_defaults.py): a default changed on
one side alone would send every draw of every game to the slower one without a word. And that what the usual one leaves out by an A/B half's
number (kUsual || ab != N) or by a key's own function (!kUsual && XOn()) is asked by FdlUsual.

    python tools/tests/usual_switches_test.py
"""
import os
import re
import sys

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(BASE, 'tools'))
os.chdir(BASE)
from key_defaults import Sources, UNKNOWN  # noqa: E402

bad = 0


def check(what, ok):
    global bad
    print('%s %s' % ('ok   ' if ok else 'FAIL ', what))
    bad += not ok


def names(t, mask, prefix):
    e = re.search(r'constexpr uint64_t %s =([^;]*);' % mask, t)
    return set(re.findall(prefix + r'\((\w+)\)', e[1]))


s = Sources(['app/src'])
t = s.all
for made, kind, bit in (('uint64_t FdlWordMake() {', 'Fw', 'FwBit'), ('uint64_t FdlTailWordMake() {', 'Ft', 'FtBit')):
    on, off = names(t, 'k%sUsualOn' % kind, bit), names(t, 'k%sUsualOff' % kind, bit)
    i = t.index(made)
    text = t[i:t.index('\n}\n', i)]
    around = s.around(i + text.index('bit(k'))
    values = {'k%sMade' % kind: True}
    for m in re.finditer(r'\bbit\((k\w+),\s*(.*?)\);', text, re.S):
        v = s.value(re.sub(r'\s+', ' ', m[2]), around, constants=True)
        values[m[1]] = None if v is UNKNOWN else bool(v)
    if kind == 'Ft':
        values.pop('kFtSteady', None), values.pop('kFtUsual', None)
        if values.get('kFtWorkload') is None:  # (a flag the workload counters' key raises)
            values['kFtWorkload'] = bool(s.value('REXCVAR_GET(deadpool_switch_profiler_counters)', '', constants=True))
    wrong = sorted(b for b in on if values.get(b) is not True) + sorted(b for b in off if values.get(b) is not False)
    check('%d switches on and %d off in k%sUsual, as the defaults have them%s' % (len(on), len(off), kind, ': WRONG ' + ' '.join(wrong) if wrong else ''),
          len(on) + len(off) > 10 and not wrong and not on & off)
i = re.search(r'template <bool kUsual>\s*\[\[gnu::noinline\]\] int FastDrawLocked\(', t).start()
body = t[i:t.index('\n}\n', i)]
asked = {int(n) for n in re.findall(r'\(kUsual \|\| ab(?:_off)? != (\d+)\)', body)} | {int(n) for n in re.findall(r'!kUsual && ab(?:_off)? == (\d+)', body)}
usual = t[t.index('bool FdlUsual('):]
usual = usual[:usual.index('\n}\n')]
check('the A/B halves the usual one leaves out are not its own: %s' % sorted(asked), asked and all('ab != %d' % n in usual for n in asked))
# (1103: what the usual form itself is measured by (port 1603), asked only where a draw changed something. It goes with its measurement.)
MEASURED = {1103}
left = [x for x in re.findall(r'(?<!kUsual \|\| )(?<!kUsual && )\bab(?:_off)? [!=]= \d+', body) if int(x.split()[-1]) not in MEASURED]
check('and no other half is asked by number: %s' % left, not left)
named = set(re.findall(r'!kUsual && (?:::renut::gpu::)?((?:\w+::)?\w+On)\(\)', body))
check('nor a key of its own that FdlUsual does not ask: %s' % sorted(named), len(named) >= 3 and all('!%s()' % n in usual.replace('::renut::gpu::', '') for n in named))
sys.exit(1 if bad else 0)
