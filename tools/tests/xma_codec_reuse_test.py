#!/usr/bin/env python3
"""Ports 1216-1218 (fh1-nx, KazekiKitten, 2026-12-26): XMA's decoders made on demand, flushed for the next sound, and called
without FFmpeg's packet queue. Builds xma_codec_reuse_test.cpp with the FFmpeg sources of this tree it needs (the xmaframes
decoder alone in the codec list; half a minute) and runs it, then checks XmaContext's text.

    python tools/tests/xma_codec_reuse_test.py [--text]      --text: no build
"""
import concurrent.futures
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FF = os.path.join(ROOT, 'sdk/thirdparty/FFmpeg')
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8', errors='replace').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)


def body(text, head):
    at = text.find(head)
    return text[at:text.find('\n}\n', at)] if at >= 0 else ''


CODEC = ('allcodecs avcodec avpacket bitstream bitstream_filters bsf codec_desc codec_par decode encode fft_float mathtables '
         'mdct_float null_bsf options parser parsers profiles pthread pthread_frame pthread_slice sinewin utils wma wma_common '
         'wma_freqs wmaprodec').split()
UTIL = ('avstring bprint buffer channel_layout cpu crc dict error eval fifo float_dsp frame hwcontext imgutils intmath log log2_tab '
        'mathematics mem opt parseutils pixdesc random_seed rational reverse samplefmt sha slicethread time utils '
        'video_enc_params').split()
if platform.machine().lower() in ('amd64', 'x86_64'):
    UTIL += ['x86/cpu', 'x86/fixed_dsp_init', 'x86/float_dsp_init', 'x86/imgutils_init']


def build_and_run():
    clang = shutil.which('clang') or shutil.which('gcc')
    clangxx = shutil.which('clang++') or shutil.which('g++')
    if not clang or not clangxx:
        print('  (no host compiler on PATH: the decoder itself not tested)')
        return
    windows = os.name == 'nt'
    with tempfile.TemporaryDirectory() as tmp:
        lists = os.path.join(tmp, 'libavcodec')
        os.makedirs(lists)
        # In place of sdk/thirdparty/ffmpeg-overlay's: this one decoder, no parser.
        for name, text in (('codec_list.c', 'static const AVCodec* const codec_list[] = {&ff_xmaframes_decoder, NULL};\n'),
                           ('parser_list.c', 'static const AVCodecParser* const parser_list[] = {NULL};\n'),
                           ('bsf_list.c', 'static const AVBitStreamFilter* const bitstream_filters[] = {&ff_null_bsf, NULL};\n')):
            open(os.path.join(lists, name), 'w').write(text)
        open(os.path.join(tmp, 'crtversion.h'), 'w').write('#define _VC_CRT_MAJOR_VERSION 14\n')  # (MSVC's; not in MinGW)
        flags = ['-O2', '-ffp-contract=off', '-w', '-DHAVE_AV_CONFIG_H', '-D_USE_MATH_DEFINES', '-I' + tmp, '-I' + FF,
                 '-I' + os.path.join(FF, 'compat/atomics', 'win32' if windows else 'gcc')]

        def one(rel):
            obj = os.path.join(tmp, rel.replace('/', '_') + '.o')
            r = subprocess.run([clang] + flags + ['-c', os.path.join(FF, rel + '.c'), '-o', obj], capture_output=True, text=True)
            return obj, (r.stdout + r.stderr)[-500:] if r.returncode else ''

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(2, (os.cpu_count() or 4) - 2)) as pool:
            made = list(pool.map(one, ['libavcodec/' + f for f in CODEC] + ['libavutil/' + f for f in UTIL]))
        errors = [e for _, e in made if e]
        check(not errors, 'FFmpeg does not build: ' + '\n'.join(errors[:3]))
        if errors:
            return
        exe = os.path.join(tmp, 'xma_codec_reuse_test.exe')
        r = subprocess.run([clangxx, '-std=c++20', '-O2', '-static', '-w', '-I' + os.path.join(ROOT, 'sdk/include'), '-I' + FF,
                            os.path.join(ROOT, 'tools/tests/xma_codec_reuse_test.cpp')] + [o for o, _ in made] +
                           (['-lbcrypt'] if windows else ['-lpthread', '-lm']) + ['-o', exe], capture_output=True, text=True)
        check(r.returncode == 0, 'xma_codec_reuse_test.cpp does not build: ' + (r.stdout + r.stderr)[-1500:])
        if r.returncode == 0:
            r = subprocess.run([exe], capture_output=True, text=True, timeout=120)
            print('  ' + (r.stdout + r.stderr).strip()[-900:].replace('\n', '\n  '))
            check(r.returncode == 0 and ': PASS' in r.stdout, 'xma_codec_reuse_test failed (exit code %d)' % r.returncode)


