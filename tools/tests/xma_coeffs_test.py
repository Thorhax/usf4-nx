#!/usr/bin/env python3
"""Port 1685 (host code round 2, 2026-12-27): the XMA decoder that reads its coefficients through a window of eight bytes (wmaprodec.c) decodes
as FFmpeg's own does. Builds xma_coeffs_test.cpp with the FFmpeg sources of this tree it needs, wmaprodec.c twice, and runs it.

    python tools/tests/xma_coeffs_test.py [ROUNDS [SEED]] [--work DIR]

XMA_FILES (the environment): a folder with XMA1 waves (a game's own), whose frames are then decoded too, whole and damaged; without it all frames
are random bits. --work: a folder that keeps the objects.
"""
import glob
import os
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FF = os.path.join(ROOT, 'sdk/thirdparty/FFmpeg')
CODEC = ('allcodecs avcodec avpacket bitstream bitstream_filters bsf codec_desc codec_par decode encode fft_float mathtables '
         'mdct_float null_bsf options parser parsers profiles pthread pthread_frame pthread_slice sinewin utils wma wma_common '
         'wma_freqs wmaprodec').split()
UTIL = ('avstring bprint buffer channel_layout cpu crc dict error eval fifo float_dsp frame hwcontext imgutils intmath log log2_tab '
        'mathematics mem opt parseutils pixdesc random_seed rational reverse samplefmt sha slicethread time utils '
        'video_enc_params').split()
if platform.machine().lower() in ('amd64', 'x86_64'):
    UTIL += ['x86/cpu', 'x86/fixed_dsp_init', 'x86/float_dsp_init', 'x86/imgutils_init']


def main():
    args = sys.argv[1:]
    work = None
    if '--work' in args:
        k = args.index('--work')
        work = args[k + 1]
        del args[k:k + 2]
    rounds, seed = (args + ['20', '1'][len(args):])[:2]
    clang = shutil.which('clang') or shutil.which('gcc')
    clangxx = shutil.which('clang++') or shutil.which('g++')
    if not clang or not clangxx:
        print('xma_coeffs_test: no host compiler on PATH: not run')
        return 0
    windows = os.name == 'nt'
    tmp = work or tempfile.mkdtemp(prefix='xma_coeffs_')
    try:
        lists = os.path.join(tmp, 'libavcodec')
        os.makedirs(lists, exist_ok=True)
        for name, text in (('codec_list.c', 'static const AVCodec* const codec_list[] = {&ff_xmaframes_decoder, NULL};\n'),
                           ('parser_list.c', 'static const AVCodecParser* const parser_list[] = {NULL};\n'),
                           ('bsf_list.c', 'static const AVBitStreamFilter* const bitstream_filters[] = {&ff_null_bsf, NULL};\n')):
            open(os.path.join(lists, name), 'w').write(text)
        open(os.path.join(tmp, 'crtversion.h'), 'w').write('#define _VC_CRT_MAJOR_VERSION 14\n')
        flags = ['-O2', '-ffp-contract=off', '-w', '-DHAVE_AV_CONFIG_H', '-D_USE_MATH_DEFINES', '-I' + tmp, '-I' + FF,
                 '-I' + os.path.join(FF, 'compat/atomics', 'win32' if windows else 'gcc')]

        def one(rel, name=None, more=()):
            obj = os.path.join(tmp, (name or rel).replace('/', '_') + '.o')
            src = os.path.join(FF, rel + '.c')
            if not os.path.exists(obj) or os.path.getmtime(obj) < os.path.getmtime(src):
                r = subprocess.run([clang] + flags + list(more) + ['-c', src, '-o', obj], capture_output=True, text=True)
                if r.returncode:
                    raise SystemExit('FFmpeg does not build: ' + (r.stdout + r.stderr)[-1500:])
            return obj

        made = [one('libavcodec/' + f) for f in CODEC] + [one('libavutil/' + f) for f in UTIL]
        text = open(os.path.join(FF, 'libavcodec/wmaprodec.c'), encoding='utf-8', errors='replace').read()
        if text.count('#if !defined(RENUT_XMA_PLAIN)') < 3:
            raise SystemExit('wmaprodec.c has lost its plain reader')
        # the same file with FFmpeg's reader, its public names changed
        names = [n for n in ('ff_wmapro_decoder', 'ff_xma1_decoder', 'ff_xma2_decoder', 'ff_xmaframes_decoder') if n in text]
        made.append(one('libavcodec/wmaprodec', 'plain', ['-DRENUT_XMA_PLAIN'] + ['-D%s=%s' % (n, 'plain' + n[2:]) for n in names]))
        exe = os.path.join(tmp, 'xma_coeffs_test.exe')
        r = subprocess.run([clangxx, '-std=c++20', '-O2', '-static', '-w', '-I' + FF, os.path.join(ROOT, 'tools/tests/xma_coeffs_test.cpp')] + made +
                           (['-lbcrypt'] if windows else ['-lpthread', '-lm']) + ['-o', exe], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit('xma_coeffs_test.cpp does not build: ' + (r.stdout + r.stderr)[-1500:])
        files = sorted(glob.glob(os.path.join(os.environ['XMA_FILES'], '*.xma')))[:80] if os.environ.get('XMA_FILES') else []
        return subprocess.run([exe, rounds, seed] + files).returncode
    finally:
        if not work:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
