#!/usr/bin/env python3
"""Port 1159: a frame capture's capture.pack. The writer's entry (render/draw.cpp, AppendToPack) is compiled from the source
and its pack unpacked by tools/capture_unpack.py; a pack cut short, a bad name and a file already there; the reader unpacks
by itself.
  python tools/tests/capture_unpack_test.py
"""
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import capture_unpack as cu  # noqa: E402

bad = []
tmp = tempfile.mkdtemp(prefix='capture_unpack_')
try:
    src = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/render/draw.cpp'), encoding='utf-8').read()
    fn = re.search(r'\nbool AppendToPack\(.*?\n}\n', src, re.S)
    msys = 'C:/devkitPro/msys2/clang64/bin'
    if os.path.isdir(msys):
        os.environ['PATH'] = msys + os.pathsep + os.environ['PATH']
    cxx = shutil.which('clang++') or shutil.which('g++')
    if not fn:
        bad.append('AppendToPack not found in draw.cpp')
    elif not cxx:
        print('no C++ compiler: the writer was not run')
    else:
        cpp, exe, cap = (os.path.join(tmp, n) for n in ('t.cpp', 't.exe', 'frame_01_0001s'))
        os.mkdir(cap)
        open(os.path.join(cap, 'capture.pack'), 'wb').write(b'an earlier run\'s')
        open(cpp, 'w').write('#include <algorithm>\n#include <cstdint>\n#include <cstdio>\n#include <filesystem>\n#include <string>\n'
                             '#include <vector>\nusing u8 = uint8_t;\n' + fn.group(0) +
                             'int main(int, char **v) { std::filesystem::path d = v[1]; std::vector<u8> big(70000, 7);\n'
                             '  return AppendToPack(d / "index.txt", (const u8 *)"abc", 3) && AppendToPack(d / "empty.bin", big.data(), 0) &&\n'
                             '         AppendToPack(d / "img_0001.bin.zst", big.data(), big.size()) ? 0 : 1; }\n')
        subprocess.run([cxx, '-std=c++20', '-O1'] + (['-static'] if os.name == 'nt' else []) + [cpp, '-o', exe], check=True)
        if subprocess.run([exe, cap]).returncode:
            bad.append('the writer said no')
        if cu.unpack(cap) != (3, None):
            bad.append('unpack: %r' % (cu.unpack(cap),))
        got = {n: open(os.path.join(cap, n), 'rb').read() for n in os.listdir(cap) if n != cu.PACK}
        if got != {'index.txt': b'abc', 'empty.bin': b'', 'img_0001.bin.zst': b'\x07' * 70000}:
            bad.append('the files differ: %r' % sorted(got))

    def entry(name, data):
        return b'BCP1' + struct.pack('<IQ', len(name), len(data)) + name + data

    def case(what, raw, want, message, files):
        d = tempfile.mkdtemp(dir=tmp)
        open(os.path.join(d, 'kept.txt'), 'w').write('mine')
        open(os.path.join(d, cu.PACK), 'wb').write(raw)
        n, problem = cu.unpack(d)
        there = sorted(f for f in os.listdir(d) if f != cu.PACK)
        if n != want or bool(problem) != message or there != sorted(files + ['kept.txt']):
            bad.append('%s: %r %r %r' % (what, n, problem, there))
        if open(os.path.join(d, 'kept.txt')).read() != 'mine':
            bad.append(what + ': a file already there was written over')
    case('whole', entry(b'a.txt', b'1') + entry(b'kept.txt', b'2'), 2, False, ['a.txt'])
    case('cut in the data', entry(b'a.txt', b'1') + entry(b'b.txt', b'12345')[:-2], 1, True, ['a.txt'])
    case('cut in the head', entry(b'a.txt', b'1') + b'BCP1\1', 1, True, ['a.txt'])
    case('a huge length', b'BCP1' + struct.pack('<IQ', 4, 1 << 62) + b'a.txt', 0, True, [])
    for name in (b'../x.txt', b'..\\x.txt', b'C:x.txt', b'..', b''):
        case('the name %r' % name, entry(name, b'1'), 0, True, [])
    if cu.unpack(tempfile.mkdtemp(dir=tmp)) != (0, None):
        bad.append('a folder without a pack')
    if 'capture_unpack.unpack(args.folder)' not in open(os.path.join(ROOT, 'tools/frame_capture_read.py'), encoding='utf-8').read():
        bad.append('frame_capture_read.py does not unpack')
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print('\n'.join(bad) if bad else 'capture_unpack_test: ok')
sys.exit(1 if bad else 0)