if '--text' not in sys.argv:
    build_and_run()

xma = read('sdk/src/audio/xma_context.cpp')
pro = read('sdk/thirdparty/FFmpeg/libavcodec/wmaprodec.c')
# Port 1216: no decoder and no large packet buffer at Setup; the decoder goes with the game's release.
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_xma_state_on_demand, true, "Renut"', xma), 'renut_xma_state_on_demand: on')
setup = body(xma, 'int XmaContext::Setup(')
check(re.search(r'if \(!on_demand\) \{\s*av_context_ = avcodec_alloc_context3\(av_codec_\);', setup), 'no decoder at Setup')
check('av_buffer_alloc(on_demand ? AV_INPUT_BUFFER_PADDING_SIZE : 128 * 1024)' in setup, 'a packet buffer of 64 bytes')
release = body(xma, 'void XmaContext::Release() {')
check(release.find('ResetDecoderState();') < release.find('CodecPool().Park(av_context_);') < release.find('codec_stale_ = true;'),
      'a released context gives its decoder back and has a stale one')
check(xma.count('avcodec_alloc_context3(') == 3, 'the decoders are made in Setup (off), OpenCodec and the chain check alone')
# Port 1217: OpenCodec looks for an open one first; every way to a decode goes through it.
check(re.search(r'REXCVAR_DEFINE_INT32\(renut_xma_codec_pool, 8, "Renut"', xma), 'renut_xma_codec_pool: 8')
open_codec = body(xma, 'bool XmaContext::OpenCodec() {')
check('if (!codec_stale_ && av_context_) return true;' in open_codec, 'a context without a decoder opens one')
check(0 < open_codec.find('CodecPool().Reuse(av_context_, av_codec_, codec_rate_, codec_channels_)') <
      open_codec.find('avcodec_alloc_context3'), 'reuse before a new one')
frame = body(xma, 'bool XmaContext::DecodeFrame(')
check(frame.count('DecodeSamples(av_context_,') == 2 and frame.count('OpenCodec()') == 2 and 'DecodePacket(' not in frame,
      'both decodes of the context\'s own decoder open it first')
check('.flush          = xmaframes_flush,' in pro, 'the decoder has its flush')
# Port 1218: the direct way, and the old one behind the key.
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_xma_direct_decode, true, "Renut"', xma), 'renut_xma_direct_decode: on')
samples = body(xma, 'bool XmaContext::DecodeSamples(')
check('if (!direct || !av_context->codec' in samples and 'DecodePacket(av_context, av_packet_, av_frame)' in samples,
      'false: FFmpeg\'s queue')
check(re.search(r'if \(frame\.buf\[0\]\) \[\[unlikely\]\] \{[^}]*av_frame_unref\(&frame\);\s*\}', samples), 'nothing of FFmpeg\'s is left behind')
check(re.search(r'if \(frame->data\[0\]\)\s*av_frame_unref\(frame\);', pro), 'memory that does not fit is let go of')

if FAILS:
    print('FAIL:')
    for f in FAILS:
        print('  - ' + f)
    sys.exit(1)
print('xma_codec_reuse_test: OK')
