#!/usr/bin/env python3
"""Port 521 (lp3-nx's uam patch 9, chained-MUL postFactor): uam keeps every power of two of a chain of multiplies.

nv50_ir's ConstantFolding::tryCollapseChainedMULs folds a multiply by a power of two into the post-factor of a
neighbouring multiply (FMUL.D2/.D4/.D8, .M2/.M4/.M8: the result times 2^-3..2^3). For
    r = x * 2^k;  t = r * y;  u = t * 2^m
the first fold gave t = x * y with post-factor k, and the second then set the post-factor to m, overwriting k: one
power of two lost (Lost Planet 3's depth-of-field downsample came out 4x too bright). Patched, the second fold checks
the combined exponent k + m and leaves the multiply alone when it is out of +-3.

Each shader below is compiled with the uam named (the PC tool, tools/deko3d_build_tools.sh) to its raw Maxwell code
(-r), and every FMUL is decoded (register, constant-buffer, 19-bit and 32-bit immediate forms): its post-factor and,
for an immediate form, log2 of the immediate when it is a power of two. A shader whose only scalings are powers of two
must carry exactly their total in each output channel's chain; summed over the channels:
  - chain: (texture * 0.25).rgb * w, then (rgb, w) * 0.25: rgb channels 2^-4 each, alpha 2^-2: total -14
  - chain_up: the same with 4.0 and 2.0 (2^3 combined: one post-factor), alpha 1.0: total 9 (w * 2.0 alone would
    become w + w, an FADD, which this count cannot see)
  - single: texture.rgb * w * 0.5 (one fold): rgb 2^-1 each, alpha w alone: total -3
  - far: x * 8, * y, * 8 (6 combined: out of +-3, so a multiply stays): rgb 2^6 each, alpha 0: total 18
An FFMA or other instruction taking a power of two would hide it from the count: the test then fails as "not seen"
rather than passing, and the shaders are kept simple so that uam uses FMUL.

  python tools/tests/uam_chained_mul_test.py <uam.exe> [--expect-bug]   (exit 0: all as expected)
--expect-bug: the uam is an unpatched one, and the chains must come out short (a check that the test sees the bug).
"""
import math
import os
import struct
import subprocess
import sys
import tempfile

HEAD = '''#version 460
layout(binding = 0) uniform sampler2D t;
layout(location = 0) in vec2 uv;
layout(location = 1) in float w;
layout(location = 0) out vec4 o;
void main()
{
'''

SHADERS = {
    'chain': ('    vec4 s = texture(t, uv) * 0.25;\n'
              '    vec3 r = s.rgb * w;\n'
              '    o = vec4(r, w) * 0.25;\n', -14, -8),
    'chain_up': ('    vec4 s = texture(t, uv) * 4.0;\n'
                 '    vec3 r = s.rgb * w;\n'
                 '    o = vec4(r * 2.0, 1.0);\n', 9, 3),
    'single': ('    vec4 s = texture(t, uv);\n'
               '    o = vec4(s.rgb * w * 0.5, w);\n', -3, -3),
    'far': ('    vec4 s = texture(t, uv) * 8.0;\n'
            '    vec3 r = s.rgb * w;\n'
            '    o = vec4(r * 8.0, 0.0);\n', 18, 9),
}
# (want, what an unpatched uam gives: --expect-bug). Unpatched, 'chain' loses one 0.25 a colour channel (-8), 'chain_up'
# keeps only the 2.0 (+1 a channel: 3), and 'far' drops the separate x8 its out-of-range fold should have left (9).


def pdiv(hi):
    v = (hi >> 9) & 7
    if v == 0:
        return 0
    if v <= 3:
        return -v
    return 7 - v


def imm_log2(bits):
    f = struct.unpack('<f', struct.pack('<I', bits & 0xFFFFFFFF))[0]
    if f == 0 or not math.isfinite(f):
        return None
    e = math.log2(abs(f))
    return int(e) if e == int(e) else None


def fmuls(raw):
    """(form, post-factor, log2 of a power-of-two immediate or None) of every FMUL in the raw code."""
    words = struct.unpack('<%dQ' % (len(raw) // 8), raw[:len(raw) // 8 * 8])
    out = []
    for i, w in enumerate(words):
        if i % 4 == 0:  # the scheduling word of each group of three
            continue
        hi, lo = w >> 32, w & 0xFFFFFFFF
        if (hi & 0xFFF80000) in (0x5C680000, 0x4C680000):
            out.append(('reg' if (hi & 0xFFF80000) == 0x5C680000 else 'cbuf', pdiv(hi), None))
        elif (hi & 0xFFF80000) == 0x38680000:
            val19 = ((w >> 20) & 0x7FFFF) | (((w >> 56) & 1) << 19)
            out.append(('imm19', pdiv(hi), imm_log2(val19 << 12)))
        elif (hi >> 24) == 0x1E:
            val32 = (w >> 20) & 0xFFFFFFFF
            out.append(('imm32', 0, imm_log2(val32)))
    return out


def compile_raw(uam, src, tmp, name):
    glsl = os.path.join(tmp, name + '.frag')
    raw = os.path.join(tmp, name + '.raw')
    dksh = os.path.join(tmp, name + '.dksh')
    with open(glsl, 'w') as f:
        f.write(HEAD + src + '}\n')
    r = subprocess.run([uam, '-s', 'frag', '-o', dksh, '-r', raw, glsl], capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(raw):
        return None, r.stderr.strip()[:300]
    return open(raw, 'rb').read(), ''


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    uam = sys.argv[1]
    expect_bug = '--expect-bug' in sys.argv
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name, (src, want, buggy) in SHADERS.items():
            raw, err = compile_raw(uam, src, tmp, name)
            if raw is None:
                print('FAIL: %s did not compile: %s' % (name, err))
                failures += 1
                continue
            muls = fmuls(raw)
            unknown = [m for m in muls if m[0] in ('imm19', 'imm32') and m[2] is None]
            total = sum(m[1] + (m[2] or 0) for m in muls)
            target = buggy if expect_bug and buggy is not None else want
            ok = total == target and not unknown
            print('%s %s: %d FMUL, post-factors and powers of two total %d (%s %d)%s' % (
                'ok  ' if ok else 'FAIL', name, len(muls), total, 'bug' if expect_bug and buggy is not None else
                'want', target, '' if not unknown else ', an immediate not a power of two'))
            for m in muls:
                print('       %-5s post-factor %+d%s' % (m[0], m[1], '' if m[2] is None else ', immediate 2^%d' % m[2]))
            failures += not ok
    if failures:
        sys.exit(1)
    print('uam_chained_mul: all as expected' + (' (the bug seen)' if expect_bug else ''))


if __name__ == '__main__':
    main()
