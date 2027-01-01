#!/usr/bin/env python3
"""Port 1920: the constants kept as zstd frames unpack to what they were made from.
  - app/thirdparty/smaa/AreaTexPacked.h is AreaTex.h's table, app/src/game_menu_fonts_packed.h Dear ImGui's misc/fonts;
  - a host shader as tools/deko3d_host_shader.py stores it comes back, with the dictionary and in a build without zstd;
  - the program's own reader (packed_bytes_test.cpp, built here) agrees, and takes no damaged frame.
With a folder of made headers (host_shaders/*.deko3d.h, of either form) every shader there is packed and unpacked too.
Run: python tools/tests/packed_bytes_test.py [folder]
"""
import glob
import os
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
sys.path.insert(0, ROOT + '/tools')
import deko3d_host_shader as tool  # noqa: E402
import pack_bytes  # noqa: E402

fails = 0


def check(what, ok):
    global fails
    if not ok:
        fails += 1
        print('FAIL:', what)


if pack_bytes.pack(b'x') is None:
    print('packed_bytes_test: no zstd here (Python 3.14, the zstandard module or the program): not run')
    sys.exit(0)


def same(header, name, want):
    frame, size = pack_bytes.packed_array(ROOT + header, name)
    check(name, size == len(want) and pack_bytes.unpack(frame) == want)


with open(ROOT + '/app/thirdparty/smaa/AreaTex.h', encoding='utf-8') as f:
    same('/app/thirdparty/smaa/AreaTexPacked.h', 'areaTexPacked', pack_bytes.array_bytes(f.read(), 'areaTexBytes'))
for name, file in (('ProggyTiny', 'ProggyTiny'), ('Roboto', 'Roboto-Medium'), ('Karla', 'Karla-Regular'), ('Cousine', 'Cousine-Regular')):
    with open(ROOT + '/sdk/thirdparty/imgui/misc/fonts/%s.ttf' % file, 'rb') as f:
        same('/app/src/game_menu_fonts_packed.h', 'kMenuFont' + name, f.read())

dictionary = tool.dictionary()
check('the host shaders\' dictionary', dictionary is not None and len(dictionary) >= 8192)
with open(ROOT + '/app/src/renut_engine/gpu/shaders/host/lsfg_light_ps.deko3d.glsl', encoding='utf-8') as f:
    text = f.read().encode()
code = bytes((i * i >> 3) & 255 for i in range(1500))
plain = struct.pack('<IIII', tool.PLAIN, 4, len(text), len(code)) + text + code
packed = tool.packed_blob(plain)
check('a shader gets smaller', len(packed) < len(plain) and struct.unpack_from('<I', packed)[0] == tool.PACKED)


def header_of(blob, folder):
    path = os.path.join(folder, 'x.deko3d.h')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('static const uint8_t g_x_deko3d[] = {\n    ' + ' '.join('0x%02X,' % b for b in blob) + '\n};\n')
    return path


with tempfile.TemporaryDirectory() as tmp:
    check('read back from its header, packed', tool.plain_blob(header_of(packed, tmp)) == plain)
    check('read back from its header, plain', tool.plain_blob(header_of(plain, tmp)) == plain)
    keep, pack_bytes.pack = pack_bytes.pack, lambda *a: None
    check('no zstd: stored plain', tool.packed_blob(plain) == plain)
    pack_bytes.pack = keep

    count = before = after = 0
    for path in sorted(glob.glob(os.path.join(sys.argv[1], '*.deko3d.h'))) if len(sys.argv) > 1 else []:
        blob = tool.plain_blob(path)
        p = tool.packed_blob(blob)
        check(os.path.basename(path), tool.plain_blob(header_of(p, tmp)) == blob)
        count, before, after = count + 1, before + len(blob), after + len(p)
    if count:
        print('%d shaders: %d bytes, packed %d' % (count, before, after))

    clang = shutil.which('clang++')
    if clang:
        with open(tmp + '/packed_bytes_cases.h', 'w', encoding='utf-8', newline='\n') as f:
            for name, data in (('kPackedShader', packed), ('kPlainShader', plain)):
                f.write('static const unsigned char %s[] = {%s};\n' % (name, ','.join(map(str, data))))
        zstd = ROOT + '/app/thirdparty/reblue-XenosRecomp/thirdparty/zstd/lib'
        objects = []
        for c in sorted(glob.glob(zstd + '/common/*.c') + glob.glob(zstd + '/decompress/*.c')):
            objects.append(tmp + '/' + os.path.basename(c)[:-2] + '.o')
            r = subprocess.run([shutil.which('clang'), '-O1', '-DZSTD_DISABLE_ASM', '-c', c, '-o', objects[-1]], capture_output=True, text=True)
            check('zstd builds: ' + r.stderr[-400:], r.returncode == 0)
        exe = tmp + '/packed_bytes_test.exe'
        r = subprocess.run([clang, '-std=c++20', '-O1', '-static', '-I' + tmp, '-I' + ROOT, '-I' + ROOT + '/app/src', '-I' + zstd,
                            ROOT + '/tools/tests/packed_bytes_test.cpp', ROOT + '/app/src/renut_engine/packed_bytes.cpp', *objects, '-o', exe],
                           capture_output=True, text=True)
        check('the reader builds: ' + r.stderr[-2000:], r.returncode == 0)
        if r.returncode == 0:
            r = subprocess.run([exe], capture_output=True, text=True)
            check('the program\'s reader: ' + r.stdout, r.returncode == 0)
    else:
        print('(no clang++ on the PATH: the program\'s own reader was not built)')

print('packed_bytes_test:', 'FAILED %d' % fails if fails else 'ok')
sys.exit(fails != 0)
