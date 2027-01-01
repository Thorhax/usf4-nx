#!/usr/bin/env python3
"""tools/switch_remote.py sends no button name sys-botbase does not know: it takes one as A ("click RIGHT" started the
selected game from the Home menu, 2026-12-12). No console needed: the refusal comes before the connection.
  python tools/tests/switch_remote_buttons_test.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = [sys.executable, os.path.join(ROOT, 'tools', 'switch_remote.py'), '--host', '127.0.0.1', '--root', '/switch/x']
bad = []
for args in (['click', 'RIGHT'], ['click', 'HOME', 'UP'], ['hold', 'LEFT', '400'], ['chord', 'A', 'START', '300'], ['click']):
    r = subprocess.run(TOOL + args, capture_output=True, text=True, timeout=30)
    if r.returncode == 0 or 'no such button' not in r.stderr:
        bad.append(' '.join(args) + ': ' + (r.stdout + r.stderr).strip()[-120:])
src = open(os.path.join(ROOT, 'tools', 'switch_remote.py'), encoding='utf-8').read()
for name in ('A', 'DRIGHT', 'HOME', 'LSTICK', 'ZR'):
    if ' ' + name + ' ' not in src[src.index('BUTTONS = ('):].split('\n')[0].replace("'", ' '):
        bad.append(name + ' is not in BUTTONS')
print('switch_remote_buttons_test:', 'PASS' if not bad else 'FAIL: ' + '; '.join(bad))
sys.exit(1 if bad else 0)
