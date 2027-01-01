"""Ports 1203 to 1209 (fh1-nx, KazekiKitten, its uam patches 20 to 26, 2026-12-26). One compiler against itself with the
patches undone (UAM_BANJO_FLAGS2=1016), or an older compiler (--old) against it:

  1. small shaders of each patch: the same outputs and discards on 8192 inputs a shader (tools/nvir_equiv.py: zeros, -0,
     NaN, infinities and denormals among them), the new code without the longer form, every result waited for
     (tools/uam_hazards.py);
  2. near misses of each patch: the same code as without it;
  3. random shaders (a fixed seed) of nested switches, do-while(false) loops, integer tests, clamps, sizes and masks;
  4. ports 1208 and 1209: the two faults of Mesa these tools found, there without the fix and gone with it; and the tools
     find what they should: a changed shader is DIFFERENT, a missing barrier a hazard;
  5. port 1205 (UAM_BANJO_FLAGS2=1024): never more registers in steps of 8 or more scratch memory, the same outputs;
  6. port 1206: "#define DK_MIN_GPRS N" raises the count in the program header and changes no instruction.

    python tools/tests/uam_exact_forms_test.py <uam.exe> [--old <uam.exe>] [--random 40]        (numpy)
"""
import argparse
import os
import random
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nvir_equiv  # noqa: E402
import uam_hazards  # noqa: E402

FLAGS = 13708735  # the first word as the renderer and tools/dksh_precompile have it on the console
UNDONE = 1016     # the second word: patches 20 to 26 undone (8 to 512)
MESA = 2048 | 4096  # ports 1208 and 1209 undone: the wait after an empty block, a do-while(false) run twice
HEAD = '''#version 460
layout(location = 0) in vec4 v;
layout(location = 1) in vec4 w;
layout(location = 0) out vec4 o;
layout(binding = 0) uniform sampler2D s;
layout(binding = 0, std140) uniform U { vec4 c[8]; uvec4 k[4]; ivec4 n[4]; };
layout(binding = 0, std430) readonly buffer B { uint b[]; };
'''
FMAX = '3.4028234663852886e+38'
CLAMP = 'clamp(1.0 / v.x, -' + FMAX + ', ' + FMAX + ')'

# (patch, body, a text of the old code that the new one lost, its old count, its new count)
CASES = [
    (20, 'vec4 r = v; uint n = k[0].x; switch (n) { case 0u: r.x = 1.0; case 1u: r.y += c[0].x; break; '
         'case 2u: r.z = 2.0; break; default: r = c[2]; } o = r;', 'prebreak', 1, 0),
    (20, 'vec4 r = v; do { if (k[0].x == 3u) { r = c[1]; break; } r.y = 4.0; if (n[0].y < 2) break; r.z = v.w; } '
         'while (false); o = r;', 'prebreak', 1, 0),
    (21, 'o = vec4(v.w, c[0].z, mix(v.y, v.x, k[1].x == k[2].y), '
         'mix(c[3].x, v.z, (floatBitsToUint(v.x) >> 16u) == (floatBitsToUint(v.y) >> 16u)));', 'set ', 2, 0),
    (22, 'float a = ' + CLAMP + '; o = vec4(a * v.y, a * v.z, max(a, v.w), a);', '0x7f7fffff', 1, 0),
    (23, 'float a = ' + CLAMP + '; o = vec4(clamp((v.y - c[0].x) * a, 0.0, 1.0));', 'min ftz', 1, 0),
    (24, 'vec2 t = vec2(textureSize(s, 0)); ivec2 i = ivec2(t) - 1; o = texelFetch(s, min(ivec2(k[0].xy), i), 0);',
     'cvt ', 4, 0),
    (25, 'o = mix(v, c[0], greaterThan(-abs(c[1]), vec4(0.0)));', 'neg abs', 4, 0),
    (26, 'uint a = (k[0].x << 2u) + (k[0].y & ~3u); o = vec4(uintBitsToFloat((a & ~3u) + k[1].x));',
     'and u32', 2, 1),
    (26, 'uint a = (b[k[0].x & 7u] << 2u) + (b[k[0].y & 7u] & ~3u); o = vec4(uintBitsToFloat(a & ~3u));',
     '0xfffffffc', 2, 1),
]

