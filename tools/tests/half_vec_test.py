"""Port 2042 (brazuca-nx's idea): rex/ppc/half_vec.h and tools/half_vec.py, 16-bit floats in the vector unit.

The generator's own text of vupkd3d128 / vpkd3d128 (half_vec.py writes it, and checks here that sdk/src/codegen/builders/vector.cpp still does) against
the lanes as functions and against the vector forms (through simde's NEON): every half in every lane; the pack over a 61st of all floats and all
of the edges (HALF_VEC_ALL=1: every float). The step: found, back to the letter, a second run changes nothing."""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
sys.path.insert(0, ROOT + '/tools')
import half_vec as H

bad = 0


def check(ok, what):
    global bad
    print('%s  %s' % ('ok  ' if ok else 'FAIL', what))
    bad += not ok


cpp = open(ROOT + '/sdk/src/codegen/builders/vector.cpp', encoding='utf-8').read()
check(cpp.count('& 0x7C00) + 0x1C000) << 13) | "') == 2 and cpp.count('&0x7FE000)>>13) : 0x0;') == 2, 'the generator still writes the text this looks for')

U4, U2 = H.unpack_text('ctx.v1', 'l_v0', H.UNPACKS['REX_UNPACK_HALF4']), H.unpack_text('l_v0', 'l_v0', H.UNPACKS['REX_UNPACK_HALF2'])
P4 = H.pack_text('ctx.v1', 'll_v59', H.pack_lanes(4, 4))
P2 = H.pack_text('v1', 'vPackSrc', H.pack_lanes(2, 2))
for name, text, want in (('four unpacked', U4, '\tREX_UNPACK_HALF4(ctx.v1, l_v0);'), ('two unpacked in place', U2, '\tREX_UNPACK_HALF2(l_v0, l_v0);'),
                         ('four packed', P4, '\tREX_PACK_HALF4(ctx.v1, 4, ll_v59);'), ('two packed', P2, '\tREX_PACK_HALF2(v1, 2, vPackSrc);')):
    lines = ['\t// before', *text, '\tl_v0.f32[1] = 0.0f;']
    new, u, p = H.rewrite(lines)
    check(new == [lines[0], want, lines[-1]] and u + p == 1, name)
    check(H.restore(new)[0] == lines and H.rewrite(new) == (new, 0, 0), '  back to the letter; a second run changes nothing')
for name, lines in (('a lane missing', U4[:-4] + U4[-3:]), ('another scratch', [l.replace('temp.', 'tmp2.') for l in U4]), ('a line of another in between', P4[:7] + ['\t// x'] + P4[7:]),
                    ('the target is the source', H.pack_text('v1', 'v1', H.pack_lanes(4, 4))), ('a wrong mask', [l.replace('0x7FE000', '0x7FF000') for l in P4])):
    new, u, p = H.rewrite(lines)
    check((u, new == lines) == (0, True) if name != 'a line of another in between' else not (u + p), 'left alone: ' + name)

with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(tmp + '/hot')
    text = '\r\n'.join(['DEFINE_REX_FUNC(sub_82000000) {', *U4, *P2, '}', ''])
    files = {'/renut_recomp.0.cpp': text, '/hot/a_1.h': text.replace('\r\n', '\n'), '/renut_recomp.1.cpp': 'DEFINE_REX_FUNC(sub_82000100) {\n}\n', '/renut_pch.h': '#pragma once\n'}
    for n, t in files.items():
        open(tmp + n, 'w', encoding='utf-8', newline='').write(t)
    read = lambda n: open(tmp + n, encoding='utf-8', newline='').read()
    run = lambda *a: subprocess.run([sys.executable, ROOT + '/tools/half_vec.py', '--gen', tmp, *a], capture_output=True, text=True, check=True).stdout
    said = run()
    check('2 unpacks and 2 packs' in said and read('/renut_pch.h').count('half_vec.h>') == 1 and '\r\n' in read('/renut_recomp.0.cpp'), said.strip())
    once = {n: read(n) for n in files}
    run()
    check({n: read(n) for n in files} == once, 'a second run over the files changes nothing')
    run('--restore')
    check(all(read(n) == t for n, t in files.items()), '--restore: the same bytes')

post = open(ROOT + '/tools/post_codegen.py', encoding='utf-8').read()
calls = [m.start() for m in re.finditer(r"run\(tool\('half_vec\.py'\)", post)]
check(len(calls) == 2 and "'--restore'" in post[calls[0]:calls[0] + 60] and calls[0] < post.index("run(tool('card_pairs.py'), '--gen', gen, '--restore')") and
      calls[1] > post.index("run(tool('codegen_batch9.py')"), 'post_codegen.py: out before the others, in behind them')

