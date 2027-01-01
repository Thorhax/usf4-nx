"""Port 551 (uam patch 12, from vivapinata-nx's 394a4ca0): 32 vertex inputs instead of 16 (Mesa's GLSL front end stopped
at 16; Maxwell, uam's attribute mapping and plume take 32).

Without a uam: tools/deko3d_glsl.py's convert() takes 17 and 32 vertex inputs (the vin map in the banjo-dk line), refuses
33, refuses 17 again with RENUT_UAM_VERTEX_INPUTS=16 (the kill switch) and ignores a value outside 1..32.
With a uam: shaders reading 16, 18 and 32 inputs (every one used) compile and their final nv50 IR (UAM_IR_DEBUG=1) reads
exactly the generic attributes 0..N-1 (a[0x80 + 16 n]); 33 is refused with an error, not a crash.

    python tools/tests/uam_vertex_inputs_test.py                         (the convert() checks only)
    python tools/tests/uam_vertex_inputs_test.py <uam.exe>               (exit 0: all pass)
    python tools/tests/uam_vertex_inputs_test.py <uam.exe> --expect-bug  (exit 0: an unpatched uam refuses 18)

The PC tool: tools/deko3d_build_tools.sh (out/deko3d_tools/uam-build/uam.exe).
"""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import deko3d_glsl  # noqa: E402

ANSI = re.compile(r'\x1b\[[0-9;]*m')
failures = 0


def check(ok, what):
    global failures
    if not ok:
        print('FAIL:', what)
        failures += 1


def vulkan_glsl(n):
    """A SPIRV-Cross-shaped vertex shader reading n vec4 inputs, all used."""
    lines = ['#version 460', 'layout(location = 0) out vec4 out_var_C;']
    lines += [f'layout(location = {i}) in vec4 in_var_A{i};' for i in range(n)]
    lines += ['void main()', '{', '    vec4 s = vec4(0.0);']
    lines += [f'    s += in_var_A{i} * {float(i + 1)};' for i in range(n)]
    lines += ['    out_var_C = s;', '    gl_Position = in_var_A0;', '}']
    return '\n'.join(lines) + '\n'


def uam_glsl(n):
    lines = ['#version 460', 'layout(location = 0) out vec4 col;']
    lines += [f'layout(location = {i}) in vec4 a{i};' for i in range(n)]
    lines += ['void main() {', '  vec4 s = vec4(0.0);']
    lines += [f'  s += a{i} * float({i + 1});' for i in range(n)]
    lines += ['  col = s;', '  gl_Position = a0;', '}']
    return '\n'.join(lines) + '\n'


def convert_vin(n):
    out = deko3d_glsl.convert(vulkan_glsl(n), 'vert', None)
    text = out[0] if isinstance(out, tuple) else out
    m = re.search(r'banjo-dk .*\bvin=([0-9,]*)', text)
    return m.group(1) if m else None


def refused(n):
    try:
        convert_vin(n)
        return False
    except deko3d_glsl.Unsupported:
        return True


def convert_checks():
    saved = os.environ.pop('RENUT_UAM_VERTEX_INPUTS', None)
    try:
        check(convert_vin(17) == ','.join(str(i) for i in range(17)), '17 inputs: converted, vin map 0..16')
        check(convert_vin(32) == ','.join(str(i) for i in range(32)), '32 inputs: converted, vin map 0..31')
        check(refused(33), '33 inputs: refused')
        os.environ['RENUT_UAM_VERTEX_INPUTS'] = '16'
        check(refused(17) and not refused(16), 'RENUT_UAM_VERTEX_INPUTS=16: 17 refused, 16 taken (as before)')
        for bad in ('0', '33', 'x', ''):
            os.environ['RENUT_UAM_VERTEX_INPUTS'] = bad
            check(deko3d_glsl.max_vertex_inputs() == 32, f'RENUT_UAM_VERTEX_INPUTS={bad!r} ignored (32)')
    finally:
        os.environ.pop('RENUT_UAM_VERTEX_INPUTS', None)
        if saved is not None:
            os.environ['RENUT_UAM_VERTEX_INPUTS'] = saved


def compile_with(uam, n):
    """(return code, whether a DKSH was written, the generic attributes the final IR reads)."""
    with tempfile.TemporaryDirectory() as d:
        src, dksh = os.path.join(d, 'v.glsl'), os.path.join(d, 'v.dksh')
        with open(src, 'w', encoding='utf-8') as f:
            f.write(uam_glsl(n))
        r = subprocess.run([uam, '-s', 'vert', '-o', dksh, src], env=dict(os.environ, UAM_IR_DEBUG='1'),
                           capture_output=True, text=True)
        text = ANSI.sub('', r.stdout + r.stderr)
        attrs = sorted({(int(a, 16) - 0x80) // 16 for a in re.findall(r'a\[(0x[0-9a-f]+)\]', text)
                        if 0x80 <= int(a, 16) < 0x80 + 32 * 16})
        return r.returncode, os.path.exists(dksh), attrs


def uam_checks(uam, expect_bug):
    if expect_bug:
        rc, made, _ = compile_with(uam, 18)
        check(rc != 0 and not made, 'an unpatched uam refuses 18 inputs')
        return
    for n in (16, 18, 32):
        rc, made, attrs = compile_with(uam, n)
        check(rc == 0 and made, f'{n} inputs: compiled')
        check(attrs == list(range(n)), f'{n} inputs: the IR reads generic attributes 0..{n - 1} (read {attrs})')
    rc, made, _ = compile_with(uam, 33)
    # A crash on Windows is an NTSTATUS such as 0xC0000005, not a small error code.
    check(rc != 0 and rc < 256 and not made, f'33 inputs: refused with an error, not a crash (exit {rc})')


def main():
    convert_checks()
    if len(sys.argv) >= 2:
        uam = os.path.abspath(sys.argv[1])  # CreateProcess does not take a relative path with folders in it
        if not os.path.isfile(uam):
            raise SystemExit('no uam at ' + uam)
        uam_checks(uam, '--expect-bug' in sys.argv[2:])
    print('uam_vertex_inputs_test:', 'all pass' if not failures else f'{failures} failed')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
