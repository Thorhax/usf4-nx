#!/usr/bin/env python3
"""Port 1826 (renut_spec_table_two_ways): the spec answers' table with a second way. Port 1895 (renut_spec_places): with four places.

SpecTableOther, SpecTablePlace and the place that uses it (FastDrawLocked's spec section) are cut out of render/draw.cpp as they are and run over a keep of a few
fields: a state (its shaders), the words its answers read and the number of the slots' sizes.

1. Frames of 40 states in random slots, some with other words in each frame, the sizes' number moving now and then: the answers a draw gets are
   always the ones made for its state, words and sizes; fewer are made than with one way.
2. Two steady states in one slot: made once each, then never again (with one way: both in every frame).
3. A steady state beside one whose words are others in every frame: the steady one's answers stay.
4. The words not compared in the second way: has to be noticed.

And with four places, the state objects beside it (a draw whose answers still have their number does not ask the table at all):
5. The same frames: the right answers, fewer made than with two ways.
6. Two to five states in one slot, of other shaders or of the same: up to four, none is made once all have come; of five, two a frame. One whose
   words are others in every frame beside three steady ones: it alone is made, also where it has their shaders. States that came and went (another level) make room.
7. Broken: the words not compared, a state's answers made over ones of this frame, over ones that were found again, over another's while its own
   old ones stand beside, never in an empty place, always in its own slot; the use of a place not noted.

Run: python tools/tests/spec_table_ways_test.py
"""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
DRAW = ROOT / 'app/src/renut_engine/gpu/render/draw.cpp'

