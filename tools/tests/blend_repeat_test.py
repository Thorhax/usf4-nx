"""Port 1645 (speed round, 2026-12-27): BlendRepeated of d3d_native_setters.h (taken out of the header, compiled as it stands) against the
steps N&B's code makes of a blend state without separate alpha, for every low half and a few upper ones.

    python tools/tests/blend_repeat_test.py
"""
import os, re, subprocess, sys, tempfile

here = os.path.dirname(os.path.abspath(__file__))
source = open(os.path.join(here, '../../app/src/renut_engine/gpu/d3d/d3d_native_setters.h'), encoding='utf-8').read()
found = re.search(r'^constexpr u32 BlendRepeated\(u32 blend\) \{.*?^\}', source, re.M | re.S)
if not found:
    sys.exit('BlendRepeated is not in d3d_native_setters.h any more')
program = '''#include <cstdint>
#include <cstdio>
#include <initializer_list>
using u32 = uint32_t;
''' + found[0] + '''
u32 Steps(u32 blend) {
  u32 alpha = (blend & 0x1010) | ((blend & 0xFFFF) << 4);
  alpha = (alpha << 12) & 0xFFFF0000u;
  alpha &= ~0x00100000u;
  alpha &= ~0x10000000u;
  return alpha | (blend & 0xFFFF);
}
int main() {
  u32 bad = 0, count = 0;
  for (u32 high : {0u, 0xFFFF0000u, 0x00010000u, 0x10100000u, 0x5A3C0000u})
    for (u32 low = 0; low < 0x10000; ++low, ++count)
      bad += BlendRepeated(high | low) != Steps(high | low);
  std::printf("blend_repeat_test: %u blend states, %u differ\\n", count, bad);
  return bad != 0;
}
'''
with tempfile.TemporaryDirectory() as folder:
    file, binary = os.path.join(folder, 't.cpp'), os.path.join(folder, 't.exe')
    open(file, 'w').write(program)
    subprocess.run(['clang++', '-std=c++20', '-O1', file, '-o', binary], check=True)
    sys.exit(subprocess.run([binary]).returncode)
