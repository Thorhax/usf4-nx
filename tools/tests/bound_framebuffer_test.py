#!/usr/bin/env python3
"""Port 1627: the framebuffer of a bind as kept (render/draw.cpp BoundFramebufferLocked) against the whole look-up.

The program's own struct and functions on random binds of one to four colour targets and a depth target, whose images are made anew,
exchanged between targets and with textures, and whose framebuffers are retired between them: each answer has to be the framebuffer the
whole look-up has for the same targets, and in a steady frame none may be looked up. --mutants: breaks have to be seen.

    python tools/tests/bound_framebuffer_test.py [--mutants]
"""
import os
import subprocess
import sys
import tempfile

from run_bounded import run_bounded

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'

PRELUDE = r'''
#include <cstdint>
#include <cstdio>
#include <map>
#include <memory>
#include <random>
#include <utility>
#include <vector>
#include "renut_engine/gpu/render/memo_check.h"
using u32 = uint32_t;
using namespace renut::gpu;
#define RGPU_WARN(...) (++g_warned)
static int g_warned = 0;
namespace plume { struct RenderFramebuffer { std::vector<uint64_t> images; bool gone = false; }; }
struct HostSurface { uint64_t generation = 0; };
struct Targets { HostSurface *colors[4] = {}; uint32_t color_count = 0; HostSurface *depth = nullptr; };
static uint64_t g_framebuffer_epoch = 1;
namespace renut::gpu { uint64_t g_memo_mark = 0; uint64_t LatchMemoMark() { return 0; } bool MemoCheckDue(MemoKind) { return true; }
static uint64_t g_compared, g_differed; void MemoCompare(MemoKind, bool same, uint64_t, uint64_t, uint64_t) { ++g_compared; g_differed += !same; } }
enum { kPassBindsWhole }; static uint64_t g_whole; static void CountPass(int) { ++g_whole; }
// the whole look-up: by the targets and their images, a framebuffer made for each
static std::vector<std::pair<std::vector<uint64_t>, std::unique_ptr<plume::RenderFramebuffer>>> g_made;
static std::vector<std::unique_ptr<plume::RenderFramebuffer>> g_gone;
static plume::RenderFramebuffer *GetFramebufferLocked(HostSurface *const *colors, uint32_t count, HostSurface *depth) {
  std::vector<uint64_t> key{uint64_t(uintptr_t(depth)), depth ? depth->generation : 0}, images{depth ? depth->generation : 0};
  for (uint32_t i = 0; i < count; ++i) key.push_back(uint64_t(uintptr_t(colors[i]))), key.push_back(colors[i]->generation), images.push_back(colors[i]->generation);
  for (auto &[k, f] : g_made) if (k == key) return f.get();
  g_made.emplace_back(key, std::make_unique<plume::RenderFramebuffer>());
  g_made.back().second->images = images;
  return g_made.back().second.get();
}
static void Retire(uint64_t generation) {  // every framebuffer over that image
  for (size_t i = g_made.size(); i-- > 0;)
    for (uint64_t g : g_made[i].second->images)
      if (g == generation) { g_made[i].second->gone = true; g_gone.push_back(std::move(g_made[i].second)); g_made.erase(g_made.begin() + i); ++g_framebuffer_epoch; break; }
}
'''

