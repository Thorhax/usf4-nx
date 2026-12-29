"""tools/uam_age.py (port 2095): python tools/tests/uam_age_test.py"""
import io
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import uam_age  # noqa: E402

bad = 0


def check(what, got, want):
    global bad
    print('%-5s %s' % ('ok' if got == want else 'WRONG', what))
    bad += got != want


with tempfile.TemporaryDirectory() as t:
    src = os.path.join(t, 'uam')
    os.makedirs(os.path.join(src, 'codegen'))
    os.makedirs(os.path.join(src, 'test'))
    tool = os.path.join(t, 'uam.exe')
    files = {'a': os.path.join(src, 'codegen', 'a.cpp'), 'note': os.path.join(src, 'PATCHES.md'), 'test': os.path.join(src, 'test', 't.cpp'), 'tool': tool}
    for p in files.values():
        open(p, 'w').close()

    def ask(**times):
        for k, v in times.items():
            os.utime(files[k], (v, v))
        said = io.StringIO()
        r = uam_age.warn(tool, src, said)
        return r, said.getvalue().count('\n')

    check('a tool newer than its source: nothing said', ask(a=1000, note=1000, test=1000, tool=2000), (False, 0))
    check('of the same time: nothing said', ask(a=2000), (False, 0))
    check('a source file newer than the tool: one line', ask(a=3000), (True, 1))
    check('only the notes or a test newer: nothing said', ask(a=1000, note=9000, test=9000), (False, 0))
    os.remove(tool)
    check('no tool: nothing said', uam_age.warn(tool, src, io.StringIO()), False)
for f in ('deko3d_shaders.py', 'deko3d_variant_cache.py'):
    text = open(os.path.join(ROOT, 'tools', f), encoding='utf-8').read()
    check(f + ' asks', 'import uam_age' in text and 'uam_age.warn(UAM)' in text, True)
print('uam_age_test: %s' % ('FAIL' if bad else 'ok'))
sys.exit(bool(bad))
