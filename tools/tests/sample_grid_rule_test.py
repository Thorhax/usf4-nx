#!/usr/bin/env python3
"""Port 2020 (juiced2-nx, 2026-12-28; renut_sample_grid_checked): when a multisampled view's resolve reads the single-sampled
target over its samples (render/sample_grid_rule.h).

  - the rule, compiled: Blur's half-size scene (640x360 at 4x over 1280x720) and a height rounded up to a tile still read it; a
    1280x720 view at 2x over a 1280x720 target does not (it holds half the rows), nor one over a smaller, an empty one;
  - against a model of the EDRAM: random draws and clears of both, whole and in part: the rule names the target whose image holds what
    the last write left, wherever one of the two does;
  - the code: one function decides, and the resolve's signature, the hand-over and the resolve itself all ask that one.

    python tools/tests/sample_grid_rule_test.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
GPU = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu')
bad = 0


def check(what, ok):
    global bad
    print('  %s  %s' % ('ok  ' if ok else 'FAIL', what))
    bad += not ok


def text(*path):
    return open(os.path.join(GPU, *path), encoding='utf-8').read()


draw, surfaces = text('render', 'draw.cpp'), text('render', 'surfaces.cpp')
code = re.sub(r'//[^\n]*', '', draw)
check('draw.cpp asks for the grid in one place', code.count('SampleGridAliasLocked(') == 1)
source = draw[draw.index('HostSurface *SampleGridSourceLocked(const HostSurface *s, const HostTexture *d) {'):]
source = source[:source.index('\n}\n')]
check('and there with both rules', 'SampleGridAliasLocked(s)' in source and 'SampleGridIsNewer(' in source and
      's->clear_known && s->clear_generation == s->generation && s->clear_writes == s->writes && SampleGridCheckedOn()' in source)
part = draw[draw.index('static bool ResolveColourPartLocked(const ResolveCall &c) {'):]
part = part[:part.index('\n}\n')]
check('the resolve and its signature ask it', part.count('SampleGridSourceLocked(surface, dest)') == 2)
alias = surfaces[surfaces.index('HostSurface *SampleGridAliasLocked(const HostSurface *s) {'):]
alias = alias[:alias.index('\n}\n')]
check('the size is asked behind the key, of the size on the console',
      alias.index('SurfaceD3DSizeLocked(target, width, height);') < alias.index('SampleGridCheckedOn() && !SampleGridHoldsView(s->width, s->height, across, width, height)'))
check('the key is on', re.search(r'REXCVAR_DEFINE_BOOL\(renut_sample_grid_checked, true,', surfaces) is not None)

PROGRAM = r'''#include "renut_engine/gpu/render/sample_grid_rule.h"
#include <cstdio>
#include <random>
using namespace renut::gpu;
int main() {
  int bad = 0;
  auto want = [&](bool got, bool is, const char *what) { if (got != is) { ++bad; std::printf("%s; ", what); } };
  want(SampleGridHoldsView(640, 360, 2, 1280, 720), true, "Blur's half-size scene");
  want(SampleGridHoldsView(640, 368, 2, 1280, 720), true, "a height rounded up to a tile");
  want(SampleGridHoldsView(160, 90, 2, 320, 180), true, "GTA IV's luminance view");
  want(SampleGridHoldsView(1280, 360, 1, 1280, 720), true, "a 2x view of half the height");
  want(SampleGridHoldsView(1280, 720, 1, 1280, 720), false, "Juiced 2's scene at 2x over its menus");
  want(SampleGridHoldsView(1280, 720, 2, 1280, 720), false, "the same at 4x");
  want(SampleGridHoldsView(640, 360, 2, 1199, 720), false, "more than a tile short across");
  want(SampleGridHoldsView(640, 368, 2, 1280, 704), false, "two tiles short down");
  want(SampleGridHoldsView(640, 360, 2, 0, 0), false, "no target");
  want(SampleGridHoldsView(0xFFFFFFFFu, 0xFFFFFFFFu, 2, 0xFFFFFFFFu, 0xFFFFFFFFu), false, "no overflow");
  // The EDRAM in 8 pieces of the view: what each holds (a write's number), and what the two targets' images hold there. A draw goes to
  // every piece or to some, a clear of the view likewise; the grid's draws write every piece here (a draw in part leaves both short).
  // A clear of a part of the view since the grid's last draw: not asked for (the rule's comment).
  std::mt19937 rng(2020);
  for (int run = 0; run < 200000; ++run) {
    uint64_t seq = 0, edram[8] = {}, view[8] = {}, grid[8] = {}, grid_drawn = 0, view_drawn = 0, view_written = 0;
    bool holds_clear = false, in_part = false;
    for (int op = 0, n = 1 + rng() % 7; op < n; ++op) {
      const unsigned kind = rng() % 4;
      const unsigned pieces = kind == 0 || rng() % 2 ? 0xFF : rng() % 255 + 1;
      ++seq;
      for (int i = 0; i < 8; ++i) if (pieces >> i & 1) (kind == 0 ? grid : view)[i] = edram[i] = seq;
      if (kind == 0) { grid_drawn = seq; in_part = false; continue; }
      view_written = seq;
      if (kind == 1) { view_drawn = seq; holds_clear = false; } else { holds_clear = pieces == 0xFF; in_part |= !holds_clear; }
    }
    if (in_part && view_drawn < grid_drawn) continue;
    bool v = true, g = true;
    for (int i = 0; i < 8; ++i) { v &= view[i] == edram[i]; g &= grid[i] == edram[i]; }
    if (v == g) continue;  // neither holds it all, or nothing was written
    if (SampleGridIsNewer(grid_drawn, view_drawn, view_written, holds_clear) != g) { ++bad; if (bad < 4) std::printf("run %d; ", run); }
  }
  // the key off asks with holds_clear false: port 76's rule
  want(SampleGridIsNewer(5, 3, 7, false), true, "port 76"); want(SampleGridIsNewer(3, 5, 7, false), false, "port 76, the view drawn last");
  want(SampleGridIsNewer(5, 3, 7, true), false, "cleared since"); want(SampleGridIsNewer(8, 3, 7, true), true, "drawn after the clear");
  std::printf("%d wrong", bad);
}
'''
cxx = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
if not cxx:
    print('  skipped: no host compiler, the rule was not run')
else:
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 'g.cpp'), os.path.join(d, 'g.exe')
        open(src, 'w').write(PROGRAM)
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        p = subprocess.run([cxx, '-std=c++20', '-O2', '-Wall', '-Werror', '-I', os.path.join(ROOT, 'app', 'src'), '-o', exe, src], capture_output=True, text=True, env=env)
        check('the rule compiles', p.returncode == 0 or print(p.stderr[:1500]))
        if not p.returncode:
            got = subprocess.run([exe], capture_output=True, text=True, env=env).stdout
            check('the rule and the model: ' + got, got == '0 wrong')
print('sample_grid_rule_test: %s' % ('ok' if not bad else '%d FAILED' % bad))
sys.exit(bad != 0)
