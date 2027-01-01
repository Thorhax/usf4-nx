#!/usr/bin/env python3
"""Port 1563 (memory round 3, 2026-12-27): a frame's objects asked for ahead in the last frame's order.

render/frame_objects_rule.h, compiled for this PC: the same frame again asks for every object exactly 'ahead' places before its use, each place
once and only lines of the last frame's objects; objects left out, new ones and a whole part of the frame gone find their place again; a frame of
more objects than the list holds writes nothing past it; random frames keep all of this. And the places in the renderer that feed it: one new
frame a frame, on the render thread. Port 1564: the same of the command stage's list (backend/stage_ahead.h), on the stage's thread.

    python tools/tests/frame_objects_test.py [the folder of another frame_objects_rule.h, for a broken one]
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', '..', 'app', 'src')
DKP = os.environ.get('DEVKITPRO', 'C:/devkitPro')
if not os.path.isdir(DKP + '/msys2'):
    DKP = 'C:/devkitPro'

PROGRAM = r'''
#include FRAME_OBJECTS_RULE
#include <algorithm>
#include <cstdio>
#include <memory>
#include <random>
#include <unordered_map>
#include <vector>
using renut::gpu::frame_objects::ObjectList;
static int bad = 0;
static void want(bool good, const char *what) { if (!good) { if (bad++ < 20) std::printf("WRONG %s\n", what); } }
struct Obj { uintptr_t at; uint32_t lines; };
static bool operator==(const Obj &a, const Obj &b) { return a.at == b.at && a.lines == b.lines; }
struct Held { uint64_t before[64]; ObjectList l; uint64_t after[64]; };  // (nothing beside the list is written)
struct Run {
  std::unique_ptr<Held> h = std::make_unique<Held>();
  ObjectList &l = h->l;
  std::vector<Obj> last;
  size_t asked_lines = 0;  // of the last frame()
  Run() { std::fill_n(h->before, 64, 0x5A5A5A5A5A5A5A5Aull); std::fill_n(h->after, 64, 0x5A5A5A5A5A5A5A5Aull); }
  bool whole() const {
    for (int i = 0; i < 64; ++i) if (h->before[i] != 0x5A5A5A5A5A5A5A5Aull || h->after[i] != 0x5A5A5A5A5A5A5A5Aull) return false;
    return true;
  }
  // One frame; gives how many of its objects had been asked for before their use in it, and checks each asked line.
  size_t frame(const std::vector<Obj> &f, uint32_t ahead, std::vector<size_t> *when = nullptr) {
    l.NextFrame();
    std::unordered_map<uintptr_t, size_t> asked;  // line -> the use it was asked at
    std::unordered_map<uintptr_t, int> of_last;
    for (const Obj &o : last) for (uint32_t i = 0; i < o.lines; ++i) ++of_last[(o.at & ~uintptr_t(63)) + 64 * i];
    size_t met = 0, lines = 0;
    std::unordered_map<uintptr_t, int> times;
    if (when) when->assign(f.size(), SIZE_MAX);
    for (size_t k = 0; k < f.size(); ++k) {
      bool all = true;
      for (uint32_t i = 0; i < f[k].lines; ++i) all &= asked.count((f[k].at & ~uintptr_t(63)) + 64 * i) != 0;
      met += all;
      if (when && all) (*when)[k] = asked[f[k].at & ~uintptr_t(63)];
      l.Used(f[k].at, f[k].lines, ahead, [&](uintptr_t p) {
        ++lines;
        want((p & 63) == 0, "whole lines are asked for");
        want(of_last.count(p) != 0, "only lines of the last frame's objects are asked for");
        want(++times[p] <= of_last[p], "each place once a frame");
        asked.emplace(p, k);
      });
      want(l.place() <= l.last_count(), "the place stays in the list");
    }
    want(l.count() == std::min<size_t>(f.size(), ObjectList::kMost), "the frame's objects are kept");
    want(l.asked_lines_ == lines, "the lines are counted"); l.asked_lines_ = 0; asked_lines = lines;
    want(whole(), "nothing beside the list is written");
    last.assign(f.begin(), f.begin() + std::min<size_t>(f.size(), ObjectList::kMost));
    return met;
  }
};
int main() {
  std::mt19937 rng(5);
  auto pick = [&](uint32_t n) { return uint32_t(rng() % n); };
  auto make = [&](size_t n) { std::vector<Obj> v; for (size_t i = 0; i < n; ++i) v.push_back({0x10000000u + (uintptr_t(rng()) << 4), 1 + pick(5)}); return v; };
  const auto base = make(200);
  for (uint32_t ahead : {1u, 4u, 12u, 40u}) {
    Run r;
    want(r.frame(base, ahead) == 0, "the first frame asks for nothing");
    std::vector<size_t> when;
    const size_t met = r.frame(base, ahead, &when);
    want(met == base.size() - 1, "the same frame again: all but the first object asked for before their use");
    bool right = true;
    for (size_t k = 1; k < base.size(); ++k) right &= when[k] == (k > ahead ? k - ahead : 0);
    want(right, "each exactly 'ahead' places before");
    want(r.l.not_found_ == 200 && r.l.found_again_ == 0, "every object in its place");  // (the first frame's 200)
  }
  { Run r; r.frame(base, 0); want(r.frame(base, 0) == 0 && r.l.count() == 200, "0 places ahead: nothing asked for"); }
  { Run r; r.frame(base, 12); r.l.NextFrame(); r.last.clear(); want(r.frame(base, 12) == 0, "an empty frame between: nothing old is asked for"); }
  {  // objects left out: found again at the next one
    Run r; r.frame(base, 12);
    auto f = base; f.erase(f.begin() + 50, f.begin() + 60); f.erase(f.begin() + 120, f.begin() + 123);
    r.l.not_found_ = r.l.found_again_ = 0;
    want(r.frame(f, 12) >= f.size() - 2 && r.l.found_again_ == 2 && r.l.not_found_ == 0, "objects left out: the place found again");
    want(r.l.place() == r.l.last_count(), "and the end is the end");
  }
  {  // new objects: the place stays
    Run r; r.frame(base, 12);
    auto f = base; const auto more = make(30); f.insert(f.begin() + 70, more.begin(), more.end());
    r.l.not_found_ = r.l.found_again_ = 0;
    want(r.frame(f, 12) >= base.size() - 1 && r.l.not_found_ == 30, "new objects: the others still met");
  }
  {  // a large part of the frame gone: the longer look finds the place after some misses
    Run r; const auto big = make(1500); r.frame(big, 12);
    auto f = big; f.erase(f.begin() + 100, f.begin() + 500);
    want(r.frame(f, 12) >= f.size() - 40, "a large part gone: the place found by the longer look");
    size_t need = 0; for (const Obj &o : f) need += o.lines;
    want(r.asked_lines <= need + 100, "and what was left out is not asked for");
  }
  {  // odd sizes and addresses
    Run r; std::vector<uintptr_t> got;
    r.l.Used(0x1234567, 0, 4, [&](uintptr_t p) { got.push_back(p); });
    r.l.Used(0x2000000 + 63, 99, 4, [&](uintptr_t p) { got.push_back(p); });
    want(got.empty(), "nothing asked for in the first frame");
    r.l.NextFrame();
    r.l.Used(1, 1, 4, [&](uintptr_t p) { got.push_back(p); });
    want(got.size() == 1 + renut::gpu::frame_objects::kMostLines && got[0] == 0x1234540 && got[1] == 0x2000000 && got[2] == 0x2000040, "no line counts as one, too many are cut, an address goes to its line");
  }
  {  // more than the list holds
    Run r; const auto huge = make(ObjectList::kMost + 700);
    r.frame(huge, 12);
    want(r.frame(huge, 12) >= ObjectList::kMost - 1, "too many: the first ones still met");
    want(r.frame(huge, 100000) >= ObjectList::kMost - 1, "and 'ahead' past the end stops at the end");
  }
  {  // random frames: the last one with some left out, some new, some in another place
    Run r; auto f = make(700); r.frame(f, 12); size_t met = 0, all = 0;
    for (int t = 0; t < 400; ++t) {
      for (int i = 0; i < 6; ++i) f.erase(f.begin() + pick(uint32_t(f.size())));
      for (int i = 0; i < 6; ++i) f.insert(f.begin() + pick(uint32_t(f.size())), make(1)[0]);
      for (int i = 0; i < 3; ++i) std::swap(f[pick(uint32_t(f.size()))], f[pick(uint32_t(f.size()))]);
      if (t % 50 == 49) f = make(300 + pick(900));
      const bool fresh = t % 50 == 49;
      const size_t m = r.frame(f, 12);
      if (!fresh) met += m, all += f.size();
    }
    std::printf("random frames: %.1f %% met\n", 100.0 * double(met) / double(all));
    want(met * 100 >= all * 95, "random frames: at least 95 in 100 asked for before their use");
  }
  std::puts(bad ? "rule: WRONG" : "rule: ok");
  return bad != 0;
}
'''


def main():
    bad = []

    def want(what, good):
        print('%s %s' % ('ok   ' if good else 'WRONG', what))
        if not good:
            bad.append(what)

    rule = (sys.argv[1] if len(sys.argv) > 1 else os.path.join(SRC, 'renut_engine', 'gpu', 'render')) + '/frame_objects_rule.h'
    with tempfile.TemporaryDirectory() as t:
        cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or DKP + '/msys2/clang64/bin/clang++.exe'
        os.environ['PATH'] = os.path.dirname(cxx) + os.pathsep + os.environ['PATH']  # (its runtime's libraries)
        src, exe = os.path.join(t, 'a.cpp'), os.path.join(t, 'a.exe')
        with open(src, 'w') as f:
            f.write(PROGRAM.replace('FRAME_OBJECTS_RULE', '"%s"' % os.path.abspath(rule).replace('\\', '/')))
        p = subprocess.run([cxx, '-std=c++20', '-O1', '-Wall', src, '-o', exe], capture_output=True, text=True, errors='replace')
        if p.returncode:
            sys.exit(p.stderr)
        p = subprocess.run([exe], capture_output=True, text=True, timeout=120)
        want('the list: ' + ' / '.join(p.stdout.strip().split('\n')[-8:]), p.returncode == 0)
    text = {n: open(os.path.join(SRC, 'renut_engine', 'gpu', 'render', n), encoding='utf-8').read() for n in ('draw.cpp', 'textures.cpp', 'frame_objects.cpp')}
    code = {n: re.sub(r'//[^\n]*', '', s) for n, s in text.items()}
    want('one new frame a frame, where the textures\' frame is counted', sum(s.count('frame_objects::NextFrame()') for s in code.values()) == 1 and
         re.search(r'void AdvanceTextureFrameLocked\(\) \{\s*\+\+g_frame;\s*g_texture_frame = g_frame;\s*(?:g_texture_epoch_filter\.NextFrame\(\);\s*)?frame_objects::NextFrame\(\);', code['textures.cpp']))
    want('meshes, textures, shaders, targets and pipelines are noted', all(re.search(x, code[n]) for n, x in (
        ('draw.cpp', r'\+\+g_mesh_reproved;\s*frame_objects::Used\(&e, sizeof\(e\) / 64\)'),
        ('draw.cpp', r'if \(shaders_changed && !\(same_shaders && declaration == f\.declaration\)\)\s*UseShaders\(vs, device_ps, declaration\)'),
        ('draw.cpp', r'if \(targets_changed\)\s*UseTargets\(gathered\)'),
        ('draw.cpp', r'frame_objects::Used\(&c, 2\)'),
        ('textures.cpp', r'frame_objects::Used\(&t\.gpu_written, 1\)'))))
    gpu = os.path.join(SRC, 'renut_engine', 'gpu')
    stage = {n: re.sub(r'//[^\n]*', '', open(os.path.join(gpu, *n.split('/')), encoding='utf-8').read()) for n in (
        'banjo_renut_record.cpp', 'backend/video.cpp', 'backend/stage_ahead.cpp', 'backend/present.cpp')}
    play = stage['banjo_renut_record.cpp']
    play = play[play.index('[[gnu::noinline]] void Play('):]
    want("the stage's framebuffers and barriers are noted after their use", bool(
        re.search(r'case kSetFramebuffer: \{[^}]*?list->DL::setFramebuffer\(f\);\s*::renut::gpu::stage_ahead::Framebuffer\(f\);\s*break;', play) and
        re.search(r'list->DL::barriers\(b\.stages, bb, b\.buffers, tb, b\.textures\);\s*::renut::gpu::stage_ahead::Barriers\(tb, b\.textures\);', play)))
    want("one new frame a frame, at the end of the stage's submit", sum(s.count('stage_ahead::NextFrame()') for s in stage.values()) == 1 and
         re.search(r'void StageSubmitCall\(const void \*a\) \{(?:(?!\n\}).)*executeCommandLists\((?:(?!\n\}).)*\);\s*stage_ahead::NextFrame\(\);\s*\}', stage['backend/video.cpp'], re.S))
    worker = stage['banjo_renut_record.cpp']
    want("the stage's wait is from the end of one chunk to the next", bool(re.search(
        r'auto ended = std::chrono::steady_clock::now\(\);\s*for \(;;\)', worker) and re.search(
        r'const int64_t gap_ns = std::chrono::duration_cast<std::chrono::nanoseconds>\(t0 - ended\)\.count\(\);\s*'
        r'::renut::gpu::cold_start::AfterStageWait\(gap_ns\);\s*gaps\.Note\([^;]*;[^\n]*\s*g_stage_last_call = nullptr;\s*Play\([^;]*;\s*'
        r'ended = std::chrono::steady_clock::now\(\);', worker)))
    want('the list is only prefetched from', len(re.findall(r'__builtin_prefetch', code['frame_objects.cpp'])) == 1)
    print('ALL OK' if not bad else '%d WRONG' % len(bad))
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
