#!/usr/bin/env python3
"""Port 1139: what XenosRecomp writes for single ALU instructions, against the Xenos' rule: a vector kill compares all four
components whatever it writes, and DST takes whole operands and gives its written lanes. Port 1140: a dot product's lanes in
one order (RENUT_RECOMP_DOT_ORDER=1), the same pairs, and as written without it. Builds the translator's own source with
clang (tools/tests/xenos_recomp_build.py; skipped without it).
  python tools/tests/xenos_recomp_alu_test.py
"""
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xenos_recomp_build as xr  # noqa: E402

MAIN = r"""
#include "shader_recompiler.h"
#include <cstdio>

// rN with a swizzle of absolute lanes ("xyzw" form), as the microcode has it (relative to each component)
static uint32_t Swizzle(const char* lanes) {
    uint32_t s = 0;
    for (uint32_t i = 0; i < 4; i++)
        s |= (((lanes[i] == 'w' ? 3u : uint32_t(lanes[i] - 'x')) - i) & 3u) << (2 * i);
    return s;
}
static void Emit(const char* name, AluVectorOpcode op, uint32_t mask, uint32_t dest = 5) {
    ShaderRecompiler r;
    r.isPixelShader = true;
    AluInstruction i{};
    i.vectorOpcode = op;
    i.vectorWriteMask = mask;
    i.vectorDest = dest;
    i.scalarOpcode = AluScalarOpcode::RetainPrev;
    i.src1Select = i.src2Select = i.src3Select = 1;  // temporaries
    i.src1Register = 1;
    i.src2Register = 2;
    i.src1Swizzle = Swizzle("wzyx");
    i.src2Swizzle = Swizzle("xyzw");
    r.recompile(i);
    std::printf("%s %u: ", name, mask);
    for (char c : r.out)
        std::putchar(c == '\n' ? '|' : c);
    std::printf("\n");
}
// Port 1140: dp3 / dp4 of r1 and a constant (or r2), r1 loaded by a vertex fetch with these lanes when `fetch` is given
static void Dot(const char* name, AluVectorOpcode op, const char* a, const char* b, bool constant, const char* fetch,
                bool overwritten) {
    ShaderRecompiler r;
    if (fetch) {
        VertexFetchInstruction f{};
        f.dstRegister = 1;
        for (uint32_t i = 0; i < 4; i++)
            f.dstSwizzle |= uint32_t(fetch[i] == 'w' ? 3 : fetch[i] - 'x') << (3 * i);
        r.recompile(f, 0);
        r.out.clear();
    }
    AluInstruction i{};
    i.scalarOpcode = AluScalarOpcode::RetainPrev;
    i.src1Select = i.src2Select = i.src3Select = 1;
    if (overwritten) {
        i.vectorOpcode = AluVectorOpcode::Add;
        i.vectorWriteMask = 8;
        i.vectorDest = 1;
        r.recompile(i);
        r.out.clear();
    }
    i.vectorOpcode = op;
    i.vectorWriteMask = 1;
    i.vectorDest = 5;
    i.src2Select = constant ? 0 : 1;
    i.src1Register = 1;
    i.src2Register = 2;
    i.src1Swizzle = Swizzle(a);
    i.src2Swizzle = Swizzle(b);
    r.recompile(i);
    std::printf("%s: ", name);
    for (char c : r.out)
        std::putchar(c == '\n' ? '|' : c);
    std::printf("\n");
}
int main() {
    Dot("dot row", AluVectorOpcode::Dp4, "wzxy", "yxwz", true, nullptr, false);
    Dot("dot row3", AluVectorOpcode::Dp3, "yzww", "zyxx", true, nullptr, false);
    Dot("dot sum", AluVectorOpcode::Dp4, "wzxy", "xxxx", true, nullptr, false);
    Dot("dot sum fetched", AluVectorOpcode::Dp4, "wzxy", "xxxx", true, "yzwx", false);
    Dot("dot sum lost", AluVectorOpcode::Dp4, "wzxy", "xxxx", true, "yzwx", true);
    Dot("dot two", AluVectorOpcode::Dp4, "wzxy", "yxwz", false, nullptr, false);
    for (uint32_t mask = 0; mask < 16; mask++) {
        Emit("eq", AluVectorOpcode::KillEq, mask);
        Emit("gt", AluVectorOpcode::KillGt, mask);
        Emit("ge", AluVectorOpcode::KillGe, mask);
        Emit("ne", AluVectorOpcode::KillNe, mask);
        Emit("dst", AluVectorOpcode::Dst, mask);
        Emit("add", AluVectorOpcode::Add, mask);
    }
}
"""

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        if failures <= 12:
            print('FAIL:', what)


