#!/usr/bin/env python3
"""Port 1923: ZXC as the runtime has it (RENUT_ZXC_SMALL: no dictionary decoders, the second shuffle table made by the first context)
against ZXC as it came: the table's 18,432 bytes; blocks of every level, whole, cut and damaged, decoded with the same results; a dictionary
is refused.
Run: python tools/tests/zxc_small_test.py   (clang in the PATH)
"""
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB = os.path.join(ROOT, 'sdk/thirdparty/zxc')
FILES = ['zxc_common.c', 'zxc_pivco_tables.c', 'zxc_dict.c', 'zxc_dispatch.c', 'zxc_pstream.c', 'zxc_seekable.c', 'zxc_compress.c', 'zxc_decompress.c', 'zxc_huffman.c']
with open(os.path.join(ROOT, 'sdk/src/filesystem/CMakeLists.txt'), encoding='utf-8') as f:
    cmake = f.read()
assert 'RENUT_ZXC_SMALL' in cmake and all('/src/lib/' + f in cmake for f in FILES)
MAIN = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "zxc_buffer.h"
#include "zxc_error.h"
#include "zxc_opts.h"
#include "../src/lib/zxc_pivco_tables.h"
static unsigned seed = 5;
static unsigned draw(void) { seed = seed * 1664525u + 1013904223u; return seed >> 9; }
static unsigned long long hash(const unsigned char *p, size_t n) {
  unsigned long long h = 14695981039346656037ull;
  for (size_t i = 0; i < n; ++i) h = (h ^ p[i]) * 1099511628211ull;
  return h;
}
int main(void) {
  enum { N = 262144 };
  unsigned char *in = malloc(N), *back = malloc(N + 4096), *out = malloc(zxc_compress_block_bound(N));
  zxc_cctx *c = zxc_create_cctx();
  zxc_dctx *d = zxc_create_dctx();
  for (int kind = 0; kind < 6; ++kind)
    for (int level = 1; level <= 7; ++level)
      for (int s = 0; s < 4; ++s) {
        static const int sizes[] = {900, 20000, 65536, N};
        const int n = sizes[s];
        if (zxc_cctx_set_param(c, ZXC_C_LEVEL, level) != ZXC_OK) continue;
        for (int i = 0; i < n; ++i)
          in[i] = kind == 0 ? draw() : kind == 1 ? "the state of a draw, "[(i + (draw() % 97 == 0)) % 21] : kind == 2 ? (draw() & draw() & 63)
                  : kind == 3 ? (i % 4 == 0 ? i >> 2 : i % 4 == 3 ? 0x3F : draw() & 7) : kind == 4 ? (i > 5000 && draw() % 50 ? in[i - 4999] : draw() & 31)
                                                                                                : 'a' + __builtin_ctz(draw() | 1 << 20);
        const long long m = zxc_compress_block(c, in, n, out, zxc_compress_block_bound(N));
        printf("%d %d %d: %lld", kind, level, n, m);
        if (m > 0) {
          long long r = zxc_decompress_block(d, out, m, back, zxc_decompress_block_bound(n));
          printf(" %lld %d", r, r == n && !memcmp(in, back, n));
          r = zxc_decompress_block(d, out, m, back, n);  /* just enough room */
          printf(" %lld %d", r, r == n && !memcmp(in, back, n));
          for (int broken = 0; broken < 6; ++broken) {
            const long long cut = broken < 2 ? m - 1 - draw() % m : m, at = draw() % m;
            unsigned char kept = out[at];
            if (broken >= 2) out[at] ^= 1 + draw() % 255;
            memset(back, 0, n);
            r = zxc_decompress_block(d, out, cut, back, n);
            printf(" %lld:%016llx", r, r > 0 ? hash(back, r) : 0ull);
            out[at] = kept;
          }
        }
        printf("\n");
      }
  printf("table %016llx\n", hash(&zxc_pivco_idxb_pre[0][0][0], sizeof(zxc_pivco_idxb_pre)));
  printf("dictionary %d\n", zxc_dctx_set_dict(d, in, 1000, NULL));
  zxc_free_cctx(c);
  zxc_free_dctx(d);
  return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    main = os.path.join(tmp, 'main.c')
    with open(main, 'w') as f:
        f.write(MAIN)
    out = []
    for small in (0, 1):
        exe = os.path.join(tmp, 't%d.exe' % small)
        r = subprocess.run(['clang', '-O2', '-w', '-std=c11', '-DZXC_STATIC_DEFINE', '-DZXC_ONLY_DEFAULT', '-DZXC_FUNCTION_SUFFIX=_default',
                            *(['-DRENUT_ZXC_SMALL'] if small else []), '-I' + LIB + '/include', '-I' + LIB + '/src/lib', '-I' + LIB + '/src/lib/vendors',
                            main, *[LIB + '/src/lib/' + f for f in FILES], '-o', exe], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[:3000]
        r = subprocess.run([exe], capture_output=True, text=True)
        assert r.returncode == 0, (small, r.returncode)
        out.append(r.stdout.splitlines())
assert len(out[0]) >= 6 * 6 * 4 and out[0][-1] == 'dictionary 0' and out[1][-1] == 'dictionary -19', (len(out[0]), out[0][-1], out[1][-1])
for a, b in zip(out[0][:-1], out[1][:-1]):
    assert a == b, (a, b)
assert sum(' 1 ' in x for x in out[0]) >= 100
print('zxc_small_test: ok (%d blocks the same)' % (len(out[0]) - 2))
