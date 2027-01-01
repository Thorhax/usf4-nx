#!/usr/bin/env python3
"""Port 1247: the game menu's Sticks tab. Every language has all its texts, both sticks have the same four keys in the input driver, the
menu's ranges are inside the keys' own, and the menu's defaults are the keys'.
  python tools/tests/game_menu_sticks_test.py"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
read = lambda *p: open(os.path.join(ROOT, *p), encoding='utf-8').read().replace('\r\n', '\n')
bad = []


def check(ok, what):
    if not ok:
        bad.append(what)
        print('FAIL:', what)


texts = read('app', 'src', 'game_menu_sticks.h')
body = texts[texts.index('kSticksText[kMenuLanguages] = {'):]
STRING = r'"(?:[^"\\]|\\.)*"(?:\s*"(?:[^"\\]|\\.)*")*'  # one text, also over several lines
rows = [re.findall(STRING, r) for r in re.split(r'\n    \{(?=")', body)[1:]]
check(len(rows) == 12, '12 languages, not %d' % len(rows))
for n, row in enumerate(rows):
    check(len(row) == 13, 'language %d: 13 texts, not %d' % (n, len(row)))
    check(all(len(t.strip('"')) > 0 for t in row), 'language %d: no empty text' % n)
    check(len(row) < 3 or row[1] != row[2], 'language %d: the two sticks have names of their own' % n)
check(not re.search(r'%[a-z]', body), 'no text is a printf template')

driver = read('sdk', 'src', 'input', 'switch', 'switch_input_driver.cpp')
menu = read('app', 'src', 'game_menu.cpp')
rule = read('sdk', 'include', 'rex', 'input', 'stick_response_rule.h')
KEYS = {'deadzone': (0.0, 0.5, 0.0), 'anti_deadzone': (0.0, 0.9, 0.0), 'outer_deadzone': (0.0, 0.5, 0.0), 'curve': (0.2, 4.0, 1.0)}
for name, (low, high, default) in KEYS.items():
    for side in ('left', 'right'):
        m = re.search(r'REXCVAR_DEFINE_DOUBLE\(input_%s_stick_%s, ([\d.]+),.*?\.range\(([\d.]+), ([\d.]+)\);' % (side, name), driver, re.S)
        check(m and tuple(map(float, m.groups())) == (default, low, high), 'input_%s_stick_%s: %s in %s to %s' % (side, name, default, low, high))
        check('REXCVAR_GET(input_%s_stick_%s)' % (side, name) in driver, 'input_%s_stick_%s is read' % (side, name))
    m = re.search(r'row\(stick, t\.\w+, key \+ "%s", (\d+), (\d+), (\d+), (\d+), (?:true|false),' % name, menu)
    check(m is not None, 'the menu has a row for ' + name)
    if m:
        first, last, step, start = (int(v) for v in m.groups())
        check((first / 100, last / 100, start / 100) == (low, high, default), name + ": the row's range and default are the key's")
        check((last - first) % step == 0 and (start - first) % step == 0, name + ': the default and the last value are choices')
check('for (const bool right : {false, true})' in menu, 'a row for each stick')
for low, high in ((0.0, 0.5), (0.0, 0.9), (0.2, 4.0)):
    check('%s, %s,' % (low, high) in rule, 'the rule holds a value to %s to %s' % (low, high))
for side in ('left', 'right'):
    for axis in 'xy':
        check('ShapeStickAxis(%s.%s, %s_response)' % (side, axis, side) in driver, "%s.%s with its own stick's response" % (side, axis))
print('game_menu_sticks_test:', 'FAIL' if bad else 'ok')
sys.exit(1 if bad else 0)
