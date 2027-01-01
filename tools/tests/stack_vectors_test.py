#!/usr/bin/env python3
"""tools/stack_vectors.py (game-code idea 268): which accesses it takes and which it leaves, --restore, and with a host compiler the two
conversions it relies on (SingleToDoublePure / SingleToDoublePureF of rex/ppc/diet_ops.h, in the form the Switch compiles) against the old
integer form for every single there is, in the flush mode and without it.

    python tools/tests/stack_vectors_test.py [--quick]
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, TOOLS)
import stack_vectors as sv  # noqa: E402

bad = 0


def check(what, ok):
    global bad
    print(('ok      ' if ok else 'FAILED  ') + what)
    bad += not ok


ST = '\tREX_CARD(ea), simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), REX_BSWAP128(simde_mm_load_si128((simde__m128i*)ctx.v0.u8)));'
LD = '\tsimde_mm_store_si128((simde__m128i*)ctx.v1.u8, REX_BSWAP128(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(ea))));'
AT = '\tctx.r10.s64 = r1l.s64 + 96;'
EA = '\tea = (ctx.r10.u32) & ~0xF;'
BITS = '\tfb31.u32 = REX_LOAD_D_U32(r1l.u32, 104);'
PURE = '\tf31.f64 = rex::ppc::SingleToDoublePure(fb31.u32);'
PLAIN = '\tctx.f0.f64 = REX_LOAD_D_F64ANY(r1l.u32, 96);'


def run(*lines):
    text, n = sv.change('\n'.join(lines))
    text, k = sv.lanes(text)
    assert sv.restore(text) == '\n'.join(lines), text
    assert text.count('\n') == len(lines) - 1
    return text, n, k


t, n, k = run(AT, EA, ST)
check('a store of a stack slot by r1, without a card', n == 1 and 'REX_STACK_VEC_EA(r1l.u32, 96, (ctx.r10.u32) & ~0xF)' in t and 'REX_STACK_VEC(r1l.u32, 96, ea)' in t and 'REX_STACK_VEC_CARD(ea)' in t)
check('a load too, a comment between', run(AT, EA, '\t// lvx128 v1,r0,r10', LD)[1] == 1)
check('by r1 and a constant in a register', run('\tr12.s64 = -224;', '\tea = (r1l.u32 + r12.u32) & ~0xF;', LD)[1] == 1)
check('not where the distance is no multiple of 16', run('\tctx.r10.s64 = r1l.s64 + 100;', EA, ST)[1] == 0)
check('not after the register changed', run(AT, '\tctx.r10.s64 = ctx.r10.s64 + 16;', EA, ST)[1] == 0)
check('not after the stack pointer moved', run(AT, '\tr1l.u64 = r1l.u64 - 112; REX_R1_SYNC();', EA, ST)[1] == 0)
check('not behind a label', run(AT, 'loc_82001000:', EA, ST)[1] == 0)
check('not behind a call', run(AT, '\tsub_82001000(ctx, base);', EA, ST)[1] == 0)
check('behind a branch that was not taken', run(AT, '\tif (cr6.eq) goto loc_82001000;', EA, ST)[1] == 1)
check('not after a register handed on whole', run(AT, '\t{ f_x(s, ctx.r10); }', EA, ST)[1] == 0)
check('a pointer that is not the stack\'s stays', run('\tctx.r10.s64 = ctx.r3.s64 + 96;', EA, ST)[1] == 0)
t, n, k = run(AT, EA, ST, BITS, PURE)
check('a float of it from the vector: the right lane', k == 1 and 'f31.f64 = REX_STACK_LANE(ctx.v0, 1, rex::ppc::SingleToDoublePure(fb31.u32));' in t)
t, n, k = run(AT, EA, ST, PLAIN)
check('a plain load of it keeps its own conversion', k == 1 and 'REX_STACK_LANE_PLAIN(ctx.v0, 3, REX_LOAD_D_F64ANY(r1l.u32, 96))' in t)
check('not after the vector got another value', run(AT, EA, ST, '\tsimde_mm_store_ps(ctx.v0.f32, simde_mm_setzero_ps());', BITS, PURE)[2] == 0)
check('not after a lane of it was written', run(AT, EA, ST, '\tctx.v0.u32[1] = 0;', BITS, PURE)[2] == 0)
check('not after a store into the slot', run(AT, EA, ST, '\tREX_STORE_D_U32(r1l.u32, 108, ctx.r3.u32);', BITS, PURE)[2] == 0)
check('a double across its start too', run(AT, EA, ST, '\tREX_STORE_D_U64(r1l.u32, 92, ctx.r3.u64);', BITS, PURE)[2] == 0)
check('after a store beside it', run(AT, EA, ST, '\tREX_STORE_D_U32(r1l.u32, 112, ctx.r3.u32);', BITS, PURE)[2] == 1)
check('not after a store through another pointer', run(AT, EA, ST, '\tREX_STORE_D_U32(ctx.r4.u32, 0, ctx.r3.u32);', BITS, PURE)[2] == 0)
check('not a float outside the slot', run(AT, EA, ST, '\tfb31.u32 = REX_LOAD_D_U32(r1l.u32, 112);', PURE)[2] == 0)
check('not a float across two lanes', run(AT, EA, ST, '\tfb31.u32 = REX_LOAD_D_U32(r1l.u32, 98);', PURE)[2] == 0)
check('not behind a call', run(AT, EA, ST, '\tsub_82001000(ctx, base);', BITS, PURE)[2] == 0)
# pgr3-nx (2026-12-15): PGR3's car fell through its track by the first three; the rest is port 789's: nothing is remembered over a line that is not known
RO = '\tfb31.u32 = REX_RO_CFG_U32(0x82000850, 0x0u, REX_LOAD_D_U32(r11.u32, 2128));'
check('not when the local got its bits from elsewhere since', run(AT, EA, ST, BITS, PURE, RO, PURE)[2] == 1)
check('nor when that was after the slot was written over', run(AT, EA, ST, BITS, '\tREX_STORE_D_U32(r1l.u32, 104, r9.u32);', RO, AT, EA, ST, PURE)[2] == 0)
check('nor behind a label without a vector in between', run(AT, EA, ST, BITS, '\tREX_STORE_D_U32(r1l.u32, 104, r9.u32);', 'loc_82001000:', AT, EA, ST, PURE)[2] == 0)
for name, line in (('an unaligned vector store', '\tREX_STVLX_C(ea, ctx.v7);'), ('a promoted call', '\tREX_PROMOTED_CALL(0x82001000, sub_82001000);'), ('a call nobody knows', '\trex_something_new(ctx.r3.u32);'),
                   ('a loop\'s copy back into the vector', '\tREX_LOOP_OUT(ll_v0, ctx.v0);'), ('the vector handed on whole', '\tREX_STACK_FWD4(ctx.v0, ea, (u32)(r1l.u32) + (96), 1, 2, 3, 4);')):
    check('not over ' + name, run(AT, EA, ST, line, BITS, PURE)[2] == 0 and (name.startswith('an unaligned') or run(AT, EA, ST, BITS, line, PURE)[2] == 0))
check('over arithmetic, loads and prefetches', run(AT, EA, ST, '\tf9.f64 = REX_FMULS(f9.f64, f8.f64);', '\tr9.u64 = REX_LOAD_D_U32(ctx.r4.u32, 8);', '\tREX_PF_LINES(r9.u32, 0x82000000u, 64);', BITS, PURE)[2] == 1)
check('not a vector that may not have been stored', run(AT, EA, '\tif (cr6.eq) ' + ST.strip(), BITS, PURE)[2] == 0)
WORD = '\tctx.r9.u64 = REX_LOAD_D_U32(r1l.u32, 100);'
t, n, k = run(AT, EA, ST, WORD)
check('a whole-number word of it from the vector: the right lane (idea 273)', k == 1 and '\tctx.r9.u64 = REX_STACK_WORD(ctx.v0, 2, REX_LOAD_D_U32(r1l.u32, 100));' in t)
check('two of them, and a float after them', run(AT, EA, ST, WORD, WORD.replace('r9', 'r8').replace('100', '108'), BITS, PURE)[2] == 3)
check('no word after the vector got another value', run(AT, EA, ST, '\tctx.v0.u32[1] = 0;', WORD)[2] == 0)
check('no word after a store into the slot or through another pointer', run(AT, EA, ST, '\tREX_STORE_D_U8(r1l.u32, 101, ctx.r3.u8);', WORD)[2] == 0 and run(AT, EA, ST, '\tREX_STORE_D_U32(ctx.r4.u32, 0, ctx.r3.u32);', WORD)[2] == 0)
check('no word outside the slot or across two lanes', run(AT, EA, ST, WORD.replace('100', '112'))[2] == 0 and run(AT, EA, ST, WORD.replace('100', '102'))[2] == 0)
check('no word behind a call or a label', run(AT, EA, ST, '\tsub_82001000(ctx, base);', WORD)[2] == 0 and run(AT, EA, ST, 'loc_82001000:', WORD)[2] == 0)
check('a word loaded into the stack pointer stays a load', run(AT, EA, ST, '\tctx.r1.u64 = REX_LOAD_D_U32(ctx.r1.u32, 96);')[2] == 0)

with tempfile.TemporaryDirectory() as d:
    open(os.path.join(d, 'renut_recomp.0.cpp'), 'w', newline='').write('\n'.join([AT, EA, ST, BITS, PURE, WORD, '']))
    open(os.path.join(d, 'renut_pch.h'), 'w', newline='').write('#pragma once\n')
    go = lambda *a: subprocess.run([sys.executable, os.path.join(TOOLS, 'stack_vectors.py'), '--gen', d, *a], capture_output=True, text=True).returncode
    read = lambda: (open(os.path.join(d, 'renut_recomp.0.cpp'), newline='').read(), open(os.path.join(d, 'renut_pch.h'), newline='').read())
    first = read()
    check('runs', go() == 0)
    one = read()
    go()
    check('a second run changes nothing', read() == one and one[1].count(sv.MARKER) == 1)
    go('--restore')
    check('--restore gives the text back', read() == first)

    # the check build's macros: they compare on the PC too, count what they compared, and a wrong lane, word or address is told
    gcc = next((x for x in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if x and os.path.isfile(x)), None)
    if gcc:
        look = '''#include <bit>
#include <cstdint>
#include <cstdio>
typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64;
namespace rex::ppc { inline double SingleToDoublePureF(float f) { return double(f); } }
struct V { union { u32 u32[4]; float f32[4]; }; };
#define REX_RAW_ADDR(x) (mem + (x))
#define REX_CARD(x) ((void)0)
#define REX_STACK_RANGE_CHECK 1
%s
unsigned long long g_rex_stack_vectors_compared = 0, g_rex_stack_lanes_compared = 0;
static int told = 0;
extern "C" void RexStackVectorMismatch(unsigned, unsigned) noexcept { ++told; }
extern "C" void RexStackLaneMismatch(double, double) noexcept { ++told; }
extern "C" void RexStackWordMismatch(unsigned, unsigned) noexcept { ++told; }
int main() {
  V v{{{1, 2, 3, 4}}};
  v.f32[2] = 5.0f;
  double a = REX_STACK_LANE(v, 2, 5.0), b = REX_STACK_LANE_PLAIN(v, 2, 5.0);
  u32 c = REX_STACK_WORD(v, 3, 4u), d = REX_STACK_VEC_EA(0x1000u, 96, 0x1060u);
  const int right = told;
  a += REX_STACK_LANE(v, 2, 6.0), b += REX_STACK_LANE_PLAIN(v, 2, 6.0), c += REX_STACK_WORD(v, 3, 9u), d += REX_STACK_VEC_EA(0x1000u, 96, 0x1070u);
  printf("%%d %%d %%d %%d %%d", right, told, int(g_rex_stack_lanes_compared), int(g_rex_stack_vectors_compared), int(a == 11 && b == 11 && c == 13 && d == 0x1060u + 0x1070u));
}
''' % sv.MACROS
        path = os.path.join(d, 'look.cpp')
        open(path, 'w').write(look)
        env = dict(os.environ, PATH=os.path.dirname(gcc) + os.pathsep + os.environ['PATH'])
        p = subprocess.run([gcc, '-std=c++20', '-O1', '-w', '-o', os.path.join(d, 'look.exe'), path], capture_output=True, text=True, env=env)
        check('the check build\'s macros compile without the Switch\'s', p.returncode == 0 or print(p.stderr[:1500]))
        if not p.returncode:
            got = subprocess.run([os.path.join(d, 'look.exe')], capture_output=True, text=True, env=env).stdout
            check('they tell each wrong one and no right one, count all, and go on with the stack\'s value: ' + got, got == '0 4 6 2 1')

    # the conversions, out of the header as the Switch compiles them
    cxx = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
    src = open(os.path.join(TOOLS, '..', 'sdk', 'include', 'rex', 'ppc', 'diet_ops.h'), encoding='utf-8').read()
    take = lambda name: re.search(r'REX_SMALL_HELPER double %s\(.*?\n\}\n' % name, src, re.S).group(0)
    if cxx:
        code = '''#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <vector>
#include <atomic>
#include <xmmintrin.h>
#include <pmmintrin.h>
#define REX_SMALL_HELPER inline
#define REX_DIET_CENSUS(n)
#define REX_NX_CENSUS(n)
#define REX_NX_CENSUS_IF(c, n)
#define REX_FPCR_ONE_MODE
#define __aarch64__
namespace now {
%s%s}
#undef REX_FPCR_ONE_MODE
#undef __aarch64__
namespace old {
%s}
int main(int, char** v) {
  const uint64_t step = strtoull(v[1], nullptr, 10);
  std::atomic<uint64_t> wrong{0};
  for (int mode = 0; mode < 2; ++mode) {
    std::vector<std::thread> T;
    for (uint64_t k = 0; k < 8; ++k) T.emplace_back([&, k] {
      _MM_SET_FLUSH_ZERO_MODE(mode ? _MM_FLUSH_ZERO_ON : _MM_FLUSH_ZERO_OFF);
      _MM_SET_DENORMALS_ZERO_MODE(mode ? _MM_DENORMALS_ZERO_ON : _MM_DENORMALS_ZERO_OFF);
      uint64_t w = 0;
      for (uint64_t x = k << 29; x < (k + 1) << 29; x += step) {
        const uint32_t b = uint32_t(x);
        const uint64_t a = std::bit_cast<uint64_t>(old::SingleToDoublePure(b));
        w += a != std::bit_cast<uint64_t>(now::SingleToDoublePure(b));
        w += a != std::bit_cast<uint64_t>(now::SingleToDoublePureF(std::bit_cast<float>(b)));
      }
      wrong += w;
    });
    for (auto& t : T) t.join();
  }
  printf("%%llu\\n", (unsigned long long)wrong.load());
}
''' % (take('SingleToDoublePure'), take('SingleToDoublePureF'), take('SingleToDoublePure'))
        path = os.path.join(d, 'c.cpp')
        open(path, 'w').write(code)
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        p = subprocess.run([cxx, '-std=c++20', '-O2', '-Wno-builtin-macro-redefined', '-o', os.path.join(d, 'c.exe'), path], capture_output=True, text=True, env=env)
        check('the conversions compile', p.returncode == 0 or print(p.stderr[:1500]))
        if not p.returncode:
            step = '251' if '--quick' in sys.argv else '1'
            r = subprocess.run([os.path.join(d, 'c.exe'), step], capture_output=True, text=True, env=env)
            check('every single converts as before, flushed or not (step %s): %s wrong' % (step, r.stdout.strip()), r.stdout.strip() == '0')
    else:
        print('        (no host compiler here: the conversions not run)')
print('ALL OK' if not bad else 'FAILED: %d' % bad)
sys.exit(1 if bad else 0)
