"""Port 837 (pes13-nx, chaves-kart-nx): the build tools off Windows: deko3d_host_shader.py's --dxc takes a command
(`wine dxc.exe`), deko3d_shader_package.py's zstd can be named by ZSTD (and stays the same without it), zxcb_pack.cpp has
its POSIX main beside the Windows one.

    python tools/tests/tool_portability_test.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
bad = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


host = read('tools/deko3d_host_shader.py')
if "ap.add_argument('--dxc', nargs='+', required=True)" not in host or "subprocess.run([*a.dxc, '-T'" not in host:
    bad.append('--dxc is not a command')
# A bad call still fails the way it did (the missing arguments), with the new --dxc form parsed first.
r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'tools', 'deko3d_host_shader.py'), '--dxc', 'wine', 'dxc.exe'],
                   capture_output=True, text=True)
if r.returncode == 0 or '--spirv-cross' not in r.stderr:
    bad.append('the argument check changed: %r' % r.stderr[-200:])

code = "import os,sys; sys.path.insert(0, %r); import deko3d_shader_package as p; print(p.ZSTD)" % os.path.join(ROOT, 'tools')
env = dict(os.environ)
env.pop('ZSTD', None)
plain = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, env=env, cwd=ROOT)
env['ZSTD'] = 'my-zstd'
named = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, env=env, cwd=ROOT)
if plain.returncode or named.returncode:
    bad.append('deko3d_shader_package did not import: %r' % (plain.stderr or named.stderr)[-200:])
else:
    want = r'C:\devkitPro\msys2\usr\bin\zstd.exe' if os.name == 'nt' else 'zstd'
    if plain.stdout.strip() != want:
        bad.append('the default zstd changed: %r' % plain.stdout)
    if named.stdout.strip() != 'my-zstd':
        bad.append('ZSTD is not read: %r' % named.stdout)

z = read('tools/zxcb_pack.cpp')
if '#ifdef _WIN32\nint wmain(' not in z or '#else\nint main(int argc, char **argv) {' not in z or z.count('#endif') < 2:
    bad.append('zxcb_pack has no POSIX main')
for b in bad:
    print('FAIL:', b)
print('tool_portability_test:', 'FAILED' if bad else 'ok')
sys.exit(1 if bad else 0)
