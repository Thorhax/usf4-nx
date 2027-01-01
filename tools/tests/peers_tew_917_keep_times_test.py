"""Port 917 (evil_within-nx dbd9f88a): tools/post_codegen.py's keep_unchanged_times takes the manifest's included tomls
(overrides.toml, perf_overrides.toml) as inputs (RENUT_KEEP_TIMES_INCLUDES=0: the old list).
Port 1184 (mf2_nx): a kept file keeps its old time though an input is newer, unless the build tool needs the floor; with
ninja found, a small build shows that ninja then compiles the changed file alone and has nothing to do after it.

    python tools/tests/peers_tew_917_keep_times_test.py
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('post_codegen', os.path.join(HERE, '..', 'post_codegen.py'))
pc = importlib.util.module_from_spec(spec)
argv = sys.argv
sys.argv = ['post_codegen.py']
spec.loader.exec_module(pc)
sys.argv = argv
failures = 0


def check(ok, what):
    global failures
    print(('ok  ' if ok else 'FAIL'), what)
    failures += not ok


with tempfile.TemporaryDirectory() as root:
    app = os.path.join(root, 'app')
    gen = os.path.join(app, 'generated')
    os.makedirs(gen)
    pc.APP = app
    names = [os.path.basename(p) for p in pc.generator_inputs(gen)]
    check('overrides.toml' in names and 'perf_overrides.toml' in names, 'both included tomls are inputs')
    os.environ['RENUT_KEEP_TIMES_INCLUDES'] = '0'
    names = [os.path.basename(p) for p in pc.generator_inputs(gen)]
    check('overrides.toml' not in names and 'renut_config.toml' in names, 'switch off: the old list')
    del os.environ['RENUT_KEEP_TIMES_INCLUDES']
    # behaviour: a generated file with unchanged text is kept at its old time, but not older than the newest input
    f = os.path.join(gen, 'a.cpp')
    open(f, 'w').write('x')
    old = time.time_ns() - 100 * 10**9
    os.utime(f, ns=(old, old))
    import hashlib
    digest = hashlib.blake2b(b'x', digest_size=16).hexdigest()
    json.dump({'a.cpp': [digest, old]}, open(os.path.join(gen, 'codegen.times.json'), 'w'))
    ov = os.path.join(app, 'overrides.toml')
    open(ov, 'w').write('')
    newer = time.time_ns() - 10 * 10**9
    os.utime(ov, ns=(newer, newer))
    pc.keep_unchanged_times(gen)
    check(abs(os.stat(f).st_mtime_ns - old) < 10**6, 'port 1184: a kept file has its old time')
    os.environ['RENUT_KEEP_TIMES_FLOOR'] = '1'
    pc.keep_unchanged_times(gen)
    check(os.stat(f).st_mtime_ns >= newer - 10**6, 'a kept file is not older than the edited overrides.toml')
    os.environ['RENUT_KEEP_TIMES_FLOOR'] = '0'
    check(not pc.times_floor_needed(), 'switched off')
    del os.environ['RENUT_KEEP_TIMES_FLOOR']
    # which build tools need the floor
    check(not pc.times_floor_needed(), 'no build folder: no floor')
    out = os.path.join(app, 'out', 'pc')
    os.makedirs(out)
    fake = os.path.join(root, 'ninja.bat' if os.name == 'nt' else 'ninja')
    for program, version, need in ((fake, '1.13.2', False), (fake, '1.12.0', False), (fake, '1.11.1', True), (fake, '1.8.2', True),
                                   (fake, 'what', True), (os.path.join(root, 'make'), '4', True), (os.path.join(root, 'ninja9'), '1.13', True)):
        if program == fake:
            open(fake, 'w').write(f'@echo {version}\n' if os.name == 'nt' else f'#!/bin/sh\necho {version}\n')
            os.chmod(fake, 0o755)
        open(os.path.join(out, 'CMakeCache.txt'), 'w').write(f'A:STRING=1\nCMAKE_MAKE_PROGRAM:FILEPATH={program}\nB:STRING=2\n')
        check(pc.times_floor_needed() == need, f'{os.path.basename(program)} {version}: floor {"kept" if need else "not needed"}')

# port 1184 with ninja itself: the generator's step as CMake writes it (restat, deps = gcc)
GEN = """import json, os
old = json.load(open('times.json')) if os.path.exists('times.json') else {}
new = {}
for i, src in enumerate(('a.toml', 'b.toml')):
    t, out = open(src).read(), f'o{i}.c'
    open(out, 'w').write(t)
    if old.get(out) and old[out][0] == t:
        os.utime(out, ns=(old[out][1],) * 2)
    new[out] = [t, os.stat(out).st_mtime_ns]
json.dump(new, open('times.json', 'w'))
open('stamp', 'w').write('x')
open('d.d', 'w').write('stamp o0.c o1.c: a.toml b.toml\\n')
"""
ninja = shutil.which('ninja')
if not ninja:
    print('skip ninja is not here')
else:
    with tempfile.TemporaryDirectory() as d:
        write = lambda name, text: open(os.path.join(d, name), 'w').write(text)  # noqa: E731
        write('gen.py', GEN)
        write('copy.py', 'import shutil, sys\nshutil.copyfile(*sys.argv[1:3])\n')
        py = sys.executable.replace('\\', '/')
        write('build.ninja', f'rule G\n  command = "{py}" gen.py\n  restat = 1\n  depfile = d.d\n  deps = gcc\n'
              f'rule C\n  command = "{py}" copy.py $in $out\nbuild stamp o0.c o1.c: G gen.py\n'
              'build o0.o: C o0.c\nbuild o1.o: C o1.c\ndefault o0.o o1.o\n')
        write('a.toml', '1')
        write('b.toml', '1')
        run = lambda: subprocess.run([ninja, '-v'], cwd=d, capture_output=True, text=True).stdout  # noqa: E731
        check(run().count('copy.py') == 2, 'ninja: the first build compiles both')
        for by_hand in (False, True):
            time.sleep(1.1)
            write('a.toml', f'2{by_hand}')
            if by_hand:
                subprocess.run([sys.executable, 'gen.py'], cwd=d)
            got = run()
            check(got.count('copy.py') == 1 and 'copy.py o0.c' in got, 'ninja: only the changed file' + (' (generated by hand)' if by_hand else ''))
            check('no work to do' in run(), 'ninja: then nothing to do')
sys.exit(1 if failures else 0)
