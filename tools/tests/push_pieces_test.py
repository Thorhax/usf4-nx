#!/usr/bin/env python3
"""Port 1736: plume_deko3d_commands.cpp's pushUniformInPieces, taken out of the file as it stands: every size from 4 to 2100 bytes, with and
without the NaN flush, pushes the words turned round, in pieces of at most 1 KB, and reads and turns no more than it pushes.

    python tools/tests/push_pieces_test.py [--clang CLANG++] [--mutants]
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MUTANTS = [
    ('all 256 words turned', 'i < count;', 'i < 256;'),
    ('the last word is left', 'i < count;', 'i + 1 < count;'),
    ('NaNs stay', 'if (nanFlush && ', 'if (false && '),
    ('NaNs always go', 'if (nanFlush && ', 'if ('),
    ('the second piece is the first again', 'static_cast<const uint8_t *>(data) + done', 'static_cast<const uint8_t *>(data)'),
    ('and lies on the first', 'offset + done, turned', 'offset, turned'),
]
MAIN = r'''
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>
struct RenderCommandList {};
static uint64_t g_turned = 0;
static uint32_t Turn(uint32_t v) { ++g_turned; return __builtin_bswap32(v); }
static std::vector<uint8_t> g_out;
static uint32_t g_most = 0;
static bool Deko3DPushUniform(RenderCommandList *, uint64_t address, uint32_t uboSize, uint32_t offset, const void *data, uint32_t size) {
    if (address != 0x1000 || uboSize != 4096 || offset + size > g_out.size()) return false;
    g_most = std::max(g_most, size);
    std::memcpy(g_out.data() + offset, data, size);
    return true;
}
#define __builtin_bswap32 Turn
#include "pieces.inc"
#undef __builtin_bswap32
int main() {
    std::mt19937 rng(1);
    RenderCommandList list;
    int bad = 0;
    for (uint32_t size = 4; size <= 2100; size += 4)
        for (int flush = 0; flush < 2; ++flush) {
            const uint32_t offset = 16 * (rng() % 16), words = size / 4;
            std::vector<uint32_t> in(words);
            for (uint32_t &v : in) v = rng() % 5 ? rng() : __builtin_bswap32(0x7F800000u | (rng() & 0x807FFFFFu));
            g_out.assign(4096, 0xAA);
            g_turned = 0, g_most = 0;
            pushUniformInPieces(&list, 0x1000, 4096, offset, in.data(), size, flush != 0);
            std::vector<uint8_t> want(4096, 0xAA);
            for (uint32_t i = 0; i < words; ++i) {
                uint32_t v = __builtin_bswap32(in[i]);
                if (flush && (v & 0x7F800000u) == 0x7F800000u) v = 0;
                std::memcpy(want.data() + offset + i * 4, &v, 4);
            }
            bad += want != g_out || g_turned != words || g_most > 1024;
        }
    printf("push_pieces_test: %s\n", bad ? "FAILED" : "ok");
    return bad != 0;
}
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--clang', default='C:/devkitPro/msys2/clang64/bin/clang++.exe')
    ap.add_argument('--mutants', action='store_true')
    a = ap.parse_args()
    text = open(ROOT + '/app/thirdparty/plume/plume_deko3d_commands.cpp', encoding='utf-8').read()
    at = text.index('[[gnu::noinline, gnu::cold]] static void pushUniformInPieces(')
    code = text[at:text.index('\n    }\n', at) + 7]
    for _, old, _ in MUTANTS:
        if code.count(old) != 1:
            sys.exit('push_pieces_test: %d times: %s' % (code.count(old), old))
    clang = a.clang if os.path.exists(a.clang) else shutil.which('clang++')
    if not clang:
        print('push_pieces_test: skipped: no clang++ (--clang)')
        return 0
    with tempfile.TemporaryDirectory() as tmp:

        def run(c):
            open(tmp + '/pieces.inc', 'w', encoding='utf-8').write(c)
            open(tmp + '/t.cpp', 'w', encoding='utf-8').write(MAIN)
            p = subprocess.run([clang, '-std=c++20', '-O1', '-static', '-w', '-I', tmp, tmp + '/t.cpp', '-o', tmp + '/t.exe'], capture_output=True, text=True)
            if p.returncode:
                sys.exit(p.stderr[:3000])
            return subprocess.run([tmp + '/t.exe'], capture_output=True, text=True, timeout=60)
        p = run(code)
        print(p.stdout.strip())
        if p.returncode or not a.mutants:
            return p.returncode
        missed = [n for n, old, new in MUTANTS if run(code.replace(old, new)).returncode == 0]
    print('push_pieces_test: %d broken ways, %d not seen %s' % (len(MUTANTS), len(missed), missed or ''))
    return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main())
