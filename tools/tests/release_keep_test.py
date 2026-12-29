#!/usr/bin/env python3
"""Port 818: tools/renut_release_shaders.py keep_names, --keep as a JSON file or a .txt list (tekken6-nx).
  - the JSON form ("nro_shaders") and the .txt form (one {vs|ps}_<xxh3>.bin a line, # comments and blanks skipped) give the
    same sorted lower-case names; duplicates once;
  - a line that is no shader name stops the run.
  python tools/tests/release_keep_test.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import renut_release_shaders as rrs  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


with tempfile.TemporaryDirectory() as d:
    j = os.path.join(d, 'k.json')
    json.dump({'nro_shaders': {'vs': ['VS_00000000000000AA.bin'.replace('.bin', '')], 'ps': ['ps_00000000000000bb']}}, open(j, 'w'))
    t = os.path.join(d, 'k.txt')
    open(t, 'w').write('# the missing ones\nVS_00000000000000AA.bin\n\nps_00000000000000BB.bin\nps_00000000000000bb.glsl\n')
    check(rrs.keep_names(j) == ['ps_00000000000000bb', 'vs_00000000000000aa'], 'json form: %r' % rrs.keep_names(j))
    check(rrs.keep_names(t) == ['ps_00000000000000bb', 'vs_00000000000000aa'], 'txt form: %r' % rrs.keep_names(t))
    bad = os.path.join(d, 'bad.txt')
    open(bad, 'w').write('vs_00000000000000aa.bin\nnot a shader\n')
    try:
        rrs.keep_names(bad)
        check(False, 'a bad line must stop the run')
    except SystemExit as e:
        check('bad.txt:2' in str(e), 'the message names the file and line: %s' % e)

print('release_keep_test: %s' % ('ok' if not failures else '%d FAILED' % failures))
sys.exit(1 if failures else 0)
