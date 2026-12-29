#!/usr/bin/env python3
"""Port 1927: what tools/switch/nxvideo/nxvideo_less.h puts in the place of files of devkitPro's FFmpeg.
1. The quarter-sample motion as one function (qpel_one.h) against FFmpeg's own functions (the SDK's qpeldsp.c as it came): every position, both
   sizes, put, averaged and without rounding, on noise, edges and ramps.
2. With devkitPro's switch-ffmpeg here: the movie library linked with and without the header. The files named there are gone and no other came, the
   descriptions of the three codecs are the library's word for word, and no option of a decoder has a default that is given as text (what the
   parsers left out would have read).

    python tools/tests/nxvideo_less_test.py   (clang in the PATH)
"""
import os, re, struct, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
FF, NXV = ROOT + '/sdk/thirdparty/FFmpeg', ROOT + '/tools/switch/nxvideo'
DKP = os.environ.get('DEVKITPRO_WIN') or 'C:/devkitPro'
BIN, LIBS = DKP + '/devkitA64/bin/aarch64-none-elf-', DKP + '/portlibs/switch'
EXE = '.exe' if os.name == 'nt' else ''
MAIN = r'''
#include <stdio.h>
#include <string.h>
#include "qpel_one.h"
void old_init(NxvQpelTables *c);
void ff_qpeldsp_init_x86(void *c) {}
enum { W = 48, H = 40 };
static uint32_t seed = 11;
static unsigned draw(void) { seed = seed * 1664525u + 1013904223u; return seed >> 13; }
int main(void) {
  static NxvQpelTables a, b;
  static uint8_t src[W * H], da[W * H], db[W * H];
  long blocks = 0;
  old_init(&a);
  nxv_qpel_tables(&b);
  for (int round = 0; round < 800; ++round) {
    for (int i = 0; i < W * H; ++i)
      src[i] = round % 4 == 0 ? draw() : round % 4 == 1 ? (draw() & 1 ? 255 : 0) : round % 4 == 2 ? (i % W * 7 + i / W * 5 + round) & 255
                                                                                                 : 128 + (int)(draw() % 9) - 4;
    for (int at = 0; at < 96; ++at, ++blocks) {
      const int from = (1 + draw() % 12) * W + 1 + draw() % 12, to = (2 + draw() % 12) * W + 2 + draw() % 12;
      for (int i = 0; i < W * H; ++i) da[i] = db[i] = draw();
      (&a.put[0][0])[at](da + to, src + from, W);
      (&b.put[0][0])[at](db + to, src + from, W);
      if (memcmp(da, db, sizeof(da))) { printf("differs: table %d size %d at %d\n", at / 32, at / 16 % 2, at % 16); return 1; }
    }
  }
  printf("%ld blocks the same\n", blocks);
  return 0;
}
'''


def run(*c, **k):
    r = subprocess.run(list(c), capture_output=True, text=True, errors='replace', **k)
    if r.returncode:
        sys.exit('FAILED: %s\n%s' % (' '.join(c)[:300], (r.stdout + r.stderr)[:3000]))
    return r.stdout


class Image:
    """a relocatable file linked at a fixed place, so that its tables hold addresses"""

    def __init__(self, o):
        subprocess.run([BIN + 'ld', '-e', '0', '--unresolved-symbols=ignore-all', '-Ttext=0x100000', '-o', o + '.x', o], capture_output=True)
        self.data, self.sections, self.names = open(o + '.x', 'rb').read(), [], {}
        for l in run(BIN + 'objdump', '-h', '-w', o + '.x').splitlines():
            p = l.split()
            if len(p) > 6 and p[0].isdigit():
                self.sections.append((int(p[3], 16), int(p[2], 16), int(p[5], 16), 'CONTENTS' in l))
        for l in run(BIN + 'nm', '-S', o + '.x').splitlines():
            p = l.split()
            if len(p) == 4:
                self.names.setdefault(p[3], []).append((int(p[0], 16), int(p[1], 16)))

    def at(self, a, n):
        for v, size, f, there in self.sections:
            if v and v <= a < v + size:
                return self.data[f + a - v:f + a - v + n] if there else bytes(n)
        raise KeyError(hex(a))

    def text(self, a):
        return self.at(a, 300).split(b'\0')[0].decode() if a else None

    def descriptions(self, table):
        out = {}
        at, size = self.names[table][0]
        for k in range(0, size, 48):
            codec, kind, name, long_name, props, mime, profiles = struct.unpack('<iiQQi4xQQ', self.at(at + k, 48))
            of = [n for n, v in self.names.items() if n.endswith('_profiles') and v[0][0] == profiles] if profiles else []
            out[self.text(name)] = (codec, kind, self.text(long_name), props, bool(mime), of)
        return out


