#!/usr/bin/env python3
"""Port 1659 (host code round 2, 2026-12-27): plume's Deko3DBindDrawLayout leaves a command list as the nine calls it stands for did.

plume's own text of both is compiled with stand-ins for the kernel's words: two lists get the same random mix of the renderer's passes (their own
layout and sets, other uniform buffers, sets with buffers, a list's start), one binds the draws' layout by nine calls and the other by one. After
every step the whole of what the lists hold and the words they wrote must be equal. A form without the sampler table, and one that forgets a
changed uniform buffer, must be found. Also: the stage takes the shared constants' address from the command, as from slot 2's own.
"""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app')
PLUME = os.path.join(ROOT, 'thirdparty', 'plume')

MAIN = r'''
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
using DkGpuAddr = uint64_t;
struct DkBufExtents { DkGpuAddr addr; uint32_t size; };
struct RenderCommandList {}; struct RenderPipelineLayout {}; struct RenderDescriptorSet {};
struct Deko3DDescriptorSet : RenderDescriptorSet {
  DkGpuAddr imageAddr = 0, samplerAddr = 0; uint32_t imageCount = 0, samplerCount = 0; std::vector<DkBufExtents> buffers;
};
struct Deko3DPipelineLayout : RenderPipelineLayout {
  struct SetBuffer { uint32_t descriptor; uint8_t slot; bool constant, dynamic; };
  struct Set { std::vector<SetBuffer> buffers; };
  std::vector<Set> sets;
};
@SLOTS@
struct Deko3DCommandList : RenderCommandList {
  static constexpr uint32_t kDrawNews = 7;
  std::vector<uint64_t> words; std::vector<uint64_t> *cmd = &words;
  DkGpuAddr boundImageSet = 0, boundSamplerSet = 0; uint32_t boundImageCount = 0, boundSamplerCount = 0, drawNews = 0;
  const Deko3DDescriptorSet *boundImageSetObj = nullptr; const Deko3DPipelineLayout *graphicsLayout = nullptr;
  Deko3DSlots graphicsUbo, graphicsSsbo; bool graphicsBuffersDirty = false;
  void setGraphicsPipelineLayout(const RenderPipelineLayout *pipelineLayout);
  void setGraphicsDescriptorSet(RenderDescriptorSet *descriptorSet, uint32_t setIndex);
  void Start() { std::vector<uint64_t> w; w.swap(words); *this = Deko3DCommandList(); words.swap(w); cmd = &words; words.push_back(0x57A27); }
};
static uint32_t g_room = 0;
static uint32_t *ownRoom(Deko3DCommandList *, uint32_t) { static uint32_t w[16]; return ++g_room % 5 ? w : nullptr; }
namespace words {
struct Said { uint64_t kind, addr, count; };
static Said BindDescriptors(uint32_t *, uint32_t method, DkGpuAddr a, uint32_t n) { return {method, a, n}; }
static void Done(std::vector<uint64_t> *cmd, Said s) { cmd->insert(cmd->end(), {s.kind, s.addr, s.count}); }
}
static void dkCmdBufBindImageDescriptorSet(std::vector<uint64_t> *cmd, DkGpuAddr a, uint32_t n) { words::Done(cmd, {0x55D, a, n}); }
static void dkCmdBufBindSamplerDescriptorSet(std::vector<uint64_t> *cmd, DkGpuAddr a, uint32_t n) { words::Done(cmd, {0x557, a, n}); }
@STRUCT@
@PLUME@
static void Nine(Deko3DCommandList &l, const Deko3DDrawLayout &b) {
  l.setGraphicsPipelineLayout(b.layout);
  for (uint32_t i = 0; i < 5; ++i) l.setGraphicsDescriptorSet(i == 3 ? b.samplers : b.textures, i);
  if (!b.constants) return;
  Deko3DBindUniform(&l, 0, b.constants, b.floatSize);
  Deko3DBindUniform(&l, 1, b.constants + b.floatStride, b.floatSize);
  Deko3DBindUniform(&l, 2, b.constants + b.sharedOffset, b.sharedSize);
}
static bool Same(const Deko3DCommandList &a, const Deko3DCommandList &b) {
  const auto slots = [](const Deko3DSlots &x, const Deko3DSlots &y) {
    for (int i = 0; i < 16; ++i) if (x.at[i].addr != y.at[i].addr || x.at[i].size != y.at[i].size) return false;
    return x.valid == y.valid && x.bound == y.bound;
  };
  return a.words == b.words && a.boundImageSet == b.boundImageSet && a.boundSamplerSet == b.boundSamplerSet && a.boundImageCount == b.boundImageCount &&
         a.boundSamplerCount == b.boundSamplerCount && a.drawNews == b.drawNews && a.boundImageSetObj == b.boundImageSetObj &&
         a.graphicsLayout == b.graphicsLayout && a.graphicsBuffersDirty == b.graphicsBuffersDirty && slots(a.graphicsUbo, b.graphicsUbo) &&
         slots(a.graphicsSsbo, b.graphicsSsbo);
}
int main() {
  Deko3DDescriptorSet sets[6];  // 0: the image table, 1: the samplers, 2: other images, 3: other samplers, 4 and 5: with buffers
  sets[0].imageAddr = 0x1000; sets[0].imageCount = 4096; sets[1].samplerAddr = 0x2000; sets[1].samplerCount = 512;
  sets[2].imageAddr = 0x3000; sets[2].imageCount = 8; sets[3].samplerAddr = 0x4000; sets[3].samplerCount = 4;
  sets[4].buffers = {{0x5000, 256}, {0x5100, 128}}; sets[4].imageAddr = 0x6000; sets[4].imageCount = 2; sets[5].buffers = {{0x7000, 64}};
  Deko3DPipelineLayout draws, utility, odd;
  draws.sets.resize(5); utility.sets.resize(2);
  odd.sets.resize(5);
  for (uint32_t i = 0; i < 5; ++i) { odd.sets[i].buffers = {{0, uint8_t(i * 2), true, false}, {1, uint8_t(i * 2 + 1), i % 2 == 0, false}}; }
  Deko3DCommandList a, b;
  uint64_t r = 12345, binds = 0, news = 0, with_buffers = 0;
  const auto roll = [&r](uint32_t n) { r = r * 6364136223846793005ull + 1442695040888963407ull; return uint32_t(r >> 33) % n; };
  for (int step = 0; step < 400000; ++step) {
    const uint32_t what = roll(16), x = roll(1u << 20);
    if (what < 6) {
      const bool usual = x % 4 != 0;
      const Deko3DDrawLayout d{usual || x % 8 ? &draws : &odd, &sets[usual ? 0 : (x >> 4) % 6], &sets[usual ? 1 : (x >> 8) % 6],
                               (x >> 12) % 4 ? 0x100000u + ((x >> 14) % 3 ? 0 : 0x10000u) : 0, 0x1200, 0x2400, 4352, 900};
      const size_t before = a.words.size();
      g_room = uint32_t(step); Nine(a, d);
      g_room = uint32_t(step); Deko3DBindDrawLayout(&b, d);
      ++binds; news += a.words.size() != before; with_buffers += !d.textures || !static_cast<const Deko3DDescriptorSet *>(d.textures)->buffers.empty();
    } else {
      for (Deko3DCommandList *l : {&a, &b}) {
        if (what < 11) {
          l->setGraphicsPipelineLayout(&utility); l->setGraphicsDescriptorSet(&sets[0], 0); l->setGraphicsDescriptorSet(&sets[1], 1);
        } else if (what == 11) l->setGraphicsDescriptorSet(&sets[x % 6], (x >> 4) % 5);
        else if (what == 12) Deko3DBindUniform(l, x % 16, 0x200000 + (x >> 4) % 4 * 256, 256);
        else if (what == 13) { l->graphicsUbo.bound |= l->graphicsUbo.valid * Deko3DSlots::EachStage; l->graphicsBuffersDirty = false; l->drawNews = 0; }
        else if (what == 14 && x % 8 == 0) l->Start();
        else l->graphicsBuffersDirty = false;
      }
    }
    if (!Same(a, b)) { std::printf("FAIL at step %d (kind %u)\n", step, what); return 1; }
    if (a.words.size() > 4000) { a.words.clear(); b.words.clear(); }
  }
  if (binds < 100000 || news < 5000 || with_buffers < 1000) { std::puts("FAIL: the mix does not reach every way"); return 1; }
  std::printf("ok: %llu binds, %llu of them with words for the GPU, %llu with a set that has buffers\n", (unsigned long long)binds, (unsigned long long)news,
              (unsigned long long)with_buffers);
  return 0;
}
'''


