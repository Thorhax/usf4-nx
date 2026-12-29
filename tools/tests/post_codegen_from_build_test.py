#!/usr/bin/env python3
"""tabletennis-nx (2026-12-27): the build's own run of tools/post_codegen.py (--from-build) does no step over a tree these very steps have
finished; it does them all over a fresh tree, over one a run left half-way, and by hand (no --from-build) always.
    python tools/tests/post_codegen_from_build_test.py
"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('post_codegen', os.path.join(HERE, '..', 'post_codegen.py'))
pc = importlib.util.module_from_spec(spec)
sys.argv = ['post_codegen.py']
spec.loader.exec_module(pc)
bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


class Stopped(Exception):
    pass


FRESH, DONE = '#pragma once\n// generated\n', '#pragma once\n// port: macros (tools/one.py)\n'
with tempfile.TemporaryDirectory() as d:
    gen = os.path.join(d, 'copy')
    os.makedirs(gen)
    with open(os.path.join(gen, 'x_recomp.0.cpp'), 'w') as f:
        f.write('')
    pc.IMAGE = os.path.join(d, 'image.bin')
    open(pc.IMAGE, 'wb').close()
    pc.game_xex = lambda: os.path.join(d, 'none.xex')
    now = pc.codegen_stamp.digest(os.path.join(pc.ROOT, 'tools'))
    stamp = os.path.join(gen, pc.codegen_stamp.NAME)
    calls = []

    def step(*a, **k):
        calls.append(a)
        raise Stopped  # (a step that fails: the run stops half-way)

    pc.subprocess = types.SimpleNamespace(run=step)
    os.environ['RENUT_KEEP_TIMES_FLOOR'] = '0'  # (a tree with build folders asks their ninja for its version: not a step)

    def steps(header, stamped, *args):
        """(did a step run, is the finished stamp there afterwards)"""
        with open(os.path.join(gen, 'x_pch.h'), 'w', newline='\n') as f:
            f.write(header)
        if stamped is None:
            if os.path.exists(stamp):
                os.remove(stamp)
        else:
            with open(stamp, 'w', newline='\n') as f:
                f.write(stamped + '\n')
        calls[:], pc._POST_FROM, pc._STEP[0] = [], 0, 0
        sys.argv = ['post_codegen.py', '--gen', gen, *args]
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                pc.main()
            except Stopped:
                pass
        return bool(calls), os.path.isfile(stamp)

    check(steps(DONE, now, '--from-build') == (False, True), 'the build, a finished tree: no step')
    check(steps(DONE, now) == (True, False), 'by hand, a finished tree: the steps')
    check(steps(FRESH, now, '--from-build') == (True, False), 'the build, a fresh tree beside an old stamp: the steps, and stopped half-way no stamp is left')
    check(steps(DONE, None, '--from-build') == (True, False), 'the build, a tree a run left half-way: the steps')
    check(steps(DONE, 'other', '--from-build') == (True, False), "the build, another version's tree: the steps")
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
