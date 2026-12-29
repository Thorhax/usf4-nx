#!/usr/bin/env python3
"""Port 1686 (host code round 2, 2026-12-27): FFmpeg's XMA decoder as the console runs it, before and after ports 1685 and 1686: compiled by the Switch's
compiler twice (RENUT_XMA_PLAIN: FFmpeg's own bit reader and NEON loops), translated for the PC (a64_on_pc.py), run over the same frames (and the FFTs and
IMDCTs of every size alone), compared bit for bit, and its instructions counted.

    python tools/tests/xma_a64_test.py [ROUNDS] [--frames N] [--work DIR]

ROUNDS: so many sounds of random frames. XMA_FILES (the environment): a folder with XMA1 waves (a game's own), N frames of each. Needs devkitA64 and
clang++, and Windows (a64_machine.h takes the programs' own addresses); without them nothing is run."""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..')).replace('\\', '/')
FF = ROOT + '/sdk/thirdparty/FFmpeg'
DKP = os.environ.get('DEVKITPRO_PC', 'C:/devkitPro')
BIN = DKP + '/devkitA64/bin'
FLAGS = ('-march=armv8-a+crc+crypto -mtune=cortex-a57 -mtp=soft -ftls-model=local-exec -D__SWITCH__ -DNX -D_GNU_SOURCE -Wno-psabi -O3 -DNDEBUG -fPIC '
         '-mearly-ra=none -mno-outline-atomics -mcmodel=small -fno-strict-aliasing -ffp-contract=off -w -DHAVE_ARMV8=1 -DHAVE_AV_CONFIG_H '
         '-DHAVE_INLINE_ASM=1 -DHAVE_NEON=1 -D_USE_MATH_DEFINES -g1').split()
SAME = ['libavcodec/' + f for f in ('wma.c wma_common.c wma_freqs.c bitstream.c mathtables.c fft_float.c mdct_float.c sinewin.c '
                                    'aarch64/fft_init_aarch64.c').split()] + \
       ['libavutil/' + f for f in 'float_dsp.c log2_tab.c intmath.c reverse.c aarch64/float_dsp_init.c aarch64/float_dsp_neon.S'.split()]
OURS = ['libavcodec/wmaprodec.c', 'libavcodec/aarch64/fft_neon.S', 'libavcodec/aarch64/mdct_neon.S']
STUBS = """#include <stddef.h>
void* malloc(size_t n) { __builtin_trap(); }
void free(void* p) { __builtin_trap(); }
void* calloc(size_t n, size_t m) { __builtin_trap(); }
void* realloc(void* p, size_t m) { __builtin_trap(); }
void abort(void) { __builtin_trap(); }
int* __errno(void) { static int e; return &e; }
struct _reent; struct _reent* __getreent(void) { static char r[1024]; return (struct _reent*)r; }
"""


def main():
    args, work, frames = sys.argv[1:], None, '60'
    if '--work' in args:
        k = args.index('--work')
        work = args[k + 1]
        del args[k:k + 2]
    if '--frames' in args:
        k = args.index('--frames')
        frames = args[k + 1]
        del args[k:k + 2]
    clang = shutil.which('clang++') or DKP + '/msys2/clang64/bin/clang++.exe'
    gcc = BIN + '/aarch64-none-elf-gcc.exe'
    if os.name != 'nt' or not os.path.exists(gcc) or not os.path.exists(clang):
        print('xma_a64_test: no devkitA64 or no clang++: not run')
        return 0
    os.environ['PATH'] = BIN + os.pathsep + os.path.dirname(clang) + os.pathsep + os.environ['PATH']
    tmp = (work or tempfile.mkdtemp(prefix='xma_a64_')).replace('\\', '/')
    os.makedirs(tmp, exist_ok=True)

    def run(*command):
        r = subprocess.run(command, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit('failed: ' + ' '.join(command)[:400] + '\n' + (r.stdout + r.stderr)[-1500:])
        return r.stdout

    def made(target, *sources):
        return os.path.exists(target) and all(os.path.getmtime(s) < os.path.getmtime(target) for s in sources)
    try:
        inc = ['-I' + FF, '-I' + FF + '/compat/atomics/gcc', '-isystem', ROOT + '/sdk/switch_compat', '-isystem', DKP + '/libnx/include',
               '-isystem', DKP + '/portlibs/switch/include']
        open(tmp + '/stubs.c', 'w').write(STUBS)

        def one(src, name, more=()):
            out = '%s/%s.o' % (tmp, name)
            if not made(out, src):
                run(gcc, *FLAGS, *more, *inc, '-c', src, '-o', out)
            return out
        same = [one(FF + '/' + f, f.replace('/', '_')) for f in SAME] + [one(tmp + '/stubs.c', 'stubs'), one(HERE + '/xma_a64_side.c', 'side')]
        host = ['-O1', '-std=c++20', '-mfma', '-msse4.2', '-ffp-contract=off', '-fno-strict-aliasing', '-fwrapv', '-w', '-I' + HERE]
        pc = []
        for name, base, more in (('a', '0x200000000', ['-DRENUT_XMA_PLAIN']), ('b', '0x300000000', [])):
            elf, gen = '%s/%s.elf' % (tmp, name), '%s/gen_%s' % (tmp, name)
            objects = [one(FF + '/' + f, name + '_' + os.path.basename(f), more) for f in OURS] + same
            if not made(elf, *objects):
                run(gcc, '-nostartfiles', '-static', '-Wl,--gc-sections', '-march=armv8-a+crc+crypto', '-mtp=soft', '-Wl,--no-warn-mismatch',
                    '-Wl,-Ttext-segment=' + base, '-Wl,-e,0', '-Wl,-u,xa_open', '-Wl,-u,xa_decode', '-Wl,-u,xa_memory',
                    '-Wl,-u,xa_transform_open', '-Wl,-u,xa_transform', '-Wl,--defsym=__tls_start=0',
                    *objects, '-lm', '-lc', '-lgcc', '-o', elf)
            if not made(gen + '.o', elf, HERE + '/a64_on_pc.py', HERE + '/a64_on_pc.h'):
                said = run(sys.executable, HERE + '/a64_on_pc.py', elf, name.upper(), gen + '.cpp', '*')
                if 'unknown' in said:
                    print(said)
                run(clang, *host, '-c', gen + '.cpp', '-o', gen + '.o')
            pc.append(gen + '.o')
        exe = tmp + '/xma_a64_test.exe'
        run(clang, *host, '-static', HERE + '/xma_a64_test.cpp', *pc, '-o', exe)
        files = sorted(glob.glob(os.path.join(os.environ['XMA_FILES'], '*.xma')))[:80] if os.environ.get('XMA_FILES') else []
        return subprocess.run([exe, tmp + '/a.elf', tmp + '/b.elf', frames, (args + ['6'])[0], tmp + '/blocks.txt'] + files).returncode
    finally:
        if not work:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
