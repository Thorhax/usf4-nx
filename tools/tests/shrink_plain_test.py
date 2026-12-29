#!/usr/bin/env python3
"""Port 1997 (renut_shrink_plain): a 3D image with more lines than the display takes no upscaler. The rule's own lines out of banjo_renut_tuning.cpp, compiled with
stand-ins, for both modes, every height of the menu, dynamic resolution on and off; and that its three users ask it.
  python tools/tests/shrink_plain_test.py"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

GPU = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app', 'src', 'renut_engine', 'gpu')
CLANG = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)


def read(*path):
    return open(os.path.join(GPU, *path), encoding='utf-8').read()


def main():
    tuning, fsr3, scale = read('banjo_renut_tuning.cpp'), read('render', 'fsr3.cpp'), read('render', 'ui_scale.cpp')
    a = tuning.index('bool ShrinksPlain(int32_t lines')
    rule = tuning[a:tuning.index('\n}\n', a) + 3]
    code = """#include <initializer_list>
#include <cstdint>
#include <cstdio>
static bool on, docked, dynamic[2]; static int32_t handheld_lines, docked_lines, docked_display;
#define REXCVAR_GET(x) x##_now
#define renut_shrink_plain_now on
namespace renut::gpu { bool DynamicModeOn(bool d) { return dynamic[d]; } }
bool ConsoleModeDocked() { return docked; }
int32_t RenderHeightDocked() { return docked_lines; }
int32_t RenderHeightHandheld() { return handheld_lines; }
int32_t DisplayHeightDocked() { return docked_display; }
""" + rule + """
int main() {
  int wrong = 0, yes = 0;
  for (int32_t h : {540, 576, 720, 900, 1080}) for (int32_t d : {720, 900, 1080}) for (int32_t s : {720, 1080}) for (int m = 0; m < 16; m++) {
    handheld_lines = h; docked_lines = d; docked_display = s; on = m & 1; docked = m & 2; dynamic[0] = m & 4; dynamic[1] = m & 8;
    const bool want = on && !(docked ? dynamic[1] : dynamic[0]) && (docked ? d > s : h > 720);
    wrong += PictureShrinksPlain() != want; yes += want;
  }
  std::printf("%d yes, %d wrong\\n", yes, wrong);
  return wrong || !yes;
}
"""
    ok = []

    def check(name, good, seen=''):
        print('%-90s %s %s' % (name, 'ok' if good else 'WRONG', seen))
        ok.append(bool(good))

    with tempfile.TemporaryDirectory() as tmp:
        cpp, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
        open(cpp, 'w', encoding='utf-8').write(code)
        env = dict(os.environ, PATH=os.path.dirname(CLANG) + os.pathsep + os.environ['PATH'])
        r = subprocess.run([CLANG, '-std=c++20', '-static', cpp, '-o', exe], capture_output=True, text=True, env=env)
        r = subprocess.run([exe], capture_output=True, text=True) if not r.returncode else r
        check('the rule in every mode', r.returncode == 0, (r.stdout + r.stderr).strip()[:600])
    check('FSR 3.1 is not chosen then (so MSAA holds)', re.search(r'bool Fsr3Chosen\(\) \{[^}]*UpscaleFilter\(\) == 7 && IsDeko3D\(\) && !banjo::renut_gpu::PictureShrinksPlain\(\)', fsr3))
    level = tuning[tuning.index('uint32_t MsaaLevel() {'):]
    check('MSAA asks whether FSR 3.1 is chosen', 'renut::gpu::Fsr3Chosen() && REXCVAR_GET(renut_fsr3_msaa_off)' in level[:level.index('\n}\n')])
    a = scale.index('filter_key = Fsr3Fallback();')
    b = scale.index('uint32_t filter = fxaa ?')
    check('the pass takes the linear form, behind the fallback', re.search(r'\(filter_key == 2 \|\| filter_key >= 5\) &&\s*banjo::renut_gpu::ShrinksPlain\(', scale[a:b]))
    print('shrink_plain_test: %s' % ('all ok' if all(ok) else 'WRONG'))
    return 0 if all(ok) else 1


if __name__ == '__main__':
    sys.exit(main())
