#!/usr/bin/env python3
"""Port 166's sample mask (banjo_deko3d_sample_mask) and the targets it is for: plume's own functions (plume_deko3d_commands.cpp: Deko3DSetSampleMask,
Deko3DCommandList::sampleMaskFor, the lines of begin() and setFramebuffer) compiled against a stand-in for deko3d that keeps the mask as the GPU does,
from one list to the next. Random lists: a draw into targets of several samples has the application's last mask, a draw into targets of one sample
(8x MSAA's drawn resolve, the composite's passes) writes every sample, whatever the draw before it had. And no word is recorded while no
mask leaves a sample out.
  python tools/tests/sample_mask_targets_test.py"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLUME = os.path.join(ROOT, 'app', 'thirdparty', 'plume')
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
text = open(os.path.join(PLUME, 'plume_deko3d_commands.cpp'), encoding='utf-8').read().replace('\r\n', '\n')


def cut(first, last, what=text):
    at = what.find(first)
    if at < 0:
        sys.exit('WRONG: not in plume_deko3d_commands.cpp: ' + first.strip())
    return what[at:what.index(last, at) + len(last)]


begin = cut('    void Deko3DCommandList::begin() {', '\n    }\n')
bind = cut('    void Deko3DCommandList::setFramebuffer(const RenderFramebuffer *fb) {', '\n    }\n')
asks = re.search(r'\n( +if \(sampleMaskAsked != 0xFFFFu\)[^\n]*\n[^\n]*\n)', bind)
if not asks or bind.index(asks.group(1)) > bind.index('boundTargetsSerial'):
    sys.exit('WRONG: setFramebuffer asks for the mask of the targets it binds, before it leaves for the same targets')
lists = re.search(r'\n( +if \(relaxed\(g_sampleMaskUsed\)\).*?\n        }\n)', begin, re.S)
reset = ''.join(re.findall(r'\n( +sampleMask(?:Set|Asked) = [^\n]*)', begin))
CODE = r"""
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <random>
struct Gpu { uint32_t mask = 0xFFFF, words = 0; } gpu;  // a queue keeps its state between lists
using DkCmdBuf = Gpu *;
static void dkCmdBufSetSampleMask(DkCmdBuf g, uint32_t mask) { g->mask = mask; g->words++; }
template <class T> T relaxed(const std::atomic<T> &a) { return a.load(std::memory_order_relaxed); }
struct RenderFramebuffer {};
struct Deko3DFramebuffer : RenderFramebuffer { bool multisampled = false; };
struct RenderCommandList {};
struct Deko3DCommandList : RenderCommandList {
  DkCmdBuf cmd = &gpu;
  const Deko3DFramebuffer *framebuffer = nullptr;
  uint32_t sampleMaskSet = 0xFFFFFFFFu;
  uint16_t sampleMaskAsked = 0xFFFFu;
  void sampleMaskFor(const Deko3DFramebuffer *f);
  void begin();
  void setFramebuffer(const Deko3DFramebuffer *f) {
    framebuffer = f;
@ASKS@
  }
};
@USED@
@FOR@
@SET@
void Deko3DCommandList::begin() {
@RESET@
  framebuffer = nullptr;
@LISTS@
}
int main() {
  std::mt19937 rng(166);
  Deko3DFramebuffer one, many;
  many.multisampled = true;
  uint64_t draws = 0, wrong = 0, masked = 0;
  for (int run = 0; run < 2; ++run)  // the first run's masks are all whole ones
    for (int l = 0; l < 4000; ++l) {
      Deko3DCommandList list;
      list.begin();
      uint32_t asked = 0xFFFF;
      for (int n = int(rng() % 40); n; --n)
        switch (rng() % 5) {
        case 0: list.setFramebuffer(&one); break;
        case 1: list.setFramebuffer(&many); break;
        case 2:
          asked = run ? rng() % 4 ? rng() & 0xFF : 0xFFFF : 0xFFFF;
          Deko3DSetSampleMask(&list, rng() & 1 ? asked | 0xFFFF0000u : asked);
          break;
        default:
          if (!list.framebuffer)
            break;
          ++draws;
          masked += asked != 0xFFFF;
          wrong += gpu.mask != (list.framebuffer->multisampled ? asked : 0xFFFFu);
        }
      if (!run && gpu.mask != 0xFFFF)
        ++wrong;
    }
  std::printf("%llu draws, %llu behind a mask, %llu wrong\n", (unsigned long long)draws, (unsigned long long)masked, (unsigned long long)wrong);
  return wrong || !masked ? 1 : 0;
}
"""
code = (CODE.replace('@ASKS@', asks.group(1)).replace('@RESET@', reset).replace('@LISTS@', lists.group(1) if lists else '')
        .replace('@USED@', cut('    static std::atomic<bool> g_sampleMaskUsed', '\n'))
        .replace('@FOR@', cut('void Deko3DCommandList::sampleMaskFor(', '\n    }\n'))
        .replace('@SET@', cut('    void Deko3DSetSampleMask(RenderCommandList *commandList, uint32_t mask) {', '\n    }\n')))
with tempfile.TemporaryDirectory() as d:
    with open(os.path.join(d, 't.cpp'), 'w') as f:
        f.write(code)
    exe = os.path.join(d, 't.exe')
    subprocess.run([CLANG, '-std=c++20', '-O1', '-static', os.path.join(d, 't.cpp'), '-o', exe], check=True)
    p = subprocess.run([exe], stdout=subprocess.PIPE, text=True)
    print(p.stdout, end='')
    if p.returncode:
        sys.exit('WRONG: a draw had another mask than its targets ask for')
print('ok: targets of one sample are written whole, the others under the application\'s mask')