# (patch, body): not the patch's form
NEAR = [
    # a break under a float compare stays: Mesa would invert it, wrong for a NaN
    (20, 'vec4 r = v; do { if (v.x > c[0].x) { r = c[1]; break; } r.y = 4.0; } while (false); o = r;'),
    # a loop that comes back
    (20, 'vec4 r = v; for (int i = 0; i < n[0].x; ++i) { if (n[0].y == i) break; r = r.yzwx * v; } o = r;'),
    # a float test, and an integer one used as a number as well
    (21, 'o = vec4(mix(v.y, v.x, v.z == v.w), v.zw, 1.0);'),
    # different shifts
    (21, 'o = vec4(mix(c[3].x, v.z, (floatBitsToUint(v.x) >> 16u) < (floatBitsToUint(v.y) >> 15u)));'),
    # no FLT_MAX (the clamp does something), no saturate
    (23, 'float a = clamp(1.0 / v.x, -2.0, 2.0); o = vec4(clamp((v.y - c[0].x) * a, 0.0, 1.0));'),
    (23, 'float a = ' + CLAMP + '; o = vec4((v.y - c[0].x) * a);'),
    # not the size itself
    (24, 'vec2 t = vec2(textureSize(s, 0)) * 0.5; o = texelFetch(s, min(ivec2(k[0].xy), ivec2(t)), 0);'),
    # -|x| >= 0 is true for a zero
    (25, 'o = mix(v, c[0], greaterThanEqual(-abs(c[1]), vec4(0.0)));'),
    # the low bits may be set: one bit more in the mask, the shift too small, the base unmasked
    (26, 'uint a = (k[0].x << 2u) + (k[0].y & ~3u); o = uintBitsToFloat(uvec4(a & ~7u));'),
    (26, 'uint a = (k[0].x << 1u) + (k[0].y & ~3u); o = uintBitsToFloat(uvec4(a & ~3u));'),
    (26, 'uint a = (k[0].x << 2u) + k[0].y; o = uintBitsToFloat(uvec4(a & ~3u));'),
]


def shader(body):
    return HEAD + 'void main() { ' + body + ' }\n'


