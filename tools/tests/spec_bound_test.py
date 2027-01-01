#!/usr/bin/env python3
"""tt_spec_bound_entries: the kept spec answers of a vertex shader with bound fetches stand while its bound fetch words do.

FetchSpecWords (what makes them) and SpecBoundSame (what compares them) are cut out of render/draw.cpp and run over random blocks: right behind
their making the kept words are the block's, and after any change they are said to be so just when words made anew are equal. With the key off
the compare fails behind the making (what was wrong: a type word of 1 for an entry the draw has not, 0 in the compare).

    python tools/tests/spec_bound_test.py        (needs a host C++ compiler; skipped without)
"""
import os, pathlib, re, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RENDER = ROOT / 'app/src/renut_engine/gpu/render'
CPP = r"""
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include "bound_words.h"
using namespace renut::gpu;
using u8 = uint8_t; using u32 = uint32_t;
bool g_new = true, g_round = true, g_fetch_spec = true;
constexpr int renut_fetch_spec_slots = SLOTS;
bool Key(const char *n) { return !std::strcmp(n, "tt_spec_bound_entries") ? g_new : true; }
#define REXCVAR_DEFINE_BOOL(...) struct Unused
#define REXCVAR_GET(x) KEY_##x
#define KEY_tt_spec_bound_entries g_new
#define KEY_vivapinata_shader_round true
#define KEY_ssasr_gpu_vfetch_index true
#define KEY_ssasr_gpu_vfetch_layout true
#define KEY_ssasr_gpu_vfetch_order true
#define KEY_ssasr_gpu_vfetch_order_select true
#define KEY_ssasr_gpu_vfetch_types_hi true
#define KEY_renut_fetch_spec_slots renut_fetch_spec_slots
namespace rex { template <typename F> bool LatchedFlag(std::atomic<signed char> &, F ask) { return ask(); } }
namespace banjo::renut_gpu { int g_ab_off_plain = 0; bool TtAbOn(int n) { return g_ab_off_plain < 100000 || (g_ab_off_plain != 100000 && g_ab_off_plain != n && g_ab_off_plain != n / 100 * 100); } bool FetchSpecOn() { return g_fetch_spec; } }
bool IsDeko3DSw() { return true; }
template <size_t n> bool SameBytes(const void *a, const void *b) { return !std::memcmp(a, b, n); }
constexpr u32 kMaxBoundFetches = 16;
struct SharedConstants { u32 vertex_fetch_slots[96], tessellation[4], bound_fetch[16][4]; } g_draw_sc;
struct { u32 bound_entries = 0; } g_draw_sc_track;
struct ShaderRecord { bool bound_fetches; };
const ShaderRecord &DrawSummaryOf(const ShaderRecord &v) { return v; }
//PIECES
struct SpecKeep { bool bound_fetches, per_instance; int ab; uint16_t bound_entries; FetchSpec fetch; };
//SAME
int main() {
  std::mt19937 r(5);
  const ShaderRecord vs{true};
  unsigned stood = 0, moved = 0, wrong = 0, old_stood = 0;
  for (u32 n = 0; n < 400000; ++n) {
    SharedConstants &sc = g_draw_sc;
    u32 &set = g_draw_sc_track.bound_entries;
    const auto entry = [&](u32 k) { set |= 1u << k; const u32 e[4] = {64 + r() % 3, r() % 5, 6 + r() % 3, 0x41000000u | r() % 8}; std::memcpy(sc.bound_fetch[k], e, 16); };
    std::memset(&sc, 0, sizeof(sc)), set = 0;
    for (u32 &s : sc.vertex_fetch_slots) s = r();
    for (u32 k = 0; k < 16; ++k) if (r() % 4 == 0) entry(k);
    SpecKeep keep{true, r() % 9 == 0, r() % 7 ? 0 : int(83 + r() % 2 * 67 + r() % 2 * 158), 0, {}};
    keep.fetch = FetchSpecWords(sc, vs, keep.per_instance, keep.ab), keep.bound_entries = uint16_t(BoundEntriesOf(sc));
    wrong += !SpecBoundSame(keep, sc);
    g_new = false, old_stood += SpecBoundSame(keep, sc), g_new = true;
    if (r() % 2) entry(r() % 16);
    else if (r() % 2) { const u32 k = r() % 16; std::memset(sc.bound_fetch[k], 0, 16), set &= ~(1u << k); }
    else sc.vertex_fetch_slots[64 + r() % 3] ^= 1u << r() % 6;
    const FetchSpec now = FetchSpecWords(sc, vs, keep.per_instance, keep.ab);
    const bool is = !std::memcmp(now.bound, keep.fetch.bound, 64) && !std::memcmp(now.types_hi, keep.fetch.types_hi, 48), says = SpecBoundSame(keep, sc);
    wrong += says && !is;
    wrong += is && !says && set == keep.bound_entries;
    (says ? stood : moved)++;
  }
  std::printf("%u stood, %u moved, %u wrong; behind the making the compare with the key off holds %u of 400000 times\n", stood, moved, wrong, old_stood);
  return wrong != 0 || stood < 50000 || moved < 50000 || (SLOTS == 9 && old_stood > 100000);
}
"""


def cut(text, start, end='\n}\n'):
    assert text.count(start) == 1, (start, text.count(start))
    i = text.index(start)
    return text[i:text.index(end, i)] + end


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or \
        next((p for p in ('C:/devkitPro/msys2/clang64/bin/clang++.exe',) if os.path.exists(p)), None)
    draw = (RENDER / 'draw.cpp').read_text(encoding='utf-8')
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    pieces = cut(draw, 'struct FetchSpec {', '\n};\n') + ''.join(cut(draw, s) for s in (
        '[[gnu::always_inline]] inline u32 BoundHowOf(int ab_off) {', '[[gnu::always_inline]] inline u32 BoundEntriesOf(',
        '[[gnu::noinline]] void BoundSpecWords(', '[[gnu::always_inline]] inline u32 TypedFetchesOf(', 'FetchSpec FetchSpecWords('))
    same = cut(draw, '[[gnu::always_inline]] inline bool SpecBoundSame(')
    bad = 0
    # What makes the fetch words of a keep notes the entries they were made of.
    if draw.count('.bound_entries = uint16_t(BoundEntriesOf(sc));') + draw.count('->bound_entries = uint16_t(BoundEntriesOf(sc));') != 2 or \
            len(re.findall(r'(?:sk|sk_ptr|k)(?:\.|->)fetch = ', draw)) != 2:
        print('FAIL: a keep\'s fetch words are made at a place that does not note its entries')
        bad += 1
    with tempfile.TemporaryDirectory() as d:
        for slots in (9, 4):
            c, exe = pathlib.Path(d) / ('t%d.cpp' % slots), pathlib.Path(d) / ('t%d.exe' % slots)
            c.write_text(CPP.replace('//PIECES', pieces).replace('//SAME', same).replace('SLOTS', str(slots)), encoding='utf-8')
            r = subprocess.run([cxx, '-std=c++20', '-O2', '-static', '-w', '-I', str(RENDER), str(c), '-o', str(exe)], capture_output=True, text=True)
            if r.returncode:
                print('does not compile:\n', r.stderr[:3000])
                return 1
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=100)
            print('%d types:' % slots, r.stdout.strip())
            bad += r.returncode != 0
    print('FAILED' if bad else 'ALL OK')
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
