#!/usr/bin/env python3
"""Port 1040 (clos2-nx, 2026-12-22): the registers the calling convention has a function put back stay out of the list of what a
hand-written native may leave different (compared by the guard, not filled by the poison runs).
    python tools/tests/guard_skip_kept_test.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = os.path.join(ROOT, 'tools')
sys.path.insert(0, TOOLS)
import localize_native as ln  # noqa: E402

bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


kept = {'r1', 'r2', 'cr2', 'cr3', 'cr4'} | {'r%d' % n for n in range(13, 32)} | {'f%d' % n for n in range(14, 32)} | \
       {'v%d' % n for n in range(64, 128)}
check({r for r in ln.GUARD_REGS if ln.callee_kept(r)} == kept, 'the registers a function must put back, and no other')
source = open(os.path.join(TOOLS, 'localize_native.py'), encoding='utf-8').read()
check("if GUARD_SKIP_KEPT or not callee_kept(r)}" in source, "the native's list leaves them out")
check(not ln.GUARD_SKIP_KEPT, 'on by default')
r = subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, %r); import localize_native as l; print(l.GUARD_SKIP_KEPT)' % TOOLS],
                   env=dict(os.environ, RENUT_GUARD_SKIP_KEPT='1'), capture_output=True, text=True)
check(r.stdout.strip() == 'True', 'RENUT_GUARD_SKIP_KEPT=1: as before')
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
