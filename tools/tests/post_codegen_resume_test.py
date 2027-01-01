#!/usr/bin/env python3
"""Port 1051 (smwos-nx F8, 2026-12-26): a run of tools/post_codegen.py that goes on from a saved tree (RENUT_POST_FROM) keeps the header with
the macros of the steps it leaves out; a whole run over other steps' work puts the generator's back, as before; a module's own run does not
get the switches (its steps are counted from 1).
    python tools/tests/post_codegen_resume_test.py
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


FRESH, DONE = '#pragma once\n// generated\n', '#pragma once\n// port: macros (tools/one.py)\n'
with tempfile.TemporaryDirectory() as d:
    gen = os.path.join(d, 'copy')
    os.makedirs(gen)
    open(os.path.join(gen, 'x_recomp.0.cpp'), 'w').write('')
    pc.IMAGE = os.path.join(d, 'image.bin')
    open(pc.IMAGE, 'wb').close()
    pc.game_xex = lambda: os.path.join(d, 'none.xex')
    calls = []
    pc.subprocess = types.SimpleNamespace(run=lambda a, cwd=None, env=None: calls.append((a, env)) or types.SimpleNamespace(returncode=0))

    def header_after(post_from):
        open(os.path.join(gen, 'x_pch.h'), 'w', newline='\n').write(DONE)
        open(os.path.join(gen, pc.codegen_stamp.HEADER), 'w', newline='\n').write(FRESH)
        pc._POST_FROM, pc._STEP[0] = post_from, 0
        sys.argv = ['post_codegen.py', '--gen', gen]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            pc.main()
        return open(os.path.join(gen, 'x_pch.h')).read(), 'WARNING' in out.getvalue()

    check(header_after(0) == (FRESH, True), "a whole run over other steps' work: the generator's header, with the warning")
    check(header_after(20) == (DONE, False), 'a run from step 20: the header stays, no warning')

    os.environ['RENUT_POST_FROM'] = '20'
    pc._POST_FROM, pc._STEP[0], calls[:] = 0, 0, []
    with contextlib.redirect_stdout(io.StringIO()):
        pc.run(pc.__file__, '--gen', 'module')
        pc.run(pc.tool('store_cards.py'), '--gen', 'module')
    check('RENUT_POST_FROM' not in calls[0][1] and len(calls[0][1]) > 3 and calls[1][1] is None, "a module's own run does not get RENUT_POST_FROM")
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
