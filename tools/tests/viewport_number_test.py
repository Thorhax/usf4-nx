#!/usr/bin/env python3
"""Port 1893 (renut_viewport_number_again, A/B 1297): behind a draw of the full way the next fast draw has its viewport's number again.

Cut out of the renderer as they are: the viewport memo (render/draw.cpp ViewportMemo, ComputeViewportOther), FastDrawLocked's part "The
viewport." and FdlViewportNumber. Around them a model of a frame's draws: fast ones, whole ones (StoreFastStateLocked), whole ones that keep no
state (the draw behind such a one is a whole one), draws from their state's object (StateObjectTake's part), more viewports than the memo holds.

1. After every draw the block's six words and the kept state are those of the draw's own viewport, and a number stands for the state it is of.
2. The host's viewport is set at the same draws with the switch on and off.
3. With the switch on a fast draw always leaves a number; off, the draws behind a whole one have none until a viewport changes.
4. The same broken on purpose is noticed.
5. In the source: an object is made only with a number, and what the full way and the first draw of all do to the number.

    python tools/tests/viewport_number_test.py        (needs a host C++ compiler; skipped without)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu/render/'

CPP = r'''
#include <algorithm>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iterator>
#include <random>
#include <vector>
using u32 = uint32_t; using u8 = uint8_t;
int g_fail = 0;
void Check(bool ok, const char *what) { if (!ok && g_fail++ < 4) std::printf("WRONG %s\n", what); }
template <size_t n> bool SameBytes(const void *a, const void *b) { return !std::memcmp(a, b, n); }
namespace plume { struct RenderViewport { float x = 0, y = 0, w = 0, h = 0, lo = 0, hi = 1; }; struct RenderRect { int32_t l = 0, t = 0, r = 0, b = 0; }; }
namespace renut::gpu::host_batch { enum { kViewportMemo }; bool On(int) { return true; } bool VerifyOn() { return false; } void VerifyDiffer(const char *) {} }
struct Scale { u32 code = 1; float Factor() const { return float(code); } };
struct Targets { u32 width = 640; Scale scale; };
struct GuestDevice { u32 view = 0; };  // what a viewport is made of: here one number
struct SharedConstants { u32 screen_space = 0; float screen_scale[2] = {}, screen_offset[2] = {}, depth_remap[2] = {}, viewport_size[2] = {}, pixel_origin[2] = {}, resolution_scale = 0, pad_1352[2] = {}; };
u32 g_marks = 0;
template <typename T> void SetShared(SharedConstants &, T &field, const T &value) { if (std::memcmp(&field, &value, sizeof(T))) std::memcpy(&field, &value, sizeof(T)), ++g_marks; }
u32 InternalHeightsWord() { return 480; }
@STATE@
struct ViewportKey { u32 view = 0, width = 0; };
u32 ViewportTag(const ViewportKey &key) { return key.view % 3 + 1; }  // (tags that meet)
ViewportState ComputeViewportSlow(const GuestDevice &d, const Targets &t) {
  alignas(ViewportState) u8 raw[sizeof(ViewportState)];
  std::memset(raw, std::rand() & 255, sizeof(raw));  // (what lies between the fields is anything)
  ViewportState &v = *new (raw) ViewportState;
  v.viewport.w = float(d.view), v.scissor.r = int(d.view), v.guest_size[0] = float(d.view % 5), v.screen_space = d.view % 2, v.screen_scale[1] = float(d.view % 7),
  v.screen_offset[0] = float(d.view % 11), v.depth_remap[1] = float(d.view % 4), v.pixel_origin[0] = float(d.view % 6), v.viewport.h = float(t.width);
  ViewportState out;
  std::memcpy(static_cast<void *>(&out), raw, sizeof(out));
  return out;
}
@MEMO@
const ViewportState &ComputeViewport(const GuestDevice &d, const Targets &t) {
  const ViewportMemo &m = g_viewport_memo;
  const ViewportKey key{d.view, t.width};
  return m.count && SameBytes<sizeof(key)>(&key, &m.keys[m.last]) ? m.states[m.last] : ComputeViewportOther(d, t, key);
}
struct FastState { ViewportState viewport; uint64_t viewport_made = 0; Targets targets; size_t viewport_tiles = 0; u32 viewport_predication = 0, vp_serial = 0; bool valid = false; };
std::vector<int> g_tiles;
u32 g_replay_predication = 0, g_serial = 0;
struct { uint64_t viewport_kept = 0, viewport_made = 0; } g_fast_parts;
enum { kFieldViewPackets = 1, kField29C0 = 2, kFieldPredication = 4 };
enum { kFtViewportNumber };
bool Ft(uint64_t w, u32 b) { return (w >> b) & 1; }
void FdlVerifyViewportMade(const SharedConstants &, const ViewportState &, const ViewportState &) {}
void FdlVerifyViewport(const ViewportState &, const ViewportState &) {}
@NUMBER@
struct Packet { u32 viewport_tiles = 0, viewport_predication = 0; ViewportState viewport; };
void Fast(FastState &f, SharedConstants &sc, const GuestDevice &device, const Targets &gathered, bool targets_changed, u32 fields, uint64_t ft) {
  const Targets &targets = targets_changed ? gathered : f.targets;
  const bool verify = false, pk_targets = false;
  const Packet *pk = nullptr;
  const int ab = 0;
@SECTION@
  if (targets_changed) f.targets = gathered;
}
bool Same(const ViewportState &a, const ViewportState &b) {
  return !std::memcmp(&a.viewport, &b.viewport, sizeof(a.viewport)) && !std::memcmp(&a.scissor, &b.scissor, sizeof(a.scissor)) && a.screen_space == b.screen_space &&
         !std::memcmp(a.guest_size, b.guest_size, 8) && !std::memcmp(a.screen_scale, b.screen_scale, 8) && !std::memcmp(a.screen_offset, b.screen_offset, 8) &&
         !std::memcmp(a.depth_remap, b.depth_remap, 8) && !std::memcmp(a.pixel_origin, b.pixel_origin, 8);
}
void Words(SharedConstants &sc, const ViewportState &v) {
  SetShared(sc, sc.screen_space, u32(v.screen_space ? 1 : 0)), SetShared(sc, sc.screen_scale, v.screen_scale), SetShared(sc, sc.screen_offset, v.screen_offset);
  SetShared(sc, sc.depth_remap, v.depth_remap), SetShared(sc, sc.viewport_size, v.guest_size), SetShared(sc, sc.pixel_origin, v.pixel_origin);
}
struct Run { std::vector<u32> binds; u32 none = 0, fast = 0, made = 0, found = 0, whole = 0; };
Run Go(bool on, int times) {
  std::mt19937 r(1893);
  std::srand(7);
  g_viewport_memo = {}, g_tiles.clear(), g_replay_predication = 0, g_serial = 0;
  FastState f;
  SharedConstants sc;
  GuestDevice device;
  Targets targets;
  Run run;
  struct Object { u32 view, width; uint64_t made; ViewportState viewport; };
  std::vector<Object> objects;
  std::vector<std::pair<uint64_t, ViewportState>> numbers;  // what each number was first seen with
  u32 fields = 0, width_drawn = 0;
  bool whole_next = true;
  for (int n = 0; n < times; ++n) {
    // The game: seldom another viewport (often one that was there), other targets, other tiles.
    if (r() % 24 == 0) device.view = r() % (n / 5000 % 2 ? 30 : 5), fields |= 1u << r() % 3;
    if (r() % 90 == 0) targets.width = 640 + 320 * (r() % 2);
    const bool changed = targets.width != width_drawn;
    const bool whole = whole_next || r() % 40 == 0;
    whole_next = false;
    if (whole) {  // DrawStateLockedInner: the block's words; StoreFastStateLocked, or no state kept
      ++run.whole;
      const ViewportState &v = ComputeViewport(device, targets);
      f.viewport_made = 0;  // ForgetViewportMadeLocked
      Words(sc, v);
      sc.resolution_scale = targets.scale.Factor();
      run.binds.push_back(n);
      f.valid = r() % 4 != 0;
      if (f.valid) f.viewport = v, f.viewport_made = 0, f.vp_serial = 0, f.targets = targets, f.viewport_tiles = g_tiles.size(), f.viewport_predication = g_replay_predication;
      else whole_next = true;
    } else {
      const Object *o = nullptr;
      if (r() % 3 == 0)
        for (const Object &it : objects)
          if (it.view == device.view && it.width == targets.width) o = &it;
      if (o) {  // StateObjectTake
        ++run.found;
        if (f.viewport_made != o->made) Words(sc, o->viewport), f.viewport = o->viewport, f.viewport_made = o->made, f.vp_serial = 0;
        f.targets = targets;
      } else {
        ++run.fast;
        Fast(f, sc, device, targets, changed, fields, on);
        run.none += f.viewport_made == 0;
        if (on) Check(f.viewport_made != 0, "a fast draw leaves its viewport's number");
        if (f.viewport_made && objects.size() < 24) objects.push_back({device.view, targets.width, f.viewport_made, f.viewport}), ++run.made;
      }
      if (f.vp_serial == 0) run.binds.push_back(n), f.vp_serial = ++g_serial;
      const ViewportState want = ComputeViewportSlow(device, targets);
      Check(Same(f.viewport, want), "the kept state is the draw's");
      SharedConstants words = sc;
      const u32 marks = g_marks;
      Words(words, want);
      Check(g_marks == marks, "the block's words are the draw's");
      if (f.viewport_made) {
        const auto it = std::find_if(numbers.begin(), numbers.end(), [&](const auto &p) { return p.first == f.viewport_made; });
        if (it == numbers.end()) numbers.push_back({f.viewport_made, want});
        else Check(Same(it->second, want), "a number stands for one state");
      }
    }
    if (n % 3000 == 2999) objects.clear();
    width_drawn = targets.width, fields = 0;
  }
  return run;
}
int main() {
  const Run off = Go(false, 200000), on = Go(true, 200000);
  std::printf("%u whole draws; behind them, off: %u of %u fast draws without a number, on: %u of %u\n", on.whole, off.none, off.fast, on.none, on.fast);
  Check(off.none > off.fast / 10, "without the switch the numbers are missed");
  // (The objects found are others with the switch on: the draws' own binds are compared where both went the fast way, below.)
  FastState a, b;
  SharedConstants sa, sb;
  std::mt19937 r(3);
  GuestDevice device;
  Targets targets;
  u32 differ = 0, binds = 0;
  g_viewport_memo = {};
  for (int n = 0; n < 60000; ++n) {
    u32 fields = 0;
    if (r() % 9 == 0) device.view = r() % 14, fields = 1;
    if (n == 0 || r() % 12 == 0) {
      const ViewportState v = ComputeViewport(device, targets);
      for (FastState *f : {&a, &b}) f->viewport = v, f->viewport_made = 0, f->vp_serial = 0;
      Words(sa, v), Words(sb, v);
      continue;
    }
    Fast(a, sa, device, targets, false, fields, 0), Fast(b, sb, device, targets, false, fields, 1);
    differ += (a.vp_serial == 0) != (b.vp_serial == 0) && b.vp_serial == 0 && a.viewport_made == 0;  // (a number missing: off sets it again too)
    Check(!std::memcmp(&sa, &sb, sizeof(sa)) && Same(a.viewport, b.viewport), "the same words and the same state with the switch on and off");
    binds += b.vp_serial == 0;
    a.vp_serial = b.vp_serial = 1;
  }
  Check(differ == 0 && binds > 1000, "the host's viewport is set at the same draws");
  std::printf(g_fail ? "%d WRONG\n" : "ALL OK\n", g_fail);
  return g_fail != 0;
}
'''


def cut(text, start, end, more=''):
    assert text.count(start) == 1, (start, text.count(start))
    i = text.index(start)
    return text[i:text.index(end, i)] + more


def pieces(draw):
    number = cut(draw, 'u32 g_viewport_numbers_again = 0;', '\n}\n', '\n}\n')
    return {
        'STATE': cut(draw, 'struct ViewportState {', '\n};\n', '\n};\n'),
        'MEMO': cut(draw, 'struct ViewportMemo {', '\n};\n', '\n};\n') + 'ViewportMemo g_viewport_memo;\n' +
                cut(draw, '[[gnu::noinline]] const ViewportState &ComputeViewportOther(', '\n}\n', '\n}\n'),
        'NUMBER': number,
        'SECTION': cut(draw, '  const bool viewport_inputs = (fields', '  if (steady_on) [[unlikely]]\n    steady_sub[5]'),
    }


BROKEN = [
    ('the number not asked for', 'SECTION', '    FdlViewportNumber(f, sc, device, targets);', ''),
    ('any number', 'NUMBER', 'f.viewport_made = g_viewport_memo.made[g_viewport_memo.last];', 'f.viewport_made = 1;'),
    ('the number of another answer', 'NUMBER', 'made[g_viewport_memo.last]', 'made[(g_viewport_memo.last + 1) & 7]'),
    ('a new answer with an old number', 'MEMO', '  m.made[e] = ++m.makes;\n  m.keys[e] = key;', '  m.made[e] = e + 1;\n  m.keys[e] = key;'),
]


def source_checks(draw, inl):
    bad = []
    note = cut(inl, '[[gnu::noinline]] void StateObjectNoteLocked(', '\n}\n')
    if not re.search(r'if \(!f\.viewport_made\)\s*return StateUnmadeFor\(kUmViewport\);', note) or note.index('kUmViewport') > note.index('StateObject &o = *h.want_at;'):
        bad.append('an object is made of a draw without its viewport\'s number')
    if draw.count('FdlViewportNumber(f, sc, device, targets);') != 1 or draw.count('void FdlViewportNumber(') != 1:
        bad.append('the number is asked for elsewhere too')
    if 'bit(kFtViewportNumber, ViewportNumberWanted());' not in draw or 'g_ab_off_plain != 1297' not in draw:
        bad.append('the switch')
    if 'f.viewport_made = 0;' not in cut(draw, 'void StoreFastStateLocked(', '\n}\n'):
        bad.append('the full way keeps a number now: this test\'s model is of before')
    return bad


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or \
        next((p for p in ('C:/devkitPro/msys2/clang64/bin/clang++.exe',) if os.path.exists(p)), None)
    read = lambda p: open(GPU + p, encoding='utf-8').read()
    draw, inl = read('draw.cpp'), read('state_objects.inl')
    faults = source_checks(draw, inl)
    for b in faults:
        print('WRONG', b)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return bool(faults)
    bad = len(faults)
    work = tempfile.mkdtemp(prefix='viewport_number_')
    try:
        for i, (what, piece, was, now) in enumerate([(None,) * 4] + BROKEN):
            parts = pieces(draw)
            if what:
                assert parts[piece].count(was) == 1, (what, parts[piece].count(was))
                parts[piece] = parts[piece].replace(was, now)
            source = CPP
            for name, text in parts.items():
                source = source.replace('@%s@' % name, text)
            path, exe = '%s/t%d.cpp' % (work, i), '%s/t%d.exe' % (work, i)
            with open(path, 'w', encoding='utf-8') as out:
                out.write(source)
            done = subprocess.run([cxx, '-std=c++2b', '-O1', '-w', path, '-o', exe, *(['-static'] if os.name == 'nt' else [])],
                                  capture_output=True, text=True)
            if done.returncode:
                print(done.stderr[:5000])
                print('WRONG does not compile (%s)' % (what or 'the program'))
                return 1
            done = subprocess.run([exe], capture_output=True, text=True, timeout=100)
            if not what:
                print(done.stdout.strip())
                bad += done.returncode != 0
                if bad:
                    break
            elif done.returncode == 0:
                print('WRONG not noticed:', what)
                bad += 1
            else:
                print('noticed: %s (%s)' % (what, next((l for l in done.stdout.split('\n') if 'WRONG' in l), '').strip()))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print('FAILED' if bad else 'ok')
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
