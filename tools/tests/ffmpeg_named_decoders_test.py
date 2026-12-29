#!/usr/bin/env python3
"""Port 1497: FFmpeg without what only decoders we do not name would call (config_masseffect_wmv3.h, RENUT_NAMED_DECODERS_ONLY)
decodes to the same bytes as FFmpeg as it came: the library is built both ways and each decodes the same packets, sound and
broken ones (the concealment of errors runs macroblock code nothing else calls).
  python tools/tests/ffmpeg_named_decoders_test.py [movie.wmv ...]      (needs clang, ffmpeg and ffprobe; else it says "skipped")
MP3 and WMA v2 are made by ffmpeg; no encoder makes WMV3, so give movies of your own (their first 400 pictures are used)."""
import os, re, shutil, struct, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
THIRD = ROOT + '/sdk/thirdparty'; FF = THIRD + '/FFmpeg'
def tool(n):
    p = shutil.which(n)
    if not p and os.path.exists('C:/devkitPro/msys2/clang64/bin/%s.exe' % n): p = 'C:/devkitPro/msys2/clang64/bin/%s.exe' % n
    if not p: print('ffmpeg_named_decoders_test: skipped (no %s)' % n); sys.exit(0)
    return p
CC, CXX, AR = tool('clang'), tool('clang++'), tool('llvm-ar'); FFMPEG, FFPROBE = tool('ffmpeg'), tool('ffprobe')
CMAKE = open(THIRD + '/CMakeLists.txt', encoding='utf-8').read()

def sources():
    """The files the CMake lists name for libavutil and libavcodec on this PC."""
    s = []
    for m in re.finditer(r'(?:add_library|target_sources)\((libavutil|libavcodec)\s+(?:STATIC|PRIVATE)(.*?)\n\s*\)', CMAKE, re.S):
        before = CMAKE[:m.start()]; guard = re.findall(r'\n(if\([^\n]*\)|endif\(\))', before)
        g = guard[-1] if guard else ''
        if 'ARM64' in g: continue
        if 'WIN32' in g and os.name != 'nt': continue
        s += re.findall(r'\$\{FFMPEG_DIR\}/(\S+\.c)\b', m[2])
    return sorted(set(s))

def build(work, flag):
    out = '%s/%d' % (work, flag); os.makedirs(out + '/libavcodec', exist_ok=True)
    for n in ('codec_list.c', 'parser_list.c', 'bsf_list.c'): shutil.copy(THIRD + '/ffmpeg-overlay/' + n, out + '/libavcodec/' + n)
    open(out + '/crtversion.h', 'w').write('/* Visual C++ has this header, a MinGW clang does not; FFmpeg only reads a version from it. */\n')
    inc = ['-I' + out, '-I' + FF, '-I' + FF + ('/compat/atomics/win32' if os.name == 'nt' else '/compat/atomics/gcc')]; objs = []
    env = dict(os.environ, PATH=os.path.dirname(CC) + os.pathsep + os.environ['PATH'])
    for f in sources():
        o = out + '/' + f.replace('/', '_') + '.o'; objs.append(o)
        p = subprocess.run([CC, '-O2', '-w', '-std=gnu11', '-fno-strict-aliasing', '-DHAVE_AV_CONFIG_H', '-D_USE_MATH_DEFINES', '-DRENUT_NAMED_DECODERS_ONLY=%d' % flag] + inc + ['-c', FF + '/' + f, '-o', o], capture_output=True, text=True, env=env)
        if p.returncode: sys.exit('%s does not compile:\n%s' % (f, p.stderr[-1500:]))
    lib = out + '/ff.a'; subprocess.run([AR, 'rcs', lib] + objs, check=True)
    exe = out + '/t.exe'
    p = subprocess.run([CXX, '-O2', '-w', '-std=c++20'] + inc + [ROOT + '/tools/tests/ffmpeg_named_decoders_test.cpp', lib, '-o', exe] + (['-lbcrypt', '-static'] if os.name == 'nt' else ['-lm', '-lpthread']), capture_output=True, text=True, env=env)
    if p.returncode: sys.exit(p.stderr[-3000:])
    return exe

