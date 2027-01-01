#!/usr/bin/env python3
"""Idea 2913 / 1750: the unaligned vector stores where they are used, inlined into a whole copy routine.

two_piece_stores_test.py runs each helper alone. The fault of 27 December (stvrx read an array whose filling GCC had dropped) was
one of a helper AND the code around it, so here is a guest copy of the usual shape: the head by stvlx, a loop of lvx / lvx / vperm /
stvx, the end by stvrx, the registers in a context held in x27 as in the generated code. It is compiled with the console's compiler
and its machine code RUN (a64_run.py) for all 16 x 16 alignments of target and source and ends of 0 to 17 bytes and more.
  - every pair of store helpers that the rules hold has to copy right;
  - control: the text of 27 December (b - o, a pointer in front of the array) has to be found wrong by this very test.
  python tools/tests/two_piece_stores_copy_test.py [folder of the rules]
"""
import ast
import glob
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import a64_run  # noqa: E402

BASE = os.path.dirname(os.path.dirname(HERE))
RULES = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BASE, 'tools', 'batch9')
DEVKIT = os.path.join(os.environ.get('DEVKITPRO_WIN', 'C:/devkitPro'), 'devkitA64', 'bin', 'aarch64-none-elf-')
EXE = '.exe' if os.name == 'nt' else ''
PAIRS = {'2913': ('RexStvlxTwo(RAW(ea), (ea), {v})', 'RexStvrxTwo(RAW(ea), (ea), {v})', ['RexStvlxTwo', 'RexStvrxTwo']),
         '1750': ('RexStoreLeftV(RAW(ea), (ea), {v})', 'RexStoreRightV(RAW((ea) & ~15u), (ea), {v})', ['RexStoreLeftV', 'RexStoreRightV'])}

HEAD = r'''
#include <arm_neon.h>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstring>
using u8 = uint8_t; using u16 = uint16_t; using u32 = uint32_t; using u64 = uint64_t; using s64 = int64_t;
union Reg { u64 q; s64 sq; u32 w; }; union Vec { alignas(16) u8 b[16]; };
struct Ctx { Reg r[32]; Vec v[32]; };
register Ctx* ctx_reg asm("x27");
extern const u8 kRow[256];   // lvsl's rows, a register's bytes in reverse order
#define RAW(e) (base + (u32)(e))
static inline void ST(u8* p, uint8x16_t v) { vst1q_u8(p, v); }
static inline uint8x16_t LD(const u8* p) { return vld1q_u8(p); }
static inline uint8x16_t REV(uint8x16_t v) { v = vrev64q_u8(v); return vextq_u8(v, v, 8); }
static inline uint8x16_t PERM(uint8x16_t a, uint8x16_t b, uint8x16_t c) { return vqtbl2q_u8(uint8x16x2_t{{a, b}}, veorq_u8(vandq_u8(c, vdupq_n_u8(31)), vdupq_n_u8(15))); }
'''
COPY = r'''
extern "C" void copy_t(Ctx*, u8* base) {
  Ctx& ctx = *ctx_reg; Reg r11{}, r26{}, r27{}, r29{}, r30{}, r31{}; u32 ea, temp;
  u8 *v0 = ctx.v[0].b, *v13 = ctx.v[13].b, *v12 = ctx.v[12].b, *v7 = ctx.v[7].b;
  r26.q = ctx.r[3].q; r29.q = ctx.r[5].q; r30.q = r26.q; r31.q = ctx.r[4].q; r27.sq = 15;
  r11.sq = (s64)(-r26.q); ctx.r[10].q = r11.w & 15;
  if (ctx.r[10].w != 0) {
    ea = ctx.r[4].w & ~15u; ST(v0, REV(LD(RAW(ea)))); r30.q = ctx.r[10].q + r26.q;
    ea = (ctx.r[4].w + r27.w) & ~15u; ST(v13, REV(LD(RAW(ea)))); r31.q = ctx.r[10].q + ctx.r[4].q;
    temp = ctx.r[4].w; ST(v7, LD(&kRow[(temp & 15) * 16])); r29.q = r29.q - ctx.r[10].q;
    ST(v0, PERM(LD(v0), LD(v13), LD(v7))); ea = r26.w; @LEFT@;
  }
  temp = r31.w; ST(v0, LD(&kRow[(temp & 15) * 16]));
  if (!(r29.w < 16)) {
    r11.q = r29.w >> 4;
    do {
      ea = r31.w & ~15u; ST(v13, REV(LD(RAW(ea)))); r11.sq = r11.sq - 1;
      ea = (r31.w + r27.w) & ~15u; ST(v12, REV(LD(RAW(ea)))); r29.sq = r29.sq - 16;
      ST(v13, PERM(LD(v13), LD(v12), LD(v0))); r31.sq += 16;
      ea = r30.w & ~15u; ST(RAW(ea), REV(LD(v13))); r30.sq += 16;
    } while (r11.w != 0);
  }
  if (r29.w != 0) {
    r11.q = r31.q + r29.q; ea = r31.w & ~15u; ST(v13, REV(LD(RAW(ea)))); ctx.r[10].sq = -1;
    temp = r31.w + r29.w; ST(v0, LD(&kRow[(temp & 15) * 16]));
    ea = (r11.w + ctx.r[10].w) & ~15u; ST(v12, REV(LD(RAW(ea))));
    ST(v0, PERM(LD(v13), LD(v12), LD(v0))); ea = r30.w + r29.w; @RIGHT@;
  }
  ctx.r[3].q = r26.q;
}
'''
ROWS = 'extern const u8 kRow[256] = {%s};\n' % ', '.join(str(15 - i + sh) for sh in range(16) for i in range(16))


