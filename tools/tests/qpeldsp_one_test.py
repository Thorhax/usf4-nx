#!/usr/bin/env python3
"""Port 1923: FFmpeg's quarter-sample motion functions as one (qpeldsp.c, RENUT_NAMED_DECODERS_ONLY) against the functions of FFmpeg as it
came: every position, both block sizes, put and averaged, on noise, on steps between black and white and on ramps; what lies around the
block stays as it is.
Run: python tools/tests/qpeldsp_one_test.py   (clang in the PATH)
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FF = os.path.join(ROOT, 'sdk/thirdparty/FFmpeg')
MAIN = r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "config.h"
#include "libavcodec/qpeldsp.h"
void old_init(QpelDSPContext *c);
void new_init(QpelDSPContext *c);
void ff_qpeldsp_init_x86(QpelDSPContext *c) {}
enum { W = 48, H = 40 };
static uint32_t seed = 7;
static unsigned draw(void) { seed = seed * 1664525u + 1013904223u; return seed >> 13; }
int main(void) {
  static QpelDSPContext a, b;
  static uint8_t src[W * H], da[W * H], db[W * H];
  long blocks = 0;
  old_init(&a);
  new_init(&b);
  for (int round = 0; round < 1200; ++round) {
    for (int i = 0; i < W * H; ++i)
      src[i] = round % 4 == 0 ? draw() : round % 4 == 1 ? (draw() & 1 ? 255 : 0) : round % 4 == 2 ? (i % W * 7 + i / W * 5 + round) & 255
                                                                                                 : 128 + (int)(draw() % 9) - 4;
    for (int avg = 0; avg < 2; ++avg)
      for (int size = 0; size < 2; ++size)
        for (int at = 0; at < 16; ++at, ++blocks) {
          const int from = (1 + draw() % 12) * W + 1 + draw() % 12, to = (2 + draw() % 12) * W + 2 + draw() % 12;
          for (int i = 0; i < W * H; ++i) da[i] = db[i] = draw();
          (avg ? a.avg_qpel_pixels_tab : a.put_qpel_pixels_tab)[size][at](da + to, src + from, W);
          (avg ? b.avg_qpel_pixels_tab : b.put_qpel_pixels_tab)[size][at](db + to, src + from, W);
          if (memcmp(da, db, sizeof(da))) { printf("differs: avg %d size %d at %d\n", avg, size, at); return 1; }
        }
  }
  printf("%ld blocks\n", blocks);
  return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    main = os.path.join(tmp, 'main.c')
    with open(main, 'w') as f:
        f.write(MAIN)
    with open(os.path.join(tmp, 'crtversion.h'), 'w') as f:
        f.write('/* Visual C++ has this header, a MinGW clang does not; FFmpeg only reads a version from it. */\n')
    inc = ['-I' + tmp, '-I' + FF, '-I' + os.path.join(FF, 'libavcodec'), '-I' + os.path.join(FF, 'compat/atomics', 'win32' if os.name == 'nt' else 'gcc')]
    base = ['clang', '-O2', '-w', '-std=gnu11', '-DHAVE_AV_CONFIG_H', *inc, '-c']
    objects = []
    # (the other names of the file are given another beginning in the one that is FFmpeg's)
    names = ['put_pixels8x8_c', 'avg_pixels8x8_c', 'put_pixels16x16_c', 'avg_pixels16x16_c', 'put_pixels8_l2_8']
    for flag, name in ((0, 'old_init'), (1, 'new_init')):
        o = os.path.join(tmp, name + '.o')
        r = subprocess.run([*base, '-DRENUT_NAMED_DECODERS_ONLY=%d' % flag, '-Dff_qpeldsp_init=' + name, *['-Dff_%s=%s_%s' % (n, name, n) for n in names],
                            os.path.join(FF, 'libavcodec/qpeldsp.c'), '-o', o], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[:3000]
        objects.append(o)
    for f in (main, os.path.join(FF, 'libavcodec/mathtables.c')):
        objects.append(os.path.join(tmp, os.path.basename(f) + '.o'))
        r = subprocess.run([*base, '-DRENUT_NAMED_DECODERS_ONLY=1', f, '-o', objects[-1]], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[:3000]
    exe = os.path.join(tmp, 't.exe')
    r = subprocess.run(['clang', *objects, '-o', exe], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[:3000]
    r = subprocess.run([exe], capture_output=True, text=True)
    sys.exit('FAILED: ' + r.stdout) if r.returncode else print('qpeldsp_one_test: ok,', r.stdout.strip())
