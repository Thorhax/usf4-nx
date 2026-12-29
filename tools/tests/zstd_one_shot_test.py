#!/usr/bin/env python3
"""Port 1923: the captures' compressor (zstd, RENUT_ZSTD_ONE_SHOT) gives the bytes that zstd gives without that switch: both are built with
gpu.cmake's other switches, and ZSTD_compress() at several levels of texts, noise, runs, structured data and mixtures of 0 to 3 million
bytes is compared and unpacked again.
Run: python tools/tests/zstd_one_shot_test.py   (clang in the PATH)
"""
import glob
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB = os.path.join(ROOT, 'app/thirdparty/reblue-XenosRecomp/thirdparty/zstd/lib')
with open(os.path.join(ROOT, 'app/src/renut_engine/gpu/gpu.cmake'), encoding='utf-8') as f:
    cmake = f.read()
switches = sorted(set(re.findall(r'\bZSTD_(?:EXCLUDE|DISABLE)_\w+', cmake)))
assert len(switches) == 8 and 'RENUT_ZSTD_ONE_SHOT=1' in cmake
MAIN = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "zstd.h"
static unsigned seed = 11;
static unsigned draw(void) { seed = seed * 1664525u + 1013904223u; return seed >> 9; }
int main(void) {
  static const size_t sizes[] = {0, 1, 7, 100, 1500, 16383, 16385, 70000, 131072, 131073, 262145, 700001, 3000000};
  static const int levels[] = {1, 1, 0, 3, -5, 19};
  unsigned char *in = malloc(3000000), *back = malloc(3000000);
  size_t room = ZSTD_compressBound(3000000);
  unsigned char *out = malloc(room);
  for (int kind = 0; kind < 6; ++kind)
    for (int s = 0; s < 13; ++s) {
      const size_t n = sizes[s];
      for (size_t i = 0; i < n; ++i)
        in[i] = kind == 0 ? draw() : kind == 1 ? "the state of a draw "[(i + (draw() % 97 == 0)) % 20] : kind == 2 ? (i / 1000) & 3
                : kind == 3 ? (i % 4 == 0 ? i >> 2 : i % 4 == 3 ? 0x3F : draw() & 7) : kind == 4 ? (i > 5000 && draw() % 50 ? in[i - 4999] : draw())
                                                                                              : (i / 60000 % 2 ? draw() : i & 0x0F);
      for (int l = 0; l < 6; ++l) {
        const size_t m = ZSTD_compress(out, l == 1 && n > 100 ? n / 2 : room, in, n, levels[l]);  /* (once with too little room) */
        unsigned long long h = 14695981039346656037ull;
        if (ZSTD_isError(m)) { printf("%d %zu %d: %s\n", kind, n, l, ZSTD_getErrorName(m)); continue; }
        for (size_t i = 0; i < m; ++i) h = (h ^ out[i]) * 1099511628211ull;
        if (ZSTD_decompress(back, n, out, m) != n || memcmp(in, back, n)) { printf("does not come back\n"); return 1; }
        printf("%d %zu %d: %zu %016llx\n", kind, n, l, m, h);
      }
    }
  return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    main = os.path.join(tmp, 'main.c')
    with open(main, 'w') as f:
        f.write(MAIN)
    out = []
    for flag in (0, 1):
        exe = os.path.join(tmp, 't%d.exe' % flag)
        files = [f for d in ('common', 'compress', 'decompress') for f in glob.glob(os.path.join(LIB, d, '*.c'))]
        r = subprocess.run(['clang', '-O2', '-w', *['-D' + s for s in switches], '-DRENUT_ZSTD_ONE_SHOT=%d' % flag, '-I' + LIB, main, *files, '-o', exe],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[:3000]
        r = subprocess.run([exe], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout[-300:]
        out.append(r.stdout)
assert out[0].count('\n') == 6 * 13 * 6 and 'too small' in out[0]
for a, b in zip(out[0].splitlines(), out[1].splitlines()):
    assert a == b, (a, b)
print('zstd_one_shot_test: ok (%d frames the same)' % out[0].count('\n'))