CPP = r'''
#include <cstdint>
#include <cstdio>
#include <algorithm>
#include <cstring>
#include <random>
#include <vector>
using u32 = uint32_t;
struct SharedConstants { u32 words = 0; };
struct SpecAsk { u32 state; uint64_t dims; const void *vs_entry, *ps_entry; };
struct SpecKeep {
  bool valid = false; u32 state = 0; uint64_t dims_epoch = 0; u32 words = 0; u32 used = 0; uint64_t answer = 0;
  const void *vs_entry = nullptr, *ps_entry = nullptr; uint64_t answers_gen = 0; uint16_t used_frame = 0, made_frame = 0;
};
uint64_t g_frame = 1;
uint64_t TextureFrameLocked() { return g_frame; }
bool g_key_renut_spec_places = false, g_key_renut_spec_table_two_ways = true;
bool SpecKeepHolds(const SpecKeep &k, const SpecAsk &a) { return k.valid && k.state == a.state && k.dims_epoch == a.dims; }
bool SpecInputsSame(const SpecKeep &k, const SharedConstants &sc) { return k.words == sc.words; }
bool SpecSizesRenew(SpecKeep &, const SpecAsk &, const SharedConstants &) { return false; }  // (port 1877; spec_sizes_test.py has it)
constexpr u32 kSpecTable = 512;
SpecKeep g_table[kSpecTable], *g_spec_table = g_table, g_first, *g_spec_cur = &g_first;
u32 g_spec_uses = 0;
uint64_t g_spec_from_table = 0, g_spec_table_made = 0, g_spec_gen = 0, g_spec_answers_seq = 0;
u32 g_spec_from_places = 0;
u32 g_spec_lines_seen = 0;
#define REXCVAR_GET(x) g_key_##x
namespace banjo::renut_gpu { int g_ab_off_plain = 0; }
u32 g_slot[64];
struct Entry { u32 state; };
Entry g_shaders[64];
u32 g_pair[64];  // a state's shaders: several states may have the same
SpecKeep &SpecTableSlot(const Entry *vs, const Entry *, bool, bool) { return g_spec_table[g_slot[vs->state]]; }
//OTHER
uint64_t Answer(u32 state, u32 words, uint64_t dims) { return (uint64_t(state) << 40 | words) * 0x9E3779B97F4A7C15ull ^ dims * 0xC2B2AE3D27D4EB4Full; }
uint64_t Draw(u32 state, u32 words, uint64_t dims) {
  const Entry shaders{state};
  const struct { const Entry *entry; } vs_{&shaders}, *vs = &vs_;
  const Entry *ps_entry = nullptr;
  const struct { bool per_instance; } geometry{false};
  const bool sk_bound = false;
  const SpecAsk sk_ask{state, dims, &g_shaders[g_pair[state]], nullptr};
  const SharedConstants sc{words};
  SpecKeep *sk_ptr = g_spec_cur;
  bool sk_by_words = false;
  bool sk_hit = SpecKeepHolds(*sk_ptr, sk_ask) && SpecInputsSame(*sk_ptr, sc);
  if (!sk_hit) {
//USE
    g_spec_cur = sk_ptr;
  }
  if (!sk_hit) {
    ++g_spec_gen;
    const u32 used = sk_ptr->used;
    const uint16_t used_frame = sk_ptr->used_frame, made_frame = sk_ptr->made_frame;
    *sk_ptr = {true, state, dims, words, used, Answer(state, words, dims), sk_ask.vs_entry, nullptr, ++g_spec_answers_seq, used_frame, made_frame};
  }
  return sk_ptr->answer;
}
void Forget() { for (auto &k : g_table) k = {}; g_first = {}; g_spec_cur = &g_first; g_spec_table_made = g_spec_from_table = 0; }
// A draw with its state's object (port 1801): made with the answers' number; while that stands, and the words are the keep's, the table is not asked.
struct Object { const SpecKeep *keep = nullptr; uint64_t answers = 0; } g_objects[64];
uint64_t g_refused = 0;
uint64_t DrawObject(u32 state, u32 words, uint64_t dims) {
  Object &o = g_objects[state];
  if (o.keep && o.keep->valid && o.keep->answers_gen == o.answers && o.keep->words == words && o.keep->dims_epoch == dims) {
    const_cast<SpecKeep *>(o.keep)->used_frame = uint16_t(TextureFrameLocked());  // (as state_objects.inl does)
    return o.keep->answer;
  }
  g_refused += o.keep != nullptr;
  const uint64_t answer = Draw(state, words, dims);
  o = {g_spec_cur, g_spec_cur->answers_gen};
  return answer;
}
void ForgetAll() { Forget(); for (auto &o : g_objects) o = {}; g_refused = 0; for (u32 i = 0; i < 64; ++i) g_pair[i] = i; }
int Places() {
  int bad = 0;
  uint64_t all[2] = {}, refused[2] = {};
  for (int way = 0; way < 2; ++way) {
    banjo::renut_gpu::g_ab_off_plain = way ? 1299 : 0;  // (its off half: two ways)
    std::mt19937 r(7);
    uint64_t wrong = 0;
    for (int run = 0; run < 300; ++run) {
      ForgetAll();
      const u32 of = 2 + r() % 3;
      for (u32 s = 0; s < 64; ++s) g_pair[s] = r() % 3 ? s : s % of;
      u32 slots[64];
      for (u32 &s : slots) s = r() % kSpecTable;
      for (u32 s = 0; s < 64; ++s) g_slot[s] = slots[g_pair[s]];
      uint64_t dims = 1;
      for (u32 frame = 0; frame < 60; ++frame, ++g_frame)
        for (u32 n = 0; n < 80; ++n) {
          if (r() % 1500 == 0) ++dims;
          const u32 state = r() % 40, words = state < 3 ? frame : state < 8 ? r() % 2 : 5;
          wrong += DrawObject(state, words, dims) != Answer(state, words, dims);
        }
      all[way] += g_spec_table_made, refused[way] += g_refused;
    }
    if (wrong) { std::printf("%llu draws with another's answers\n", (unsigned long long)wrong); ++bad; }
  }
  std::printf("objects: %llu made and %llu refused with four places, %llu and %llu with two ways\n", (unsigned long long)all[0], (unsigned long long)refused[0],
              (unsigned long long)all[1], (unsigned long long)refused[1]);
  if (all[0] * 10 > all[1] * 9 || refused[0] >= refused[1]) { std::printf("FAIL: not fewer with four places\n"); ++bad; }
  banjo::renut_gpu::g_ab_off_plain = 0;
  uint64_t most = 0;
  for (int same = 0; same < 2; ++same)
    for (u32 count = 2; count <= 5; ++count)
      for (int objects = 0; objects < 2; ++objects)
        for (int moving = 0; moving < 2; ++moving)
          for (u32 order = 0; order < 120; ++order) {
            ForgetAll();
            // (the table is full of a level's that went: each place's last use is older than these)
            for (u32 i = 0; i < kSpecTable; ++i) g_table[i] = {true, 50, 1, 9, ++g_spec_uses, 0, &g_shaders[50], nullptr, ++g_spec_answers_seq, uint16_t(g_frame - 1), uint16_t(g_frame - 1)};
            ++g_frame;
            for (u32 s = 0; s < 5; ++s) g_slot[s] = 8, g_pair[s] = same ? 0 : s;
            u32 at[5] = {0, 1, 2, 3, 4}, o = order;
            for (u32 i = 0; i < 5; ++i) std::swap(at[i], at[i + o % (5 - i)]), o /= 5 - i;
            uint64_t late = 0;
            for (u32 frame = 0; frame < 60; ++frame, ++g_frame) {
              if (frame == 10) late = g_spec_table_made;
              for (u32 i = 0; i < 5; ++i)
                if (at[i] < count && (frame || at[i] != 1))  // (one of them comes a frame later)
                  for (int twice = 0; twice < 2; ++twice) {
                    const u32 words = moving && at[i] == 0 ? 100 + frame : 5 + at[i];
                    if ((objects ? DrawObject(at[i], words, 1) : Draw(at[i], words, 1)) != Answer(at[i], words, 1)) { std::printf("FAIL: another's answers\n"); return bad + 1; }
                  }
            }
            late = g_spec_table_made - late;
            // (five that are all drawn in each frame: two of them go by turns, the other three stay)
            most = std::max(most, count == 5 ? late : 0);
            if (count == 5 ? late > (moving ? 150u : 100u) : late != (moving ? 50u : 0u)) {
              if (++bad < 6) std::printf("FAIL: %u states of %s shaders in a slot%s, order %u, objects %d: %llu made in 50 frames\n", count, same ? "the same" : "other",
                                         moving ? ", one of them moving" : "", order, objects, (unsigned long long)late);
            }
          }
  std::printf("two to five in a slot: %d wrong, %llu made in 50 frames for five at most\n", bad, (unsigned long long)most);
  return bad;
}
int main() {
  g_key_renut_spec_places = true;
  int bad = Places();
  g_key_renut_spec_places = false;
  ForgetAll();
  uint64_t all[2] = {};
  for (int one = 0; one < 2; ++one) {
    banjo::renut_gpu::g_ab_off_plain = one ? 1245 : 0;
    std::mt19937 r(7);
    uint64_t wrong = 0;
    for (int run = 0; run < 300; ++run) {
      Forget();
      for (auto &s : g_slot) s = r() % kSpecTable;
      uint64_t dims = 1;
      for (u32 frame = 0; frame < 60; ++frame)
        for (u32 n = 0; n < 80; ++n) {
          if (r() % 1500 == 0) ++dims;
          const u32 state = r() % 40, words = state < 3 ? frame : state < 8 ? r() % 2 : 5;
          wrong += Draw(state, words, dims) != Answer(state, words, dims);
        }
      all[one] += g_spec_table_made;
    }
    if (wrong) { std::printf("%llu draws with another's answers\n", (unsigned long long)wrong); ++bad; }
  }
  std::printf("made: %llu with two ways, %llu with one\n", (unsigned long long)all[0], (unsigned long long)all[1]);
  if (all[0] >= all[1]) { std::printf("FAIL: not fewer\n"); ++bad; }
  uint64_t made[2][2];
  for (int one = 0; one < 2; ++one)
    for (int beside = 0; beside < 2; ++beside) {
      banjo::renut_gpu::g_ab_off_plain = one ? 1245 : 0;
      Forget();
      g_slot[0] = 10; g_slot[1] = beside ? 11 : 10; g_slot[2] = 99;
      for (u32 frame = 0; frame < 100; ++frame) { Draw(0, 5, 1); Draw(2, 5, 1); Draw(1, beside ? frame : 6, 1); }
      made[one][beside] = g_spec_table_made;
    }
  std::printf("two in a slot: %llu made (one way %llu); beside one that changes: %llu (one way %llu)\n", (unsigned long long)made[0][0],
              (unsigned long long)made[1][0], (unsigned long long)made[0][1], (unsigned long long)made[1][1]);
  if (made[0][0] != 3 || made[1][0] != 201) { std::printf("FAIL: two states in a slot\n"); ++bad; }
  if (made[0][1] != 102 || made[1][1] != 102) { std::printf("FAIL: a steady state beside one that changes\n"); ++bad; }
  return bad;
}
'''


