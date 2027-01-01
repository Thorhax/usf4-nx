#!/usr/bin/env python3
"""Port 753: a PGO profile only for sources at the path it was trained at. tools/pgo_merge.py and app/CMakeLists.txt make
the same hash of that path; the configure stops on another one and goes on with RENUT_PGO_OTHER_PATH; tools/
pgo_profile_check.py reads GCC's warnings; tools/with_drive.py refuses what it cannot map.
  python tools/tests/pgo_path_test.py      (the configure's part needs cmake on the PATH or in Visual Studio)
"""
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import pgo_merge  # noqa: E402
import pgo_profile_check as check  # noqa: E402

bad = []


def ok(cond, what):
    if not cond:
        bad.append(what)


ok(pgo_merge.source_root_hash('d:\\a\\b') == pgo_merge.source_root_hash('D:/a/b/'), 'the same path, two spellings')
ok(pgo_merge.source_root_hash('D:/a/b') != pgo_merge.source_root_hash('C:/a/b'), 'another drive')

text = ("x.cpp:9:1: warning: profile for function 'void a(int)' not found in profile data [-Wmissing-profile]\n"
        "x.cpp:9:1: warning: profile for function 'void a(int)' not found in profile data [-Wmissing-profile]\n"
        "y.h:8:3: warning: source locations for function 'b' have changed, the profile data may be out of date\n")
# port 2082: a function that only stands at another line keeps its counts (no loss); one of another shape does not
ok(check.count(text) == (1, 0, False, 1), 'the warnings counted: %s' % (check.count(text),))
text += "z.h:9:3: warning: number of counters in profile data for function 'c' does not match its profile data (counter 'arcs', expected 9 and have 7)\n"
text += "z.h:9:3: warning: source locations for function 'c' have changed, the profile data may be out of date\n"
ok(check.count(text) == (1, 1, False, 1), 'the warnings counted: %s' % (check.count(text),))
ok(check.count('') == (0, 0, False, 0), 'no warnings')
c = check.checked('g++ -fprofile-use=P -fprofile-prefix-path=X -Wno-missing-profile -Wno-coverage-mismatch -o o.obj -c s', 'W')
ok('-Wno-missing-profile' not in c and '-fprofile-prefix-path=W' in c and '-Wmissing-profile' in c and '-o o.obj' in c, c)
# Port 817 (tekken6-nx): Ninja quotes the flag when the path has a space; the quoted one is replaced whole (no stray quote).
c = check.checked('g++ "-fprofile-prefix-path=S:\\\\Tekken 6\\\\src" -fprofile-use=P -o o.obj -c s', 'W X')
ok(c.count('-fprofile-prefix-path=') == 1 and '"-fprofile-prefix-path=W X"' in c and 'Tekken' not in c and '"S:' not in c, c)
c = check.checked('g++ -fprofile-prefix-path=S:/a/b -fprofile-use=P -o o.obj -c s', 'W')
ok(c.count('-fprofile-prefix-path=') == 1 and 'S:/a/b' not in c, c)

if os.name == 'nt':
    for args in ([], ['D'], ['D:', os.path.join(ROOT, 'no-such-folder'), 'cmd'], [ROOT[:2], ROOT, 'cmd']):
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'with_drive.py'), *args], capture_output=True)
        ok(r.returncode != 0, 'with_drive took %s' % args)

# (Visual Studio's first: MSYS2's cmake does not take a Windows path)
cmake = next(iter(glob.glob(
    r'C:\Program Files*\Microsoft Visual Studio\*\*\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe')),
    None) or shutil.which('cmake')
source = open(os.path.join(ROOT, 'app', 'CMakeLists.txt'), encoding='utf-8').read()
m = re.search(r'\n( *option\(RENUT_PGO_OTHER_PATH .*?)\n *# -fprofile-correction:', source, re.S)
ok(m, 'the configure has no rule')
if m and cmake:
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, 'base', 'app'))
        profile = os.path.join(d, 'profile')
        os.makedirs(profile)
        script = os.path.join(d, 't.cmake')
        open(script, 'w', encoding='utf-8').write(
            'set(CMAKE_CURRENT_SOURCE_DIR "%s")\nset(_banjo_pgo_profile "%s")\nif(NOT DEFINED RENUT_PGO_OTHER_PATH)\n'
            'set(RENUT_PGO_OTHER_PATH OFF)\nendif()\n%s\nmessage(STATUS "went on")\n' % (
                os.path.join(d, 'base', 'app').replace('\\', '/'), profile.replace('\\', '/'),
                re.sub(r'\n? *option\([^\n]*\n', '\n', '\n' + m.group(1), count=1)))
        stamp = os.path.join(profile, 'source_root.sha256')

        def run(*args):
            r = subprocess.run([cmake, *args, '-P', script], capture_output=True, text=True)
            return r.returncode, r.stdout + r.stderr
        code, out = run()
        ok(code == 0 and 'does not say' in out and 'went on' in out, 'a profile from before: ' + out[-200:])
        open(stamp, 'w').write(pgo_merge.source_root_hash(os.path.join(d, 'base')) + '\n')
        code, out = run()
        ok(code == 0 and 'another path' not in out and 'went on' in out, 'the same path: ' + out[-200:])
        open(stamp, 'w').write(pgo_merge.source_root_hash('Q:/elsewhere') + '\n')
        code, out = run()
        ok(code != 0 and 'went on' not in out, 'another path went through: ' + out[-200:])
        code, out = run('-DRENUT_PGO_OTHER_PATH=ON')
        ok(code == 0 and 'went on' in out, 'the switch: ' + out[-200:])
elif m:
    print('pgo_path_test: no cmake here: the configure\'s part left out')

print('pgo_path_test:', 'PASS' if not bad else 'FAIL: ' + '; '.join(bad))
sys.exit(1 if bad else 0)
