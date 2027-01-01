#!/usr/bin/env python3
"""Game-code idea 6 (tools/call_reloads.py) in tools/post_codegen.py: port 975 (2026-12-19) turned it off for its blind spot
(calls of named functions), port 976 made the tool see every call, port 977 (the user: "Turn it on by default with the fix")
turned it on again. Checks:
  - post_codegen runs call_reloads.py (without --restore) under exactly one condition on SSASR_CALL_RELOADS;
  - that condition is true with the variable unset and with 1, false with 0;
  - the tool it runs sees named calls by default (port 976's RENUT_CALL_RELOADS_NAMED on), so on means the fixed form;
  - post_codegen still takes earlier forwards out (call_reloads.py --restore), so a tree made with it on loses them at
    the next run.
  python tools/tests/call_reloads_default_test.py
"""
import os
import re
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = open(os.path.join(TOOLS, 'post_codegen.py'), encoding='utf-8').read().replace('\r\n', '\n').split('\n')
failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


runs = [k for k, l in enumerate(src) if "tool('call_reloads.py'), '--gen', gen)" in l]
check(len(runs) == 1, f'one run of call_reloads.py without --restore (got {len(runs)})')
restores = [l for l in src if "tool('call_reloads.py'), '--gen', gen, '--restore')" in l]
check(len(restores) == 1, 'call_reloads.py --restore still runs first')
if runs:
    cond = src[runs[0] - 1].strip()
    m = re.match(r'^if (.*SSASR_CALL_RELOADS.*):$', cond)
    check(m is not None, f'the line before the run is the SSASR_CALL_RELOADS condition (got {cond!r})')
    if m:
        class Env(dict):
            pass
        for value, want in ((None, True), ('0', False), ('1', True)):
            env = Env() if value is None else Env(SSASR_CALL_RELOADS=value)
            got = eval(m.group(1), {'os': type('os', (), {'environ': env})})
            check(bool(got) == want, f'SSASR_CALL_RELOADS={value!r}: run {got}, want {want}')

os.environ.pop('RENUT_CALL_RELOADS_NAMED', None)
sys.path.insert(0, TOOLS)
import call_reloads  # noqa: E402
check(getattr(call_reloads, 'NAMED', False), 'call_reloads.py sees named calls by default (port 976)')

print('call_reloads_default_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