def packets(src, kind, dst, limit):
    """The packets of src's first video ('v') or sound ('a') stream, with what the decoder is told: see the .cpp's reader."""
    q = subprocess.run([FFPROBE, '-v', 'error', '-select_streams', kind + ':0', '-show_streams', '-show_data', src], capture_output=True, text=True).stdout
    g = lambda k, d='0': (re.search(r'^%s=(.*)$' % k, q, re.M) or [0, d])[1]
    name = g('codec_name'); ident = {'wmv3': IDS['WMV3'], 'mp3': IDS['MP3'], 'wmav2': IDS['WMAV2'], 'wmapro': IDS['WMAPRO']}.get(name)
    if ident is None: return False
    x = re.search(r'^extradata=\n(.*?)\n(?:\n|\w)', q, re.M | re.S); extra = b''
    if x:
        for l in x[1].splitlines():
            m = re.match(r'[0-9a-f]+: ((?:[0-9a-f]{2,4} ?)+)', l)
            if m: extra += bytes.fromhex(m[1].replace(' ', ''))
    num = lambda k: int(g(k)) if g(k).isdigit() else 0
    block = num('block_align')
    if not block and name.startswith('wma'): block = max([int(s) for s in re.findall(r'^\d+$', subprocess.run([FFPROBE, '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'packet=size', '-of', 'csv=p=0', src], capture_output=True, text=True).stdout.replace(',', ''), re.M)] or [0])
    sizes = [int(s) for s in re.findall(r'^(\d+)', subprocess.run([FFPROBE, '-v', 'error', '-select_streams', kind + ':0', '-show_entries', 'packet=size', '-read_intervals', '%+#' + str(limit), '-of', 'csv=p=0', src], capture_output=True, text=True).stdout, re.M)]
    raw = subprocess.run([FFMPEG, '-v', 'error', '-i', src, '-map', '0:%s:0' % kind, '-c', 'copy', '-frames:' + kind, str(len(sizes)), '-f', 'data', '-'], capture_output=True).stdout
    with open(dst, 'wb') as f:
        f.write(struct.pack('<8I', ident, num('width'), num('height'), num('channels'), num('sample_rate'), block, num('bit_rate'), len(extra)) + extra)
        n, at = 0, 0; body = b''
        for s in sizes:
            if at + s > len(raw): break
            body += struct.pack('<I', s) + raw[at:at + s]; at += s; n += 1
        f.write(struct.pack('<I', n) + body)
    return n > 0

def ids(work):
    c = work + '/ids.c'; open(c, 'w').write('#include <stdio.h>\n#include <libavcodec/codec_id.h>\nint main(void){printf("WMV3 %d MP3 %d WMAV2 %d WMAPRO %d",AV_CODEC_ID_WMV3,AV_CODEC_ID_MP3,AV_CODEC_ID_WMAV2,AV_CODEC_ID_WMAPRO);return 0;}\n')
    env = dict(os.environ, PATH=os.path.dirname(CC) + os.pathsep + os.environ['PATH'])
    subprocess.run([CC, '-w', '-I' + FF, c, '-o', work + '/ids.exe'], check=True, env=env)
    t = subprocess.run([work + '/ids.exe'], capture_output=True, text=True, env=env).stdout.split(); return {t[i]: int(t[i + 1]) for i in range(0, len(t), 2)}

with tempfile.TemporaryDirectory() as work:
    work = work.replace('\\', '/'); IDS = ids(work); exes = [build(work, 0), build(work, 1)]; files = []
    for name, args in (('mp3', ['-c:a', 'libmp3lame', '-b:a', '160k']), ('wma', ['-c:a', 'wmav2', '-b:a', '128k'])):
        for rate in (22050, 44100):
            src = '%s/%s%d.%s' % (work, name, rate, name)
            p = subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'anoisesrc=d=4:c=pink:r=%d:seed=7,tremolo=f=5' % rate, '-ac', '2'] + args + [src], capture_output=True, text=True)
            if p.returncode == 0: files.append((src, 'a', 100000))
    files += [(m, 'v', 400) for m in sys.argv[1:]]; bad = 0
    for src, kind, limit in files:
        d = work + '/p.bin'
        if not packets(src, kind, d, limit): print('no packets:', os.path.basename(src)); bad += 1; continue
        for per_mille in (0, 60, 500):
            r = [subprocess.run([e, d, str(per_mille)], capture_output=True, text=True) for e in exes]
            ok = r[0].returncode == r[1].returncode == 0 and r[0].stdout == r[1].stdout; bad += not ok
            print('%-16s broken %3d/1000: %s %s' % (os.path.basename(src), per_mille, 'same' if ok else 'DIFFERENT', r[1].stdout.strip()) + ('' if ok else ' | ' + r[0].stdout.strip() + ' codes %d %d' % (r[0].returncode, r[1].returncode)))
    print('ffmpeg_named_decoders_test:', 'FAILED' if bad else 'ok', '(no WMV3 movie given)' if not sys.argv[1:] else ''); sys.exit(bad != 0)
