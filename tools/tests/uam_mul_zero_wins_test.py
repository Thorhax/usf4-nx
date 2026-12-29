"""Port 612 (uam patch 14): uam compiles every float multiply in the Xenos' rule, 0 times anything is 0 (infinity and
NaN too), as Maxwell's FMUL.FMZ / FFMA.FMZ (nv50 IR: `dnz`), unless banjo flag 536870912 asks for IEEE products. This
compiles shaders with the uam given and reads its final nv50 IR (UAM_IR_DEBUG=1):
  - default flags: every float mul / mad / fma (a product, a product plus a sum, a dot, a multi-use product added
    later) carries dnz, none carries dnz and ftz together;
  - with flag 536870912: no dnz anywhere;
  - the same number of instructions both ways for each shader (the rule costs no instruction: the MUL + ADD fusion
    into a MAD still happens with dnz on Maxwell), and different DKSH bytes (the FMZ bits).

    python tools/tests/uam_mul_zero_wins_test.py <uam.exe>     (exit 0: all pass)

The PC tool: tools/deko3d_build_tools.sh (out/deko3d_tools/uam-build/uam.exe).
"""
import os
import re
import subprocess
import sys
import tempfile

DEFAULT_FLAGS = 1471  # uam's and the NRO's default (banjo_renut_tuning.cpp Deko3DUamFlags)
IEEE_FLAG = 536870912

HEAD = '''#version 460
layout(std140, binding = 0) uniform U { vec4 c; vec4 d; vec4 e; };
layout(location = 0) in vec4 v;
layout(location = 0) out vec4 col;
void main() {
  %s
}
'''

CASES = [
    ('mul', 'col = c * v;'),
    ('mad', 'col = c * v + d;'),
    ('dot', 'col = vec4(dot(c.xyz, v.xyz), dot(c, v), dot(d.xy, v.zw), 1.0);'),
    ('multi_use_then_add', 'vec4 m = c * v; col = vec4(m.x + d.x, m.y + d.y, m.z * e.z, m.w);'),
    ('mixed', 'vec4 n = normalize(v); col = vec4(dot(n.xyz, c.xyz) * d.x + e.x, n.y * c.w, '
              'max(dot(n, d), 0.0) * e.y, c.x * v.x * d.y);'),
]
ANSI = re.compile(r'\x1b\[[0-9;]*m')


def compile_case(uam, glsl, flags):
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, 'case.glsl')
        out = os.path.join(d, 'case.dksh')
        with open(src, 'w', encoding='utf-8') as f:
            f.write(glsl)
        env = dict(os.environ, UAM_IR_DEBUG='1', UAM_BANJO_FLAGS=str(flags))
        r = subprocess.run([uam, '-s', 'frag', '-o', out, src], env=env, capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit('uam failed: ' + r.stderr[-400:])
        text = ANSI.sub('', r.stdout + r.stderr)
        dksh = open(out, 'rb').read()
    listings, cur = [], []
    for line in text.splitlines():
        m = re.match(r'\s*(\d+): (.*)', line)
        if not m:
            continue
        if m.group(1) == '0' and cur:
            listings.append(cur)
            cur = []
        cur.append(m.group(2))
    if cur:
        listings.append(cur)
    if not listings:
        raise SystemExit('no IR printed (UAM_IR_DEBUG not supported by this uam?)')
    return listings[-1], dksh


def products(ir):
    return [l for l in ir if re.match(r'(mul|mad|fma) ', l) and ' f32 ' in l + ' ']


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    uam = sys.argv[1]
    failures = 0
    for name, body in CASES:
        glsl = HEAD % body
        on_ir, on_dksh = compile_case(uam, glsl, DEFAULT_FLAGS)
        off_ir, off_dksh = compile_case(uam, glsl, DEFAULT_FLAGS | IEEE_FLAG)
        on_p, off_p = products(on_ir), products(off_ir)
        no_dnz = [l for l in on_p if ' dnz ' not in l]
        both = [l for l in on_ir if ' dnz ' in l and ' ftz ' in l]
        off_dnz = [l for l in off_ir if ' dnz ' in l]
        ok = bool(on_p) and not no_dnz and not both and not off_dnz and len(on_ir) == len(off_ir) and \
            on_dksh != off_dksh
        print('%-20s %d products, %d without dnz; instructions %d (FMZ) / %d (IEEE); DKSH %s%s' % (
            name, len(on_p), len(no_dnz), len(on_ir), len(off_ir),
            'differs' if on_dksh != off_dksh else 'SAME', '' if ok else '   FAIL'))
        for l in no_dnz[:3] + both[:3] + off_dnz[:3]:
            print('    ' + l)
        failures += 0 if ok else 1
    print('uam_mul_zero_wins: ' + ('all pass' if not failures else '%d failed' % failures))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
