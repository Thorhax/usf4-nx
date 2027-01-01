#!/usr/bin/env python3
"""Port 2000 (splatterhouse-nx, youlaX; 2026-12-28): a float constant below the smallest normal number, folded by tools/ro_constants.py and
tools/ro_constants_cfg.py, stays above nothing in the Switch build's one flush mode, and is the image's own bits everywhere else.
    python tools/tests/ro_tiny_constants_test.py
"""
import os
import re
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = os.path.join(ROOT, 'tools')
sys.path.insert(0, TOOLS)
import ro_constants as ro  # noqa: E402

CXX = os.path.join(os.environ.get('LLVM_BIN', r'C:\devkitPro\msys2\clang64\bin'), 'clang++.exe')
BASE, RDATA = 0x82000000, 0x1000
bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


FLOATS = [0x006CE3EE, 0x806CE3EE, 0x00000001, 0x00800000, 0x00000000, 0x80000000, 0x3F800000, 0x7FC00000]
DOUBLES = [0x0000000000000001, 0x8008000000000000, 0x0010000000000000, 0, 0x3FF0000000000000]


def image():
    im = bytearray(0x3000)
    im[:2] = b'MZ'
    struct.pack_into('<I', im, 0x3C, 0x80)
    im[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<H', im, 0x80 + 6, 1)
    struct.pack_into('<H', im, 0x80 + 20, 0xE0)
    struct.pack_into('<I', im, 0x80 + 24 + 28, BASE)
    struct.pack_into('<8sIIIIIIHHI', im, 0x80 + 24 + 0xE0, b'.rdata', 0x1000, RDATA, 0x1000, RDATA, 0, 0, 0, 0, 0x40000040)
    struct.pack_into('>%dI' % len(FLOATS), im, RDATA, *FLOATS)
    struct.pack_into('>%dQ' % len(DOUBLES), im, RDATA + 0x100, *DOUBLES)
    return bytes(im)


LIS = '\t// lis r11,-32256\n\tctx.r11.s64 = -2113929216;\n'


def lfs(at):
    return '\t// lfs f0,%d(r11)\n\tctx.temp.u32 = REX_LOAD_D_U32(ctx.r11.u32, %d);\n\tctx.f0.f64 = double(ctx.temp.f32);\n' % (at, at)


def lfd(at):
    return '\t// lfd f0,%d(r11)\n\tctx.f0.u64 = REX_LOAD_D_U64(ctx.r11.u32, %d);\n' % (at, at)


def tree(folder, label):
    """one function: the address, then every constant; with a label between, only the second step (over the control flow) knows it"""
    os.makedirs(folder)
    loads = [lfs(RDATA + 4 * i) for i in range(len(FLOATS))] + [lfd(RDATA + 0x100 + 8 * i) for i in range(len(DOUBLES))]
    loads += ['\t// lwz r3,%d(r11)\n\tctx.r3.u64 = REX_LOAD_D_U32(ctx.r11.u32, %d);\n' % (RDATA, RDATA)]
    head = LIS + ('loc_82002004:\n' if label else '')
    open(os.path.join(folder, 'x_recomp.0.cpp'), 'w', newline='\n').write(
        '#include "x_pch.h"\nDEFINE_REX_FUNC(sub_82002000) {\n\tREX_FUNC_PROLOGUE();\n' + head + ''.join(loads) + '\t// blr \n\treturn;\n}\n')
    open(os.path.join(folder, 'x_pch.h'), 'w', newline='\n').write(
        '#define REX_IMAGE_BASE 0x%08Xull\n#define REX_IMAGE_SIZE 0x3000ull\n#define REX_MEMORY_SIZE 0x100000000ull\n' % BASE)


def run(folder, path, env=None):
    out = ''
    for tool in ('ro_constants.py', 'ro_constants_cfg.py'):
        p = subprocess.run([sys.executable, os.path.join(TOOLS, tool), '--gen', folder, '--image', path], capture_output=True, text=True,
                           env=dict(os.environ, **(env or {})))
        if p.returncode:
            sys.exit('FAIL %s: %s%s' % (tool, p.stdout, p.stderr))
        out += p.stdout
    return open(os.path.join(folder, 'x_recomp.0.cpp')).read(), open(os.path.join(folder, 'x_pch.h')).read(), out


def words(text):
    """(address, the value as written) of every folded load"""
    return [(int(a, 16), v) for a, v in re.findall(r'REX_RO_(?:CFG_)?[UF]\d+\(0x([0-9A-F]{8}), ((?:REX_RO_TINY\d+\([^)]*\))|0x[0-9A-Fa-f]+)', text)]


PROGRAM = r'''
#include <bit>
#include <cstdint>
#include <cstdio>
#include <immintrin.h>
using u32 = uint32_t; using u64 = uint64_t;
%s
// Splatterhouse's merge of two bounding spheres: one centre, so nothing between them: the test must fail, as on the 360
template <typename T> bool Apart(T apart, T threshold) { volatile T a = apart, d = a - threshold; return d >= 0; }
int main() {
#if defined(REX_FPCR_ONE_MODE)
  _mm_setcsr(_mm_getcsr() | 0x8040);  // the flush mode: denormals read and written as zero
#endif
  const float f = std::bit_cast<float>(u32(REX_RO_TINY32(0x006CE3EEu)));
  const double d = std::bit_cast<double>(u64(REX_RO_TINY64(0x1ull)));
  std::printf("%%d %%d %%d %%d %%08X %%08X %%016llX\n", Apart(0.0f, f), Apart(1.0e-30f, f), Apart(0.0, d), Apart(1.0e-300, d),
              u32(REX_RO_TINY32(0x006CE3EEu)), u32(REX_RO_TINY32(0x806CE3EEu)), (unsigned long long)u64(REX_RO_TINY64(0x8008000000000000ull)));
}
'''

with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, 'image.bin')
    open(path, 'wb').write(image())
    expect_f = [v & 0x7F800000 == 0 and v & 0x7FFFFF != 0 for v in FLOATS]
    expect_d = [v & (0x7FF << 52) == 0 and v & ((1 << 52) - 1) != 0 for v in DOUBLES]
    for label, name in ((False, 'ro_constants'), (True, 'ro_constants_cfg')):
        text, pch, out = run(tree(os.path.join(d, name), label) or os.path.join(d, name), path)
        got = words(text)
        n = len(FLOATS) + len(DOUBLES)
        check(len(got) == n + 1 and ('REX_RO_CFG_' in text) == label, '%s: every load folded (%d)' % (name, len(got)))
        check([('TINY32' in v) for _, v in got[:len(FLOATS)]] == expect_f, '%s: the floats below the smallest normal number and only those' % name)
        check([('TINY64' in v) for _, v in got[len(FLOATS):n]] == expect_d, '%s: the doubles too' % name)
        check('TINY' not in got[n][1], '%s: an integer load of the same word is left as it is' % name)
        bits = [int(re.search(r'0x([0-9A-Fa-f]+)', v).group(1), 16) for _, v in got]
        check(bits == FLOATS + DOUBLES + [FLOATS[0]], "%s: the image's own bits are in the text" % name)
        check('of them floats below the smallest normal number' in out, '%s: said' % name)
        again, pch2, _ = run(os.path.join(d, name), path)
        check(again == text and pch2 == pch, '%s: a second run changes nothing' % name)
        tree(os.path.join(d, name + '_off'), label)
        plain, _, _ = run(os.path.join(d, name + '_off'), path, {'RENUT_RO_TINY': '0'})
        bare = lambda t: re.sub(r'(0x[0-9A-F]+)u(?:ll)?', r'\1', re.sub(r'REX_RO_TINY\d+\(([^)]*)\)', r'\1', t))
        check('REX_RO_TINY' not in plain and bare(text) == bare(plain), '%s: RENUT_RO_TINY=0 writes them plain' % name)
        block = pch[pch.index(ro.MARKER_TINY):pch.index('#define REX_MEMORY_SIZE')]
    if os.path.exists(CXX):
        src = os.path.join(d, 't.cpp')
        open(src, 'w').write(PROGRAM % block)
        def compiled(*flags):
            exe = os.path.join(d, 't.exe')
            subprocess.run([CXX, '-std=c++20', '-O1', '-static', *flags, src, '-o', exe], check=True, env=dict(os.environ, PATH=os.path.dirname(CXX) + os.pathsep + os.environ['PATH']))
            return subprocess.run([exe], capture_output=True, text=True).stdout.split()
        one, image_bits = ['0', '1', '0', '1', '00800000', '80800000', '8010000000000000'], ['006CE3EE', '806CE3EE', '8008000000000000']
        check(compiled('-D__SWITCH__', '-DREX_FPCR_ONE_MODE') == one, 'the flush mode: two spheres with one centre fail the test, others pass')
        check(compiled('-D__SWITCH__', '-DREX_FPCR_ONE_MODE', '-DREX_RO_TINY_OFF') == ['1', '1', '1', '1'] + image_bits, 'without the port they pass it (the fault)')
        check(compiled() == ['0', '1', '0', '1'] + image_bits, "a build that keeps such numbers has the image's bits")
        check(compiled('-D__SWITCH__') == ['0', '1', '0', '1'] + image_bits, 'the Switch without the one flush mode too')
    else:
        print('SKIPPED: no %s' % CXX)
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
