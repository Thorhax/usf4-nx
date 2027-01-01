"""Port 464 (2026-12-01): checks the code generator's vpkd3d128 when the destination is the source register (types 3-5
write the destination a halfword at a time while still reading the source; sdk/src/codegen/builders/vector.cpp).

Takes the first `vpkd3d128 vN,vN,5,...` (float16_4) block from a code generator output folder, compiles it in a small
harness with the four floats -1.5, 2.0, -0.25 and 100.0 (exact float16 values) and checks the packed halves. Before port
464 the first element's sign was read back from the word just written: -1.5 came out as +1.5 (0x3E00, not 0xBE00).

  python tools/tests/vpkd3d_alias_test.py <generated folder> [--expect-fail]
  (Beautiful Katamari has four such sites: `vpkd3d128 v0,v0,5,2,2` in sub_82504360, sub_825043D0, sub_8250CED8 and
  sub_8250CF80. REX_VPKD3D_ALIAS_COPY=0 at code generation gives the old form, which this test fails.)
"""
import glob
import os
import re
import subprocess
import sys
import tempfile

CLANG = os.environ.get('CLANGXX', r'C:\devkitPro\msys2\clang64\bin\clang++.exe')
SITE = re.compile(r'^\s*// vpkd3d128 v(\d+),v\1,5,(\d),(\d)\s*$', re.M)

HARNESS = r'''
#include <cstdint>
#include <cstdio>
#include <cstring>
union PPCVRegister { float f32[4]; uint32_t u32[4]; uint16_t u16[8]; uint8_t u8[16]; };
union PPCRegister { uint64_t u64; uint32_t u32; float f32; uint16_t u16; uint8_t u8; };
struct Fpscr { void enableFlushMode() {} void disableFlushMode() {} };
struct Context { PPCVRegister v[128]; Fpscr fpscr; };
int main() {
  Context c{};
  PPCRegister temp{};
  PPCVRegister vTemp{};
  // guest element i at host index 3 - i
  const float in[4] = {-1.5f, 2.0f, -0.25f, 100.0f};
  for (int i = 0; i < 4; ++i) c.v[REG].f32[3 - i] = in[i];
  struct { PPCVRegister &vREG; Fpscr &fpscr; } ctx{c.v[REG], c.fpscr};
BLOCK
  const uint16_t want[4] = {0xBE00, 0x4000, 0xB400, 0x5640};
  int bad = 0;
  for (int i = 0; i < 4; ++i) {
    // float16_4: guest element i goes to half (2 * SHIFT + 3 - i) (shift 2: u16[7] down to u16[4])
    const int at = 2 * SHIFT + 3 - i;
    if (at < 0 || at > 7) break;
    const uint16_t got = c.v[REG].u16[at];
    std::printf("element %d -> u16[%d] = 0x%04X (want 0x%04X)%s\n", i, at, got, want[i], got == want[i] ? "" : "  WRONG");
    bad += got != want[i];
  }
  return bad ? 1 : 0;
}
'''


def main():
    folder = sys.argv[1]
    expect_fail = '--expect-fail' in sys.argv
    for path in sorted(glob.glob(os.path.join(folder, '*.cpp'))):
        text = open(path, encoding='utf-8', errors='replace').read()
        m = SITE.search(text)
        if not m:
            continue
        reg, shift = m.group(1), int(m.group(3))
        rest = text[m.end():]
        end = re.search(r'^\s*// (?!vpkd3d128)\S', rest, re.M)
        block = rest[:end.start()] if end else rest
        src = (HARNESS.replace('BLOCK', block).replace('vREG', f'v{reg}').replace('REG', reg)
               .replace('SHIFT', str(shift)))
        with tempfile.TemporaryDirectory() as t:
            cpp, exe = os.path.join(t, 'site.cpp'), os.path.join(t, 'site.exe')
            open(cpp, 'w').write(src)
            r = subprocess.run([CLANG, '-O1', '-std=c++20', '-w', cpp, '-o', exe], capture_output=True, text=True)
            if r.returncode:
                sys.exit('vpkd3d_alias_test: the harness did not compile:\n' + r.stderr[:2000])
            run = subprocess.run([exe], capture_output=True, text=True)
        print(f'{os.path.basename(path)}: vpkd3d128 v{reg},v{reg},5,{m.group(2)},{shift}')
        print(run.stdout.rstrip())
        ok = run.returncode == 0
        print('vpkd3d_alias_test:', 'PASS' if ok else 'FAIL', '(expected to fail)' if expect_fail else '')
        return 0 if ok != expect_fail else 1
    sys.exit('vpkd3d_alias_test: no aliased vpkd3d128 float16_4 site in ' + folder)


if __name__ == '__main__':
    sys.exit(main())
