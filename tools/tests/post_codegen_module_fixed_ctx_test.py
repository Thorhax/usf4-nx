#!/usr/bin/env python3
"""Port 1042 (spongebob-nx F1, 2026-12-26): a game's other modules get tools/fixed_ctx.py too (x27 holds the guest registers' address in the
whole Switch program): the run of post_codegen.py on a module folder, and a module that only gets its store cards.
tools/post_codegen.py's own step list is followed with run() replaced by a recorder.
    python tools/tests/post_codegen_module_fixed_ctx_test.py
"""
import importlib.util
import os
import sys
import tempfile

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


def steps(gen, image=None):
    """[(tool, arguments)] of a run on gen"""
    out = []
    pc.run = lambda *a: out.append((os.path.basename(a[0]), list(a[1:])))
    sys.argv = ['post_codegen.py', '--gen', gen] + (['--image', image] if image else [])
    pc.main()
    return out


with tempfile.TemporaryDirectory() as d:
    module = os.path.join(d, 'copy', 'mod')
    os.makedirs(module)
    for folder in (module, os.path.dirname(module)):
        open(os.path.join(folder, 'x_pch.h'), 'w').write('#pragma once\n')
        open(os.path.join(folder, 'x_recomp.0.cpp'), 'w').write('')
    image = os.path.join(d, 'image.bin')
    open(image, 'wb').close()
    pc.IMAGE = image
    pc.game_xex = lambda: os.path.join(d, 'none.xex')

    of_module = steps(module, image)
    puts = [i for i, (t, a) in enumerate(of_module) if t == 'fixed_ctx.py' and '--restore' not in a]
    check(puts == [len(of_module) - 1] and of_module[-1][1] == ['--gen', module], 'a module run: fixed_ctx.py is its last step')
    copy = steps(os.path.dirname(module))
    of_copy = [a for t, a in copy if t == 'fixed_ctx.py' and '--restore' not in a]
    check(of_copy == [['--gen', os.path.normpath(module)]], 'a module without an image of its own: with its store cards; the copy for '
          'measurements around it: not, as before')
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