class Random:
    """A shader of the forms the patches look for and of their neighbours."""

    def __init__(self, seed):
        self.r = random.Random(seed)

    def u(self, d=0):
        r = self.r
        a = r.choice(['k[%d].%s' % (r.randrange(4), r.choice('xyzw')), 'floatBitsToUint(%s.%s)' %
                      (r.choice(['v', 'w', 'x']), r.choice('xyzw')), 'uint(n[1].%s)' % r.choice('xyzw'),
                      '%du' % r.randrange(5), 'y'])
        if d > 1 or r.random() < 0.35:
            return a
        return r.choice(['(%s & %du)' % (a, r.choice([1, 3, 7, 255])), '(%s >> %du)' % (a, r.choice([2, 8, 16, 31])),
                         '((%s << 2u) + (%s & ~3u) & ~3u)' % (self.u(d + 1), self.u(d + 1)),
                         '(%s ^ %s)' % (a, self.u(d + 1)), 'b[(%s & 63u)]' % a])

    def f(self, d=0):
        r = self.r
        a = r.choice(['x.%s', 'v.%s', 'w.%s', 'c[%d].%%s' % r.randrange(8)]) % r.choice('xyzw')
        if d > 2 or r.random() < 0.2:
            return a
        big = 'clamp(1.0 / %s, -%s, %s)' % (self.f(d + 1), FMAX, FMAX)
        return r.choice([
            '(%s * %s)' % (a, self.f(d + 1)), '(%s + %s)' % (a, self.f(d + 1)), 'clamp((%s - %s) * %s, 0.0, 1.0)' %
            (a, self.f(d + 1), big), big, 'max(%s, %s)' % (a, r.choice(['0.5', '-0.5', '1.0', '-1.0'])),
            '(%s ? %s : %s)' % (self.test(), a, self.f(d + 1)),
            'float(ivec2(vec2(textureSize(s, 0))).%s)' % r.choice('xy'),
            'texture(s, vec2(%s, %s)).%s' % (a, self.f(d + 1), r.choice('xyzw')),
            'mix(%s, %s, -abs(%s) > 0.0)' % (a, self.f(d + 1), self.f(d + 1))])

    def test(self, exact=False):
        r = self.r
        whole = ['%s == %s' % (self.u(1), self.u(1)), '%s != 0u' % self.u(1), '%s < %s' % (self.u(1), self.u(1)),
                 '(%s >> 16u) == (%s >> 16u)' % (self.u(2), self.u(2)), 'n[2].%s >= 1' % r.choice('xyzw')]
        return r.choice(whole if exact else whole + ['%s < %s' % (self.f(3), self.f(3)), '%s >= %s' %
                                                     (self.f(3), self.f(3))])

    def block(self, d, leave):
        r = self.r
        out = []
        for _ in range(r.randrange(1, 4)):
            p = r.random()
            if p < 0.45 or d > 3:
                out.append('x.%s = %s;' % (r.choice('xyzw'), self.f()))
            elif p < 0.55:
                out.append('y = %s;' % self.u())
            elif p < 0.7:
                out.append('if (%s) { %s } else { %s }' % (self.test(), self.block(d + 1, leave), self.block(d + 1, leave)))
            elif p < 0.82:
                cases = ''.join('case %du: { %s } %s ' % (i, self.block(d + 1, True), r.choice(['break;', 'break;', '']))
                                for i in range(r.randrange(1, 5)))
                out.append('switch (%s & 7u) { %s default: { %s } }' % (self.u(1), cases, self.block(d + 1, True)))
            elif p < 0.92:
                out.append('do { %s } while (false);' % self.block(d + 1, True))
            elif leave:
                out.append('if (%s) { %s break; }' % (self.test(r.random() < 0.7), self.block(d + 1, False)))
            else:
                out.append('if (%s) discard;' % self.test())
        return ' '.join(out)

    def body(self):
        return 'vec4 x = v; uint y = k[3].x; ' + self.block(0, False) + ' ' + self.block(0, False) + \
            ' o = x + vec4(float(y & 1u));'


def many_registers(seed):
    """Fetches that all live to the end, used in another order: 33 to 46 registers."""
    r = random.Random(seed)
    count = r.randrange(6, 14)
    lines = ['vec4 t%d = texture(s, v.%s * c[%d].xy + w.%s);' % (i, r.choice(['xy', 'zw', 'yz']), i % 8,
                                                               r.choice(['xy', 'zw'])) for i in range(count)]
    lines.append('vec4 u = v * w; float d = dot(u.xyz, c[1].xyz) + 1.0;')
    order = list(range(count))
    r.shuffle(order)
    lines.append('o = u;')
    lines += ['o = o * t%d.%s + t%d * %s;' % (i, r.choice('xyzw'), r.choice(order), r.choice(['d', 'u.x', 'c[2].x']))
              for i in order]
    return ' '.join(lines)