with tempfile.TemporaryDirectory() as t:
    t = t.replace('\\', '/')
    open(t + '/main.c', 'w').write(MAIN)
    open(t + '/crtversion.h', 'w').write('/* Visual C++ has this header; FFmpeg only reads a version from it. */\n')
    inc = ['-I' + d for d in (t, NXV, FF, FF + '/libavcodec', FF + '/compat/atomics/' + ('win32' if os.name == 'nt' else 'gcc'))]
    cc = ['clang', '-O2', '-w', '-std=gnu11', '-DHAVE_AV_CONFIG_H', '-DRENUT_NAMED_DECODERS_ONLY=0', *inc]
    run(*cc, '-Dff_qpeldsp_init=old_init', '-c', FF + '/libavcodec/qpeldsp.c', '-o', t + '/q.o')
    run(*cc, t + '/main.c', t + '/q.o', FF + '/libavcodec/mathtables.c', '-o', t + '/t.exe')
    print('quarter samples:', run(t + '/t.exe').strip())
    if not (os.path.exists(BIN + 'gcc' + EXE) and os.path.exists(LIBS + '/lib/libavcodec.a') and os.path.exists(LIBS + '/include/libavutil/hwcontext_nvtegra.h')):
        print('no devkitA64 with switch-ffmpeg here: the rest skipped')
        sys.exit(0)
    flags = '-O2 -ffunction-sections -fdata-sections -march=armv8-a+crc+crypto -mtune=cortex-a57 -mtp=soft -ftls-model=local-exec -fPIE -D__SWITCH__ -DNX -D_GNU_SOURCE'
    had, size, image, unknown = {}, {}, {}, {}
    for kind in ('whole', 'less'):
        o = t + '/' + kind + '.o'
        run(BIN + 'gcc', *flags.split(), *(['-DNXV_WHOLE_FFMPEG'] if kind == 'whole' else []), '-I' + LIBS + '/include', '-I' + DKP + '/libnx/include', '-c',
            NXV + '/nxvideo.c', '-o', t + '/shim.o')
        run(BIN + 'ld', '-r', '-o', o, t + '/shim.o', '--start-group', LIBS + '/lib/libavcodec.a', LIBS + '/lib/libavutil.a', '--end-group', '-Map', o + '.map')
        head = open(o + '.map', errors='replace').read().split('\nMemory')[0].split('\nDiscarded')[0]
        had[kind] = set(re.findall(r'^\S.*lib(?:avcodec|avutil)\.a\(([^)]+)\)$', head, re.M))
        unknown[kind] = set(run(BIN + 'nm', '-u', o).split()) - {'U', 'w'}
        # what is kept when only the shim's own functions are asked for, as in the program
        keep = sorted(set(re.findall(r' [TR] (nxv_\w+)', run(BIN + 'nm', t + '/shim.o'))))
        run(BIN + 'ld', '-r', '--gc-sections', *sum((['-u', k] for k in keep), []), '-e', keep[0], '-o', o + '.kept', o)
        size[kind] = {}
        for name, n in re.findall(r'^\.(text|rodata|data\.rel\.ro|data|bss|eh_frame)\S*\s+(\d+)\s', run(BIN + 'size', '-A', o + '.kept'), re.M):
            size[kind][name] = size[kind].get(name, 0) + int(n)
        image[kind] = Image(o)
    if had['whole'] == had['less']:
        sys.exit('FAILED: another FFmpeg than nxvideo_less.h was written for: nothing is left out')
    gone = had['whole'] - had['less']
    print('gone:', ' '.join(sorted(gone)))
    assert not had['less'] - had['whole'], had['less'] - had['whole']
    assert unknown['less'] <= unknown['whole'] | {'abort'}, unknown['less'] - unknown['whole']
    for f in ('parseutils.o', 'eval.o', 'random_seed.o', 'sha.o', 'avsscanf.o', 'codec_desc.o', 'qpeldsp.o', 'mpeg4videodec.o', 'jrevdct.o', 'faanidct.o', 'snow_dwt.o'):
        assert f in gone, f + ' is still there'
    old, new = image['whole'].descriptions('codec_descriptors'), image['less'].descriptions('nxv_descriptors')
    assert set(new) == {'h264', 'hevc', 'wmv3'} and all(old[n] == new[n] for n in new), (new, [old[n] for n in new])
    print('descriptions the same:', ' '.join(sorted(new)))
    text_kinds, options = {8, 9, 0xc, 0xf, 0x11, 0x13}, 0  # BINARY, DICT, IMAGE_SIZE, VIDEO_RATE, COLOR, CHLAYOUT
    im = image['whole']
    tables = [(n, v) for n, l in im.names.items() if re.fullmatch(r'(\w+_)?options(\.\d+)?', n) and not n.startswith('nxv') for v in l if v[1] and v[1] % 64 == 0]
    for n, (at, length) in tables:
        for k in range(0, length, 64):
            name, _, _, kind, default = struct.unpack('<QQiiQ', im.at(at + k, 32))
            options += bool(name)
            if name and (kind & 0x10000 or kind in text_kinds):
                assert not default, '%s of %s has a default given as text' % (im.text(name), n)
    assert options > 100 and any(n == 'avcodec_options' for n, _ in tables)
    print('%d options in %d tables, no default given as text' % (options, len(tables)))
    print('kept:', size['whole'], '->', size['less'])
    parts = {k: size['whole'][k] - size['less'].get(k, 0) for k in size['whole']}
    print('less in the program: %d bytes, and %d of .bss' % (sum(v for k, v in parts.items() if k != 'bss'), parts.get('bss', 0)))
print('nxvideo_less_test: ok')