MAIN = r'''
int main() {
  std::mt19937 r(1627);
  uint64_t last = 1, wrong = 0, binds = 0;
  const auto fresh = [&] { return last += 1 + r() % 97; };  // (images are made for others between)
  for (int run = 0; run < 300; ++run) {
    const bool marked = run % 5 == 4;
    g_memo_mark = marked ? kMemoMark : 0;
    ++g_framebuffer_epoch;
    HostSurface colors[6], depths[3]; uint64_t spare[4];
    for (HostSurface &s : colors) s.generation = fresh();
    for (HostSurface &s : depths) s.generation = fresh();
    for (uint64_t &s : spare) s = fresh();
    for (int n = 0; n < 400; ++n) {
      HostSurface &any = r() % 3 ? colors[r() % 6] : depths[r() % 3];
      const uint32_t op = r() % 16;
      if (op == 0) { Retire(any.generation); any.generation = fresh(); }  // made anew
      else if (op == 1) std::swap(any.generation, spare[r() % 4]);       // a texture took its image
      else if (op == 2) std::swap(colors[r() % 6].generation, colors[r() % 6].generation);
      else if (op == 3) Retire(any.generation);                           // its framebuffers alone: only the epoch tells (port 1889: a change left it out unseen)
      Targets t; t.color_count = r() % 4 ? r() % 2 : r() % 5;
      const uint32_t first = r() % 6;
      for (uint32_t i = 0; i < t.color_count; ++i) t.colors[i] = &colors[(first + i) % 6];
      if (!t.color_count || r() % 2) t.depth = &depths[r() % 3];
      plume::RenderFramebuffer *const got = BoundFramebufferLocked(t, r() % 8 == 0);
      wrong += got != GetFramebufferLocked(t.colors, t.color_count, t.depth) || got->gone;
      ++binds;
    }
  }
  g_memo_mark = 0; ++g_framebuffer_epoch;
  // A steady frame of 24 passes: nothing looked up from its second time on (but for two in one place).
  HostSurface c[24], d[2]; for (HostSurface &s : c) s.generation = fresh(); for (HostSurface &s : d) s.generation = fresh();
  uint64_t steady = 0;
  for (int frame = 0; frame < 50; ++frame) {
    if (frame == 2) steady = g_whole;
    for (int i = 0; i < 24; ++i) { Targets t; t.color_count = i % 5 != 4; t.colors[0] = &c[i]; t.depth = i % 3 ? nullptr : &d[i & 1]; if (!t.color_count) t.depth = &d[i & 1]; BoundFramebufferLocked(t, false); }
  }
  steady = g_whole - steady;
  std::printf("bound_framebuffer_test: %llu binds, %llu wrong, %llu compared, %llu differ, %d warnings; %llu of 1152 steady binds looked up\n", (unsigned long long)binds,
              (unsigned long long)wrong, (unsigned long long)g_compared, (unsigned long long)g_differed, g_warned, (unsigned long long)steady);
  return wrong || !g_compared || g_differed || g_warned || steady > 300;
}
'''
MUTANTS = [('color == c && depth == t.depth', 'depth == t.depth'), ('color == c && depth == t.depth', 'color == c'),
           ('color_generation == (c ? c->generation : 0) &&\n', '\n'), ('           depth_generation == (t.depth ? t.depth->generation : 0);', '           true;'),
           ('t.color_count > 1 || !e.Is(t)', '!e.Is(t)'), (' || e.epoch != g_framebuffer_epoch || whole)', ' || whole)'),
           ('  if (made && t.color_count <= 1)\n', '  if (made)\n'), ('g_framebuffer_epoch ^ MemoMark(), made};', '0, made};')]


def run(draw):
    a = draw.index('struct alignas(64) BoundFramebuffer {')
    mid, end = 'BoundFramebuffer g_bound_framebuffers[1u << BoundFramebuffer::kBits];\n', '  return e.framebuffer;\n}\n'
    b = draw.index('[[gnu::noinline]] plume::RenderFramebuffer *FindBoundFramebufferLocked(')  # (the struct stands before what asks for its line: port 1888)
    with tempfile.TemporaryDirectory() as d:
        path, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(path, 'w', encoding='utf-8').write(PRELUDE + draw[a:draw.index(mid, a) + len(mid)] + draw[b:draw.index(end, b) + len(end)] + MAIN)
        r = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-I', os.path.join(ROOT, 'app', 'src'), path, '-o', exe], capture_output=True, text=True)
        return (2, r.stderr[:3000]) if r.returncode else run_bounded([exe])


draw = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/render/draw.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
status, out = run(draw)
print(out.strip())
if status:
    sys.exit('bound_framebuffer_test: failed')
if '--mutants' in sys.argv:
    for i, (a, b) in enumerate(MUTANTS):
        if draw.count(a) != 1:
            sys.exit('mutant %d: %d places' % (i, draw.count(a)))
        status, out = run(draw.replace(a, b))
        print('mutant %d: %s' % (i, 'does not compile: ' + out[:300] if status == 2 else 'seen' if status else 'NOT SEEN'), flush=True)
        if status in (0, 2):
            sys.exit('a mutant not seen')
print('bound_framebuffer_test: ok')
