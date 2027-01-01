#!/usr/bin/env python3
"""Port 981 (rr6-nx's sync, 2026-12-19): the Switch shader package's .incbin path relative to app/.
Checks:
  - incbin_path() in tools/deko3d_shader_package.py and tools/renut_switch_shader_cache.py: a file under app/ gives its
    path relative to app/ with forward slashes; one outside app/ but on its drive gives a ../ path; RENUT_INCBIN_RELATIVE=0
    the absolute path, as before;
  - app/cmake/banjo_renut_gpu.cmake gives both generated sources -Wa,-I${CMAKE_SOURCE_DIR} and -fno-lto (port 989);
  - with devkitA64's g++ (if installed): a .cpp whose __asm__ .incbins "out/x/blob.bin", compiled from another folder with
    -Wa,-I<app>, takes the blob's bytes (and fails without the -I, so the path is not found by chance);
  - port 989: in an LTO link too, with -fno-lto on that source (without it the link does not find the file).
  python tools/tests/incbin_relative_test.py
"""
import importlib
import os
import shutil
import subprocess
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


os.environ.pop('RENUT_INCBIN_RELATIVE', None)
for name in ('deko3d_shader_package', 'renut_switch_shader_cache'):
    mod = importlib.import_module(name)
    app = os.path.join(ROOT, 'app')
    check(mod.incbin_path(os.path.join(app, 'out', 'renut_switch', 'deko3d_glsl.bin')) == 'out/renut_switch/deko3d_glsl.bin',
          f'{name}: a file under app/ relative to app/')
    check(mod.incbin_path(os.path.join(ROOT, 'scratch', 'x.bin')) == '../scratch/x.bin', f'{name}: outside app/: ../')
    os.environ['RENUT_INCBIN_RELATIVE'] = '0'
    got = mod.incbin_path(os.path.join(app, 'out', 'renut_switch', 'deko3d_glsl.bin'))
    check(os.path.isabs(got) and '\\' not in got, f'{name}: RENUT_INCBIN_RELATIVE=0 absolute, forward slashes ({got})')
    os.environ.pop('RENUT_INCBIN_RELATIVE', None)

cm = open(os.path.join(ROOT, 'app', 'cmake', 'banjo_renut_gpu.cmake'), encoding='utf-8').read()
check(cm.count('COMPILE_OPTIONS "-Wa,-I${CMAKE_SOURCE_DIR};-fno-lto"') == 2,
      'both generated sources get -Wa,-I${CMAKE_SOURCE_DIR} and -fno-lto')

gxx = shutil.which('aarch64-none-elf-g++') or (r'C:\devkitPro\devkitA64\bin\aarch64-none-elf-g++.exe'
                                                if os.path.isfile(r'C:\devkitPro\devkitA64\bin\aarch64-none-elf-g++.exe') else None)
if gxx:
    d = tempfile.mkdtemp(prefix='incbin_')
    app, build = os.path.join(d, 'app'), os.path.join(d, 'build')
    os.makedirs(os.path.join(app, 'out', 'x'))
    os.makedirs(build)
    blob = b'RENUT-INCBIN-TEST-' + os.urandom(8).hex().encode()
    open(os.path.join(app, 'out', 'x', 'blob.bin'), 'wb').write(blob)
    src = os.path.join(app, 't.cpp')
    open(src, 'w').write('__asm__(".section .rodata.t,\\"a\\"\\n.global g_t\\ng_t:\\n.incbin \\"out/x/blob.bin\\"\\n.previous\\n");\n')
    obj = os.path.join(build, 't.o')
    r = subprocess.run([gxx, '-c', src, '-o', obj, '-Wa,-I' + app.replace('\\', '/')], cwd=build, capture_output=True, text=True)
    check(r.returncode == 0 and blob in open(obj, 'rb').read(), 'with -Wa,-I<app> the blob is embedded: ' + r.stderr[-200:])
    r = subprocess.run([gxx, '-c', src, '-o', obj + '2'], cwd=build, capture_output=True, text=True)
    check(r.returncode != 0, 'without the -I the relative path is not found (from the build folder)')
    # port 989: an LTO link, the blob's source with and without -fno-lto
    main_cpp = os.path.join(app, 'm.cpp')
    open(main_cpp, 'w').write('extern const char g_t[]; int main() { return g_t[0]; }\nextern "C" void _exit(int) { for (;;); }\n')
    inc = '-Wa,-I' + app.replace('\\', '/')
    subprocess.run([gxx, '-O2', '-flto', '-c', main_cpp, '-o', os.path.join(build, 'm.o')], cwd=build, capture_output=True)
    for extra, want in ((['-fno-lto'], True), ([], False)):
        elf = os.path.join(build, 'a.elf')
        if os.path.exists(elf):
            os.remove(elf)
        subprocess.run([gxx, '-O2', '-flto', '-c', src, '-o', obj, inc] + extra, cwd=build, capture_output=True)
        subprocess.run([gxx, '-O2', '-flto=1', '-nostartfiles', '-Wl,-e,main', os.path.join(build, 'm.o'), obj, '-o', elf],
                       cwd=build, capture_output=True)
        got = os.path.exists(elf) and blob in open(elf, 'rb').read()
        check(got == want, 'an LTO link %s -fno-lto on the source: %s' % ('with' if extra else 'without', 'embedded' if got else 'not embedded'))
else:
    print('incbin_relative_test: no aarch64-none-elf-g++, the assembler part skipped')

print('incbin_relative_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