def dksh(uam, text, flags2):
    with tempfile.TemporaryDirectory() as tmp:
        src, out = os.path.join(tmp, 'x.glsl'), os.path.join(tmp, 'x.dksh')
        with open(src, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        subprocess.run([uam, '-s', 'frag', '-o', out, src], check=True, capture_output=True,
                       env=dict(os.environ, UAM_BANJO_FLAGS=str(FLAGS), UAM_BANJO_FLAGS2=str(flags2)))
        with open(out, 'rb') as f:
            return f.read()


def registers(blob):
    """(num_gprs, per_warp_scratch_sz) of a DKSH's program header: type, entry point, registers, two of the constant buffer,
    scratch."""
    programs = struct.unpack_from('<I', blob, 16)[0]
    return struct.unpack_from('<I', blob, programs + 8)[0], struct.unpack_from('<I', blob, programs + 20)[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('uam')
    ap.add_argument('--old', help='an older compiler for the first side (default: the same one, patches undone)')
    ap.add_argument('--random', type=int, default=40)
    a = ap.parse_args()
    old, old2 = (a.old, 0) if a.old else (a.uam, UNDONE)  # (an older one without port 1209 differs in some of part 3)
    bad = 0

    def ir(uam, text, flags2):
        return nvir_equiv.ir_of(text, 'frag', FLAGS, flags2, uam)

    def tell(ok, *what):
        nonlocal bad
        bad += not ok
        if not ok or a.random <= 0 or what[0] != 'random':
            print('ok  ' if ok else 'BAD ', *what)

    for n, (patch, body, gone, before, after) in enumerate(CASES):
        x, y = ir(old, shader(body), old2), ir(a.uam, shader(body), 0)
        same, detail = nvir_equiv.compare_irs(x, y)
        found, _, _, unknown = uam_hazards.check(dksh(a.uam, shader(body), 0))
        counts = x.count(gone), y.count(gone)
        tell(same and not found and not unknown and counts == (before, after), 'patch', patch, 'case', n, detail,
             repr(gone), counts, found or '')
        # its own bit alone brings the old form back
        only = ir(a.uam, shader(body), 8 << (patch - 20))
        tell(only.count(gone) == before, 'patch', patch, 'case', n, 'its bit alone undoes it')
    for n, (patch, body) in enumerate(NEAR):
        x, y = ir(a.uam, shader(body), UNDONE), ir(a.uam, shader(body), UNDONE & ~(8 << (patch - 20)))
        tell(x == y, 'patch', patch, 'near miss', n, 'the same code')

    changed = shorter = 0
    for seed in range(a.random):
        text = shader(Random(seed).body())
        try:
            x = ir(old, text, old2)
        except RuntimeError as e:
            tell('uam failed' in str(e), 'random', seed, str(e)[:200])
            continue
        y = ir(a.uam, text, 0)
        same, detail = (True, '') if x == y else nvir_equiv.compare_irs(x, y, 2048)
        one, two = dksh(old, text, old2), dksh(a.uam, text, 0)
        found = uam_hazards.check(two)[0]
        changed += x != y
        shorter += len(uam_hazards.instructions(one)) - len(uam_hazards.instructions(two))
        tell(same and not found, 'random', seed, detail, found[:3])
    print(a.random, 'random shaders:', changed, 'changed,', shorter, 'instructions fewer')

    # ports 1208 and 1209: each wrong without its fix, right with it, whatever the patches
    twice = 'vec4 r = v; do { if (k[1].x < k[1].y) r.w = r.w * v.x + c[0].x; } while (false); o = r;'
    once = 'vec4 r = v; if (k[1].x < k[1].y) r.w = r.w * v.x + c[0].x; o = r;'
    for flags2, right in ((UNDONE | MESA, False), (UNDONE, True), (0, True)):
        same, _ = nvir_equiv.compare_irs(ir(a.uam, shader(once), UNDONE), ir(a.uam, shader(twice), flags2))
        tell(same == right, 'a do-while(false) that begins with an if runs', 'once' if same else 'TWICE', 'with', flags2)
    empty = 'vec4 r = v; switch (b[1u] & 7u) { case 0u: { switch (k[0].x & 7u) { case 0u: r.x = v.x; case 1u: break; ' \
            'default: {} } } default: {} } o = r + vec4(1.0);'
    for flags2, right in ((MESA, False), (0, True)):
        found = uam_hazards.check(dksh(a.uam, shader(empty), flags2))[0]
        tell(bool(found) != right, 'the predicate over an empty block with', flags2, found)

    # 4: the tools' own check
    one = shader('vec4 r = v; for (int i = 0; i < n[0].x; ++i) r = r * w + c[0]; o = r;')
    same, _ = nvir_equiv.compare_texts(one, one.replace('c[0]', 'c[1]'), 'frag', 2048, FLAGS, FLAGS, 0, 0, a.uam, a.uam)
    tell(not same, 'a changed loop is found')
    blob = bytearray(dksh(a.uam, shader('o = texture(s, v.xy) * w;'), 0))
    tell(not uam_hazards.check(bytes(blob))[0], 'a sound shader has no hazards')
    at = struct.unpack_from('<I', blob, 8)[0] + 0x50 + struct.unpack_from(
        '<I', blob, struct.unpack_from('<I', blob, 16)[0] + 4)[0]
    for word in range(at, len(blob) - 31, 32):  # no instruction waits for anything
        codes = struct.unpack_from('<Q', blob, word)[0]
        struct.pack_into('<Q', blob, word, codes & ~(0x1f800 | 0x1f800 << 21 | 0x1f800 << 42))
        if codes >> 63 or not codes:
            break
    tell(any(f[1] == 'raw' for f in uam_hazards.check(bytes(blob))[0]), 'a missing wait is found')

    # 5: port 1205
    rescued = 0
    for seed in (8, 12, 15, 22, 54, 55):
        text = shader(many_registers(seed))
        one, two = dksh(a.uam, text, 0), dksh(a.uam, text, 1024)
        (g1, s1), (g2, s2) = registers(one), registers(two)
        ok = (g2 + 7) // 8 <= (g1 + 7) // 8 and s2 <= s1
        if one != two:
            rescued += 1
            same, detail = nvir_equiv.compare_texts(text, text, 'frag', 1024, FLAGS, FLAGS, 0, 1024, a.uam, a.uam)
            ok = ok and same and not uam_hazards.check(two)[0]
        tell(ok, 'registers and scratch', (g1, s1), 'to', (g2, s2))
    tell(rescued > 0, 'port 1205:', rescued, 'of 6 shaders in a smaller step')

    # 6: port 1206
    plain = shader('o = texture(s, v.xy);')
    for count, floor in (('64', 64), ('4000', 255), ('1', 0)):
        raised = plain.replace('#version 460\n', '#version 460\n#define DK_MIN_GPRS %s\n' % count)
        one, two = dksh(a.uam, plain, 0), dksh(a.uam, raised, 0)
        tell(registers(two)[0] == max(registers(one)[0], floor) and
             uam_hazards.instructions(one) == uam_hazards.instructions(two), 'DK_MIN_GPRS', count, registers(one)[0],
             'to', registers(two)[0])
    import deko3d_glsl_opt as opt
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'list.txt')
        with open(path, 'w') as f:
            f.write('# a note\n0123456789abcdef 96  # another\n\n')
        opt._MIN_GPRS = opt.min_gprs_list(path)
        named, other = opt.pass_mingprs(plain, '0123456789ABCDEF'), opt.pass_mingprs(plain, '0123456789ABCDEE')
        tell('#define DK_MIN_GPRS 96\n' in named and other == plain and opt.pass_mingprs(named, '0123456789ABCDEF') == named,
             'the list names one shader')
        tell(registers(dksh(a.uam, named, 0))[0] == 96, 'and its header asks for 96 registers')
        with open(path, 'w') as f:
            f.write('0123456789abcdef 300\n')
        try:
            opt.min_gprs_list(path)
            tell(False, 'a wrong count is refused')
        except ValueError:
            tell(True, 'a wrong count is refused')
    tell(isinstance(opt.min_gprs_list(), dict), 'the list in the tree can be read')
    print('FAILED' if bad else 'PASSED')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