def cut(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


def main():
    draw = DRAW.read_text(encoding='utf-8', errors='replace').replace('\r\n', '\n')
    clang = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
    place = cut(draw, '[[gnu::noinline]] SpecKeep *SpecTablePlace(', '\n}\n') + '\n}\n'
    other = (place + cut(draw, '[[gnu::noinline]] SpecKeep *SpecTableOther(', '\n}\n') + '\n}\n').replace('static const bool', 'const bool')
    use = cut(draw, '    SpecKeep *o = &SpecTableSlot(', '    g_spec_cur = sk_ptr;')
    bad = 0
    for text, what in (('sk_ptr', 'SpecTableOther(o, sk_ptr, sk_ask, sc, found)'), ('used', 'o->used = ++g_spec_uses;')):
        if what not in use:
            print('FAIL: the use of the table has no', text); bad += 1
    if len(re.findall(r'SpecTableOther\(', draw)) != 2 or len(re.findall(r'SpecTablePlace\(', draw)) != 2:
        print('FAIL: SpecTableOther used somewhere else'); bad += 1
    if 'constexpr u32 kSpecTable = 512;' not in draw or '>> (64 - std::countr_zero(kSpecTable))];' not in draw:
        print('FAIL: the table is another size'); bad += 1
    with tempfile.TemporaryDirectory() as d:
        broken = [('words', 'SpecKeepHolds(*p, a) && SpecInputsSame(*p, sc)', 'SpecKeepHolds(*p, a)', "another's answers"),
                  ('words of a place', 'SpecKeepHolds(*k, a) ? SpecInputsSame(*k, sc)', 'SpecKeepHolds(*k, a) ? true', "another's answers"),
                  ('made over ones of this frame', ' && k->made_frame != frame', '', 'FAIL'),
                  ('made over ones found again', 'k->used_frame == k->made_frame && ', '', 'FAIL'),
                  ('its use not noted', 'k->used_frame = frame;', '', 'FAIL'),
                  ('made over another\'s', 'own ? own : idle ? idle : home', 'idle ? idle : home', 'FAIL'),
                  ('empty places left', 'uint16_t(frame - k->used_frame) : ~0u;', 'uint16_t(frame - k->used_frame) : 0u;', 'FAIL'),
                  ('always its own slot', 'own ? own : idle ? idle : home', 'own ? own : home', 'FAIL')]
        for _, was, _, _ in broken:
            if other.count(was) != 1:
                print('FAIL: not to be broken here:', was); bad += 1
        for name, piece, sign in [('real', other, '')] + [(n, other.replace(was, now), sign) for n, was, now, sign in broken]:
            c, exe = pathlib.Path(d) / (name + '.cpp'), pathlib.Path(d) / (name + '.exe')
            c.write_text(CPP.replace('//OTHER', piece).replace('//USE', use), encoding='utf-8')
            subprocess.run([clang, '-std=c++20', '-O2', '-static', str(c), '-o', str(exe)], check=True)
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=100)
            print(name + ':', r.stdout.strip().replace('\n', '; ')[:600])
            if name == 'real':
                bad += r.returncode != 0
            elif sign not in r.stdout:
                print('FAIL: not noticed'); bad += 1
    print('ok' if not bad else '%d faults' % bad)
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