def cut(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i) + len(end)] + '\n'


def main():
    failed = 0
    read = lambda *p: open(os.path.join(*p), encoding='utf-8').read().replace('\r\n', '\n')
    h, c = read(PLUME, 'plume_deko3d.h'), read(PLUME, 'plume_deko3d_commands.cpp')
    rec, draw = (read(ROOT, 'src', 'renut_engine', 'gpu', *p) for p in (('banjo_renut_record.cpp',), ('render', 'draw.cpp')))
    code = ''.join(cut(c, s, '\n    }\n') for s in (
        '    static void bindSetTables(', '    static uint32_t bindSetBuffers(', '    void Deko3DCommandList::setGraphicsPipelineLayout(',
        '    void Deko3DCommandList::setGraphicsDescriptorSet(', '    bool Deko3DBindUniform(', '    void Deko3DBindDrawLayout('))
    source = MAIN.replace('@SLOTS@', cut(h, '    struct Deko3DSlots {', '\n    };\n')).replace('@STRUCT@', cut(h, '    struct Deko3DDrawLayout {', '\n    };\n'))
    play = rec[rec.index('switch (Op(op)) {  // the usual ones'):]
    play = play[play.index('case kSetGraphicsLayout:'):]
    play = play[:play.index('case kSetGraphicsPush:')]
    one = draw[draw.index('void BindDrawLayoutLocked('):]
    one = one[:one.index('\n}\n')]
    for what, ok in (
            ('the stage tells the two by the length', 'if (size_t(next - p) > sizeof(Ptr)) {' in play and play.index('Deko3DBindDrawLayout') < play.index('break;') <
             play.index('DL::setGraphicsPipelineLayout')),
            ('the shared constants\' address goes to the stage\'s copy', 'g_stage_shared_address = b.constants + b.sharedOffset;' in play and
             'g_stage_shared_address = b.address;' in rec),
            ('the draws\' ranges are the three binds\' own', all(x in draw for x in (
                'BindUniform(cmd, 0, g_pushed_buffers.address, kFloatConstantsUboBytes);', 'BindUniform(cmd, 1, g_pushed_buffers.address + kPushedFloatStride, kFloatConstantsUboBytes);',
                'BindUniform(cmd, 2, g_pushed_buffers.address + kPushedSharedOffset, u32(sizeof(SharedConstants)));')) and re.search(
                r'g_pushed_buffers\.address : 0, u32\(kPushedFloatStride\),\s*u32\(kPushedSharedOffset\), kFloatConstantsUboBytes, u32\(sizeof\(SharedConstants\)\)\}', one)),
            ('who has no constants with it binds them itself', 'g_bound.pushed_ubos = bound && constants;' in one)):
        failed += not ok
        print(('ok   ' if ok else 'FAIL ') + what)
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe',) if os.path.exists(p)), None)
    if not cxx:
        print('no host C++ compiler: the program itself not run')
        return failed != 0
    no_samplers = code.replace('            bindSetTables(*cl, samplers);\n', '')
    not_dirty = code.replace('            cl->graphicsBuffersDirty |= changed;\n', '')
    assert no_samplers != code and not_dirty != code
    with tempfile.TemporaryDirectory() as d:
        for name, text, want in (('plume\'s', code, 0), ('without the samplers', no_samplers, 1), ('a changed buffer forgotten', not_dirty, 1)):
            src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
            open(src, 'w', encoding='utf-8').write(source.replace('@PLUME@', text))
            r = subprocess.run([cxx, '-std=c++20', '-O2', '-o', exe, src] + (['-static'] if os.name == 'nt' else []), capture_output=True, text=True)
            if r.returncode:
                print(r.stderr[:3000])
                return 1
            r = subprocess.run([exe], capture_output=True, text=True, timeout=100)
            ok = (r.returncode != 0) == bool(want)
            failed += not ok
            print(f'{"ok  " if ok else "FAIL"} {name}: {r.stdout.strip()}{" (as it must)" if want else ""}')
    print('FAIL' if failed else 'ALL OK')
    return failed != 0


if __name__ == '__main__':
    sys.exit(main())
