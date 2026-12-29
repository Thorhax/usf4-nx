#!/usr/bin/env python3
"""Port 1929: a port that leaves FFmpeg's WMV3 decoder out (CMake RENUT_WMV3_DECODER=OFF, app/CMakeLists.txt) must hear of it if its code needs it.
Builds the real libavcodec/allcodecs.c with the real list and a stand-in for each decoder, as ON and as OFF has it: the list, the searches by id and by
name, the error line of a search in vain. Then compiles code that names the decoder: fine with ON, stopped with the switch's name with OFF.

    python tools/tests/wmv3_switch_test.py          (needs clang)
"""
import os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
THIRD = ROOT + '/sdk/thirdparty'
FF = THIRD + '/FFmpeg'
bad = 0


def check(ok, what):
    global bad
    print('ok  ' if ok else 'FAIL', what)
    bad += not ok


def read(p):
    return open(p, encoding='utf-8-sig', errors='replace').read().replace('\r\n', '\n')


def clang(*a):
    return subprocess.run(['clang', '-w', *a], capture_output=True, text=True, errors='replace')


app = read(ROOT + '/app/CMakeLists.txt')
block = re.search(r'option\(RENUT_WMV3_DECODER "[^"]*" (\w+)\)\nif\(NOT RENUT_WMV3_DECODER\)\n    add_compile_definitions\(RENUT_WITHOUT_WMV3\)\nendif\(\)\n', app)
check(block and block[1] == 'ON', 'the switch is ON unless a port says otherwise')
check(block and block.start() < app.index('include(generated/rexglue.cmake)'), 'it comes before the SDK, so it reaches FFmpeg and the port alike')
check('RENUT_WITHOUT_WMV3' in read(ROOT + '/sdk/src/audio/xma_decoder.cpp'), 'the log says at the start that the decoder is not there')

names = re.findall(r'&(ff_\w+_decoder)', read(THIRD + '/ffmpeg-overlay/codec_list.c'))
MAIN = r'''#include <stdio.h>
#include <stdarg.h>
#include "libavcodec/avcodec.h"
static int errors;
void av_log(void *c, int level, const char *f, ...) { if (level == AV_LOG_ERROR) { errors++; fputs(f, stderr); } }
int av_codec_is_encoder(const AVCodec *c) { return 0; }
int av_codec_is_decoder(const AVCodec *c) { return 1; }
int main(void) {
    void *at = NULL; const AVCodec *c;
    while ((c = av_codec_iterate(&at))) printf("%s ", c->name);
    printf("| %d %d", !!avcodec_find_decoder(AV_CODEC_ID_MP3), !!avcodec_find_decoder(AV_CODEC_ID_H264));
    printf(" %d %d | %d", !!avcodec_find_decoder_by_name("mp3float"), !!avcodec_find_decoder_by_name("h264"), errors);
    printf(" | %d", !!avcodec_find_decoder(AV_CODEC_ID_WMV3)); printf(" %d", !!avcodec_find_decoder_by_name("wmv3"));
    printf(" %d | %d\n", !!avcodec_find_encoder(AV_CODEC_ID_WMV3), errors);
    return 0;
}
'''
USES = {'the id': 'const AVCodec* f() { return avcodec_find_decoder(AV_CODEC_ID_WMV3); }',
        'a table of ids': 'AVCodecID ids[] = {AV_CODEC_ID_WMAV2, AV_CODEC_ID_WMV3};',
        'a comparison': 'bool f(AVCodecID id) { return id == AV_CODEC_ID_WMV3; }'}
with tempfile.TemporaryDirectory() as t:
    t = t.replace('\\', '/')
    os.mkdir(t + '/libavcodec')
    open(t + '/crtversion.h', 'w').write('/* Visual C++ has this header, a MinGW clang does not */\n')
    for f in ('codec_list.c', 'parser_list.c', 'bsf_list.c'):
        open(t + '/libavcodec/' + f, 'w').write(read(THIRD + '/ffmpeg-overlay/' + f))
    ids = {'mp3': 'MP3', 'mp3float': 'MP3', 'wmapro': 'WMAPRO', 'wmav2': 'WMAV2', 'xmaframes': 'XMAFRAMES', 'wmv3': 'WMV3'}
    open(t + '/d.c', 'w').write('#include "libavcodec/avcodec.h"\n' + ''.join(
        'AVCodec %s = { .name = "%s", .type = AVMEDIA_TYPE_AUDIO, .id = AV_CODEC_ID_%s };\n' % (n, n[3:-8], ids[n[3:-8]]) for n in names))
    open(t + '/m.c', 'w').write(MAIN)
    INC = ['-I' + t, '-I' + FF, '-I' + FF + '/compat/atomics/' + ('win32' if os.name == 'nt' else 'gcc')]
    for off in ([], ['-DRENUT_WITHOUT_WMV3']):
        p = clang('-O1', '-static', '-DHAVE_AV_CONFIG_H', '-D_USE_MATH_DEFINES', *off, *INC, t + '/m.c', t + '/d.c', FF + '/libavcodec/allcodecs.c', '-o', t + '/m.exe')
        if p.returncode:
            sys.exit('FAIL allcodecs.c does not build:\n' + p.stderr[:2500])
        r = subprocess.run([t + '/m.exe'], capture_output=True, text=True)
        listed, answers = r.stdout.strip().split(' | ', 1)
        if not off:
            full = listed.split()  # (the list has entries that config.h leaves out)
            check('wmv3' in full and len(full) > 3 and set(full) <= {n[3:-8] for n in names}, 'ON: ' + listed)
        else:
            check(listed.split() == [n for n in full if n != 'wmv3'], 'OFF: ' + listed)
        check(answers == ('1 0 1 0 | 0 | 0 0 0 | 2' if off else '1 0 1 0 | 0 | 1 1 0 | 0'), '    the searches: ' + answers)
        check(r.stderr.count('RENUT_WMV3_DECODER is OFF') == (2 if off else 0), '    a search in vain is an error line that names the switch' if off else '    no error line')
        for what, text in USES.items():
            open(t + '/u.cpp', 'w').write('extern "C" {\n#include <libavcodec/avcodec.h>\n}\n' + text + '\n')
            p = clang('-std=c++20', '-fsyntax-only', *off, '-I' + FF, t + '/u.cpp')
            check('set_RENUT_WMV3_DECODER_ON' in p.stderr if off else not p.returncode, '    %s: %s' % (what, 'the build stops with the switch\'s name' if off else 'compiles'))
        open(t + '/u.cpp', 'w').write('extern "C" {\n#include <libavcodec/avcodec.h>\n}\nconst AVCodec* f() { return avcodec_find_decoder(AV_CODEC_ID_MP3); }\n')
        check(not clang('-std=c++20', '-fsyntax-only', *off, '-I' + FF, t + '/u.cpp').returncode, '    code without WMV3 compiles')
print('wmv3_switch_test: %s' % ('%d wrong' % bad if bad else 'ok'))
sys.exit(bad != 0)
