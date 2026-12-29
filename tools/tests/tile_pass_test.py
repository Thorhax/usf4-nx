#!/usr/bin/env python3
"""Port 1229: which draws of which passes get tiled caching (app/thirdparty/plume/plume_deko3d_tile_pass.h), and that every command of
plume's deko3d list that is not a draw ends it first.
  python tools/tests/tile_pass_test.py"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLUME = os.path.join(ROOT, 'app', 'thirdparty', 'plume')
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
bad = []


def check(name, ok, seen=''):
    print('%-84s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


SRC = r'''#include "plume_deko3d_tile_pass.h"
#include <cstdio>
using plume::Deko3DTilePass;
static int bad = 0;
static void check(const char *name, bool ok) { std::printf("%-84s %s\n", name, ok ? "ok" : "WRONG"); bad += !ok; }
int main() {
  Deko3DTilePass p;
  auto first = [&](int draws) { for (int i = 1; i <= draws; ++i) if (p.Draw()) return i; return 0; };
  p.StartList();
  p.StartPass(0, 1280, 720, true, 12);
  check("the key at 0: no draw", first(5000) == 0 && !p.on);
  p.StartPass(8, 1280, 720, true, 12);
  check("from the eighth draw on, once", first(8) == 8 && p.on && first(100) == 0);
  check("the tile's size written once a list", p.NewSize() && !p.NewSize());
  p.on = false;
  check("a barrier in the pass: on again at the next draw", first(1) == 1);
  int turns = 2;
  while (p.on) { p.on = false; turns += first(1); }
  check("four times a pass at most", turns == 4 && first(1000) == 0);
  p.StartPass(8, 1280, 720, true, 12);
  check("the next pass counts anew", first(7) == 0 && first(1) == 1);
  p.on = false;
  p.Refuse();
  check("refused: no more in this pass", first(100) == 0);
  p.StartPass(1, 1280, 720, false, 8);
  check("no depth: none", first(100) == 0);
  p.StartPass(1, 511, 720, true, 8);
  const bool narrow = first(100) == 0;
  p.StartPass(1, 1280, 319, true, 8);
  check("a small target: none", narrow && first(100) == 0);
  p.StartPass(1, 1024, 1024, true, 4);
  check("a shadow map from its first draw with the key at 1", first(1) == 1 && p.width == 128 && p.height == 128);
  bool fits = true;
  for (uint32_t bytes = 4; bytes <= 64; ++bytes) {
    uint32_t w, h;
    Deko3DTilePass::TileSize(bytes, w, h);
    fits = fits && w * h * bytes <= 65536 && !(w & (w - 1)) && !(h & (h - 1));
  }
  check("a tile's colour and depth fit in 64 KB, 4 to 64 bytes a pixel", fits);
  p.StartList();
  check("a new list: nothing on, the size not known", !p.on && !p.left && p.listWidth == 0);
  return bad;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    src, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
    open(src, 'w').write(SRC)
    subprocess.run([CLANG, '-std=c++20', '-O1', '-Wall', '-Wextra', '-static', '-I', PLUME, src, '-o', exe], check=True)
    r = subprocess.run([exe], capture_output=True, text=True)
    print(r.stdout, end='')
    if r.returncode:
        bad.append('the rule')

# The list's text: work that is not a draw comes after flushBarriers() or an emitBarrier() of its own function, both of which end the tiles.
text = open(os.path.join(PLUME, 'plume_deko3d_commands.cpp'), encoding='utf-8').read()
WORK = re.compile(r'\bdkCmdBuf(?:DispatchCompute|Copy\w+|BlitImage|ResolveImage|ResolveDepthValues|Clear(?:Color\w*|DepthStencil)|BindRenderTargets|'
                  r'FinishList|ReportCounter)\(|\b(?:bindTargets|bindTargetsAgain)\((?!const|\) \{)')
ENDS = re.compile(r'\b(?:flushBarriers|emitBarrier|beforeBufferCopy|endTiles|clearScissor|startCopy)\(')
parts = re.split(r'\n    (?=(?:\[\[[^\n]*?\]\] )?[A-Za-z][^;{}]*\)[^;{}]*\{\n)', text)
late = []
for part in parts:
    name = re.sub(r'^\[\[.*?\]\] ', '', part).split('(')[0].split()[-1]
    for m in WORK.finditer(part):
        line = part[part.rfind('\n', 0, m.start()) + 1:m.end()]
        if '//' in line.split(m.group(0))[0] or ENDS.search(part[:m.start()]):
            continue
        late.append((name, m.group(0)))
# the diagnostics' own reports around a draw (deko3d flushes the tiles after a report itself), and plume's self tests on buffers of their own
# (bindTargets, bindTargetsFirst and bindTargetsAgain: looked for where bindTargets is called)
KNOWN = {'bindTargets', 'bindTargetsAgain', 'bindTargetsFirst', 'censusReport', 'checkedBegin', 'drawIndexedOther', 'readbackSelfTest',
         'Deko3DProveOwnWords'}
left = [(n, w) for n, w in late if n.split('::')[-1] not in KNOWN]
check('no other command is recorded in tiles', not left, left)
header = open(os.path.join(PLUME, 'plume_deko3d.h'), encoding='utf-8').read()
fb = header[header.index('        void flushBarriers() {'):]
check('flushBarriers ends them, the draws\' form does not', 'tilePass.on' in fb[:fb.index('}')] and
      'flushTilesAndPending();' in fb[:fb.index('}')] and
      re.search(r'::flushTilesAndPending\(\) \{\n\s*if \(tilePass\.on\)\n\s*endTiles\(\);\n\s*flushBarriersRaw\(\);', text) and
      'endTiles' not in fb[fb.index('void flushBarriersForDraw() {'):].split('\n        }')[0] and text.count('flushBarriersForDraw();') == 2)
eb = text[text.index('::emitBarrier(DkBarrier mode'):][:200]
check('and so does a barrier in front of a draw', 'endTiles();' in eb)
print('tile_pass_test: %s' % ('WRONG: ' + ', '.join(bad) if bad else 'all ok'))
sys.exit(1 if bad else 0)