def helpers():
    """name -> text of the inline functions in the rules' strings"""
    out = {}
    for path in sorted(glob.glob(os.path.join(RULES, '*.py'))):
        with open(path, encoding='utf-8') as f:
            tree = ast.parse(f.read())
        for n in ast.walk(tree):
            text = n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None
            if isinstance(n, (ast.List, ast.Tuple)) and len(n.elts) > 1 and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in n.elts):
                text = '\n'.join(e.value for e in n.elts)
            for m in re.finditer(r'^(?:template <[^>]*> )?\[\[gnu::always_inline\]\] static inline [^\n(]*?\b(\w+)\([^\n{]*\{', text or '', re.M):
                i, depth = m.end(), 1
                while i < len(text) and depth:
                    depth += {'{': 1, '}': -1}.get(text[i], 0)
                    i += 1
                if not depth:
                    out.setdefault(m[1], text[m.start():i])
    return out


def with_parts(names, every):
    order = []

    def visit(n):
        for k in every:
            if k != n and k not in order and re.search(r'\b%s\b' % k, every[n]):
                visit(k)
        if n not in order:
            order.append(n)
    for n in names:
        visit(n)
    return '\n'.join(every[n] for n in order)


def build(tmp, tag, texts, left, right):
    src, obj, elf = (os.path.join(tmp, tag + e) for e in ('.cpp', '.o', '.elf'))
    body = COPY.replace('@LEFT@', left.replace('{v}', 'v0')).replace('@RIGHT@', right.replace('{v}', 'v0'))
    with open(src, 'w', encoding='utf-8') as f:
        f.write(HEAD + ROWS + texts + body)
    flags = ['-O3', '-std=gnu++23', '-march=armv8-a+crc+crypto', '-mtune=cortex-a57', '-fno-strict-aliasing', '-ffp-contract=off', '-fno-exceptions', '-ffixed-x27', '-w']
    for cmd in ([DEVKIT + 'g++' + EXE, *flags, '-c', src, '-o', obj], [DEVKIT + 'ld' + EXE, '-Ttext=0x10000000', '-e', '0', obj, '-o', elf]):
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            sys.exit('two_piece_stores_copy_test: does not build (%s): %s' % (tag, r.stderr[:1500]))
    return a64_run.Image(elf, DEVKIT + 'objdump' + EXE)


CTX, STACK, TO, FROM = 0x30000000, 0x60000000, 0x4000, 0x8000


def wrong(img, step=1, stop=0):
    rng, bad, runs, example = random.Random(2913), 0, 0, None
    for a in range(0, 16, step):
        for b in range(16):
            for tail in [*range(18), 31 + a % 3]:
                n = (-a & 15) + tail
                mem = {CTX + i: rng.randrange(256) for i in range(32 * 24)}
                mem.update({STACK - 512 + i: rng.randrange(256) for i in range(512)})
                mem.update({q + i: rng.randrange(256) for q in (TO - 32, FROM - 32) for i in range(144)})
                for r, v in ((3, TO + a), (4, FROM + b), (5, n)):
                    mem.update({CTX + 8 * r + i: v >> (8 * i) & 255 for i in range(8)})
                want = {k: v for k, v in mem.items() if k < 0x10000}
                want.update({TO + a + i: mem[FROM + b + i] for i in range(n)})
                img.run('copy_t', mem, {0: CTX, 1: 0, 27: CTX}, STACK)
                off = [k - TO for k, v in want.items() if mem[k] != v]
                runs += 1
                if off:
                    bad += 1
                    example = example or 'to ..%x, from ..%x, %d bytes: wrong at %s' % (a, b, n, off[:8])
                    if bad == stop:
                        return bad, runs, example
    return bad, runs, example


if not shutil.which(DEVKIT + 'g++' + EXE):
    print('two_piece_stores_copy_test: no %sg++, nothing was looked at' % DEVKIT)
    sys.exit(0)
every, failures = helpers(), 0
with tempfile.TemporaryDirectory() as tmp:
    for idea, (left, right, names) in PAIRS.items():
        if not all(n in every for n in names):
            print('note: idea %s has no store helpers in these rules' % idea)
            continue
        bad, runs, example = wrong(build(tmp, 'i' + idea, with_parts(names, every), left, right))
        failures += bad > 0
        print('%sidea %s: %d runs, %d wrong %s' % ('FAIL: ' if bad else '', idea, runs, bad, example or ''))
        if idea == '2913':
            old = {n: re.sub(r'\bb \+ \((\d+) - o\)', r'f + \1', every[n]).replace('uint8_t* const k', 'const uint8_t* const f = b - o; uint8_t* const k', 1) for n in names}
            bad, runs, example = wrong(build(tmp, 'old', with_parts(names, {**every, **old}), left, right), 5, 1)
            failures += not bad
            print('%scontrol, the text of 27 December: %s' % ('' if bad else 'FAIL: ', example or 'not found wrong in %d runs' % runs))
print('two_piece_stores_copy_test:', 'FAILED' if failures else 'ok')
sys.exit(1 if failures else 0)