if not xr.available():
    print('xenos_recomp_alu_test: skipped, no clang')
    sys.exit(0)
OPS = {'eq': '==', 'gt': '>', 'ge': '>=', 'ne': '!='}
with tempfile.TemporaryDirectory(prefix='xenos_recomp_alu_') as tmp:
    exe = xr.build(tmp, MAIN)
    parse = lambda text: {l.split(': ')[0]: l.split(': ', 1)[1].strip() for l in text.splitlines()}  # noqa: E731
    on, off = parse(xr.run(exe)), parse(xr.run(exe, DMC_RECOMP_KILL_LANES='0'))
    check(on == parse(xr.run(exe, DMC_RECOMP_KILL_LANES='1')), 'on by default')
    for mask in range(16):
        lanes = ''.join(c for i, c in enumerate('xyzw') if mask >> i & 1)
        for name, sign in OPS.items():
            whole = f'any(r1.wzyx {sign} r2.xyzw)'
            text = on[f'{name} {mask}']
            check(f'clip(select({whole}, -1.0, 1.0));' in text, f'{name} mask {mask}: the kill compares all four: {text}')
            check(text.count('any(') == (2 if mask else 1) and text.count(whole) == text.count('any('),
                  f'{name} mask {mask}: and so does its result: {text}')
            if mask == 15:
                check(off[f'{name} {mask}'] == text, f'{name}: a full mask reads the same either way')
        text = on[f'dst {mask}']
        if mask:
            want = 'dst(r1.wzyx, r2.xyzw)' + ('' if mask == 15 else '.' + lanes)
            check(f'r5.{lanes} = {want};' in text, f'dst mask {mask}: {text}')
        check(on[f'add {mask}'] == off[f'add {mask}'], f'add mask {mask}: nothing else changes')
    check('any(r1.w == r2.x)' in off['eq 0'], 'with the switch at 0 the old text (x alone)')

    ordered = parse(xr.run(exe, RENUT_RECOMP_DOT_ORDER='1'))
    check({k: v for k, v in on.items() if not k.startswith('dot ')} == {k: v for k, v in ordered.items() if not k.startswith('dot ')},
          'the order touches dot products only')

    def lanes_of(text):
        m = re.search(r'renutXDot\((.*)\.([xyzw]+), (.*)\.([xyzw]+)\)', text)
        check(m, f'a dot product: {text}')
        return (m.group(2), m.group(4)) if m else ('', '')

    # as written without the switch; with it by the constant's lanes, by the fetch's, by the register's, or as written
    for name, (a, b), (oa, ob) in (('row', ('wzxy', 'yxwz'), ('zwyx', 'xyzw')), ('row3', ('yzw', 'zyx'), ('wzy', 'xyz')),
                                   ('sum', ('wzxy', 'xxxx'), ('xyzw', 'xxxx')), ('sum fetched', ('wzxy', 'xxxx'), ('wxyz', 'xxxx')),
                                   ('sum lost', ('wzxy', 'xxxx'), ('xyzw', 'xxxx')), ('two', ('wzxy', 'yxwz'), ('wzxy', 'yxwz'))):
        check(lanes_of(on['dot ' + name]) == (a, b), f'{name} as written: {on["dot " + name]}')
        check(lanes_of(ordered['dot ' + name]) == (oa, ob), f'{name} ordered: {ordered["dot " + name]}')
        check(sorted(zip(a, b)) == sorted(zip(oa, ob)), f'{name}: the same pairs')

print('xenos_recomp_alu_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
