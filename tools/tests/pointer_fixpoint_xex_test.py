#!/usr/bin/env python3
"""Port 2057: tools/pointer_fixpoint.py's scratch code generation reads the program that the port's manifest names."""
import os
import re
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import pointer_fixpoint as pf  # noqa: E402

bad = 0


def check(ok, what):
    global bad
    print('%s  %s' % ('ok  ' if ok else 'FAIL', what))
    bad += not ok


def generated_from(d):
    """The file_path that the scratch manifest names (the generator itself is left out)."""
    out = os.path.join(d, 'scratch')
    os.makedirs(out, exist_ok=True)
    pf.subprocess = types.SimpleNamespace(run=lambda *a, **k: None, STDOUT=None)
    pf.scratch_codegen('rexglue', out, {})
    named = re.search(r'^file_path = "([^"]+)"', open(os.path.join(out, 'renut_manifest.toml')).read(), re.M).group(1)
    return os.path.normcase(os.path.normpath(named))


def same(a, b):
    return a == os.path.normcase(os.path.realpath(b))


with tempfile.TemporaryDirectory() as d:
    pf.APP, pf.MANIFEST, pf.OVERRIDES = os.path.join(d, 'app'), os.path.join(d, 'app', 'renut_manifest.toml'), os.path.join(d, 'app', 'overrides.toml')
    for folder in ('app/assets', 'tu1'):
        os.makedirs(os.path.join(d, folder))
        open(os.path.join(d, folder, 'default.xex'), 'w').close()
    disc, update = os.path.join(d, 'app', 'assets', 'default.xex'), os.path.join(d, 'tu1', 'default.xex')
    check(same(generated_from(d), disc), 'no manifest: app/assets/default.xex')

    def manifest(text):
        open(pf.MANIFEST, 'w').write(text)

    manifest('[project]\nname = "x"\n\n[entrypoint]\nfile_path = "../tu1/default.xex"\n\n[[modules]]\nfile_path = "assets/other.dll"\n')
    check(same(generated_from(d), update), 'the entrypoint\'s program, where the title update lies beside it')
    manifest('[[modules]]\nfile_path = "assets/other.dll"\n')
    check(same(generated_from(d), disc), 'a module\'s file is not taken for the main program\'s')
    manifest('[entrypoint]\nfile_path = "../gone/default.xex"\n')
    check(same(generated_from(d), disc), 'a file that is not there: as before')
    manifest('[entrypoint\n')
    check(same(generated_from(d), disc), 'a manifest that is no TOML: as before')
    pf.XEX = os.path.join(d, 'tu1', 'default.xex')
    check(same(generated_from(d), update), '--module: that module\'s own')
print('pointer_fixpoint_xex_test: ' + ('%d FAILED' % bad if bad else 'all hold'))
sys.exit(1 if bad else 0)