SRC = r'''
#ifdef REX_HALF_VEC_TEST
#define SIMDE_ARM_NEON_A32V7_ENABLE_NATIVE_ALIASES
#define SIMDE_ARM_NEON_A64V8_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>
#endif
#include <atomic>
#include <cstdio>
#include <cstring>
#include <thread>
#include <vector>
#include "rex/ppc/half_vec.h"
union V { uint8_t u8[16]; uint16_t u16[8]; uint32_t u32[4]; uint64_t u64[2]; float f32[4]; };
union T { uint32_t u32; uint16_t u16; uint8_t u8; float f32; };
#define NAMES T temp; V vTemp; (void)temp; (void)vTemp;
static void U4(V& D, const V& S) { NAMES %s }
static void U2(V& D, const V& S) { NAMES %s }
static void P4(V& D, const V& S) { NAMES %s }
static void P2(V& D, const V& S) { NAMES %s }
static std::atomic<uint64_t> bad{0};
static void Same(const char* what, const V& s, const V& a, const V& b) {
  if (std::memcmp(&a, &b, 16) && bad++ < 6) std::printf("%%s %%08X %%08X: %%016llX%%016llX %%016llX%%016llX\n", what, s.u32[0], s.u32[3], (long long)a.u64[1], (long long)a.u64[0], (long long)b.u64[1], (long long)b.u64[0]);
}
static void Pack(const V& s) {
  V a, b;
  a.u64[0] = b.u64[0] = 0x0123456789ABCDEF, a.u64[1] = b.u64[1] = ~a.u64[0];
  P4(a, s); REX_PACK_HALF4(b, 4, s); Same("pack 4", s, a, b);
  P2(a, s); REX_PACK_HALF2(b, 2, s); Same("pack 2", s, a, b);
}
int main() {
  for (uint32_t h = 0; h < 65536; ++h) {
    V s, a, b;
    for (int i = 0; i < 8; ++i) s.u16[i] = uint16_t(h * (2 * i + 1) + i * 77);
    U4(a, s); REX_UNPACK_HALF4(b, s); Same("unpack 4", s, a, b);
    U2(a, s); REX_UNPACK_HALF2(b, s); Same("unpack 2", s, a, b);
    V in = s; REX_UNPACK_HALF4(in, in); U4(a, s); Same("in place", s, a, in);
  }
  for (uint32_t e = 0; e < 512; ++e)
    for (uint32_t m : {0u, 1u, 0x1FFFu, 0x2000u, 0x2001u, 0x400000u, 0x7FDFFFu, 0x7FE000u, 0x7FE001u, 0x7FFFFFu}) {
      V s;
      for (uint32_t i = 0; i < 4; ++i) s.u32[i] = (((e + i * 129) & 511) << 23) | m;
      Pack(s);
    }
  std::vector<std::thread> t;
  for (uint32_t k = 0; k < 4; ++k) t.emplace_back([k] {
    for (uint64_t i = uint64_t(k) << 28; i < uint64_t(k + 1) << 28; i += %d) {
      V s;
      for (uint32_t j = 0; j < 4; ++j) s.u32[j] = uint32_t(i * 4 + ((j + i) & 3));
      Pack(s);
    }
  });
  for (auto& x : t) x.join();
  std::printf("%%llu different", (unsigned long long)bad.load());
  return bad != 0;
}
'''
body = lambda text, d, s: '\n'.join(text).replace(d + '.', 'D.').replace(s + '.', 'S.')
one = H.unpack_text('D', 'S', H.UNPACKS['REX_UNPACK_HALF2'])
SRC %= (body(U4, 'ctx.v1', 'l_v0'), '\n'.join(one) + '\nD.u64[0] = 0x55;', body(P4, 'ctx.v1', 'll_v59'), body(P2, 'v1', 'vPackSrc'), 1 if os.environ.get('HALF_VEC_ALL') == '1' else 61)
SRC = SRC.replace('REX_UNPACK_HALF2(b, s);', 'b.u64[0] = 0x55; REX_UNPACK_HALF2(b, s);')
clang = shutil.which('clang++')
if clang:
    with tempfile.TemporaryDirectory() as tmp:
        open(tmp + '/t.cpp', 'w').write(SRC)
        for name, flags in (('the lanes as functions (the PC)', []), ('the vector unit (through simde)', ['-DREX_HALF_VEC_TEST'])):
            subprocess.run([clang, '-std=c++20', '-O2', '-w', '-static', '-march=haswell', '-fno-strict-aliasing', '-I' + ROOT + '/sdk/include', '-I' + ROOT + '/sdk/thirdparty/simde',
                            *flags, tmp + '/t.cpp', '-o', tmp + '/t.exe'], check=True)
            r = subprocess.run([tmp + '/t.exe'], capture_output=True, text=True)
            check(r.returncode == 0, name + ': ' + r.stdout)
gcc = 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe'
if os.path.isfile(gcc):
    with tempfile.TemporaryDirectory() as tmp:
        open(tmp + '/a.cpp', 'w').write('#include "rex/ppc/half_vec.h"\nunion V { uint16_t u16[8]; uint32_t u32[4]; };\nvoid u4(V& d, V& s) { REX_UNPACK_HALF4(d, s); }\nvoid u2(V& d, V& s) { REX_UNPACK_HALF2(d, s); }\n'
                                        'void p4(V& d, V& s) { REX_PACK_HALF4(d, 4, s); }\nvoid p2(V& d, V& s) { REX_PACK_HALF2(d, 2, s); }\n')
        subprocess.run([gcc, '-std=gnu++23', '-O3', '-march=armv8-a+crc+crypto', '-mtune=cortex-a57', '-fno-strict-aliasing', '-I' + ROOT + '/sdk/include', '-S', tmp + '/a.cpp', '-o', tmp + '/a.s'], check=True)
        ops = re.findall(r'^\t([a-z]\w*(?:\.\w+)?)\t', open(tmp + '/a.s').read(), re.M)
        check(not [o for o in ops if o.startswith(('b.', 'cb', 'tb', 'umov'))], 'the Switch: no branch, no lane in a general register (%d instructions for the four)' % len(ops))
print('half_vec_test: ' + ('%d FAILED' % bad if bad else 'all hold'))
sys.exit(1 if bad else 0)
