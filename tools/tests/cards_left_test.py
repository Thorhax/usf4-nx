"""The store cards' check (render/draw.cpp PagesCleanImpl and what it calls, as they stand in the file), run against a model of the memory: random stores, checks
and kicks. A range said to be clean had no store since the interval it was proven in; one without a store since then, nor one found late, is said to be clean; and behind
a no every page with a store since the proof, the one in front of the range too, has a serial that says so (SameAsProven hashes by them; ProveWrittenCopy does not read the cards again); and with
tt_cards_left_quick or without the answers of a check are the same on the same state.
Needs clang++ (C:/devkitPro/msys2/clang64/bin or the PATH)."""
import os, re, shutil, subprocess, sys, tempfile
R = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
S = open(os.path.join(R, 'app/src/renut_engine/gpu/render/draw.cpp'), encoding='utf-8').read()


def body(head, nth=0):
    """the text from 'head' to the brace that closes it"""
    i = -1
    for _ in range(nth + 1):
        i = S.index(head, i + 1)
    j = S.index('{', i)
    d = 0
    for k in range(j, len(S)):
        d += (S[k] == '{') - (S[k] == '}')
        if d == 0:
            return S[i:k + 1]


parts = [body('inline u32 PageOfCard(u32 c)'), body('inline void CardSetClean(u8 *card)'), body('void CardGroupSet(u8 *cards, u32 g, u32 serial)'),
         body('bool CardGroupsClean(u8 *cards, u32 first, u32 last, u32 serial)'), body('bool PagesCleanCards(u8 *cards'),
         body('bool PageSerialsOlder(u32 first, u32 last, u32 pr)'), 'bool PagesCleanLong(const u8 *data, size_t bytes, uint64_t proven);',
         re.search(r'constexpr u32 kCardLeftSweep = \d+;', S)[0], body('bool PagesCleanLeft(u32 first'),
         body('bool PagesCleanImpl(const u8 *data, size_t bytes, uint64_t proven) {'), body('bool PagesCleanLong(const u8 *data, size_t bytes, uint64_t proven) {')]
code = '\n'.join(parts).replace('::banjo::renut_gpu::g_draw_switches.w[::banjo::renut_gpu::kDwPagesClean]', 'g_word')
code = re.sub(r'RENUT_DRAW_SWITCH_LOCAL\([^;{]*?\)\)\)', 'true)', code)
enum = re.search(r'enum : uint64_t \{ kPcMade = 1.*?\};', S, re.S)[0]
wait = re.search(r'constexpr u32 kCardGroupWait = \d+;', S)[0]
H = r'''
#define __SWITCH__ 1
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <random>
#include <vector>
typedef uint8_t u8; typedef uint32_t u32;
#include "renut_engine/gpu/render/card_group_quick.h"
#include "renut_engine/gpu/render/card_group_spans.h"
using namespace renut::gpu;
#undef __SWITCH__
#define __SWITCH__ 1
namespace sasrt::gpu_round { enum { kRt2PagesTail }; inline bool On(int) { return true; } inline void Count(int) {} }
struct State { u8 cards[0x100000]; u8 groups[0x4000]; u32 page[0x20000], page16[0x2000], page256[0x200], set_at[0x4000]; };
static std::unique_ptr<State> now_state(new State()), kept_state(new State());
static u8 *const window = static_cast<u8 *>(std::malloc(16)) , *const physical = window + (1ull << 33);
#define g_page_serial (now_state->page)
#define g_page_serial_group (now_state->page16)
#define g_page_serial_super (now_state->page256)
#define g_card_group_set_at (now_state->set_at)
static u8 *CardGroupBytes() { return now_state->groups; }
static u8 *StoreCards() { return now_state->cards; }
struct { const u8 *physical; u8 *window; uint64_t answered; } g_card_quick{physical, nullptr, 0};
static u32 PhysicalOf(const u8 *data, const u8 *) { return u32(data - physical); }
static uint64_t g_flush_serial = 1000, g_word;
static uint64_t g_card_group_ranges, g_card_group_sets, g_card_group_written, g_card_group_left, g_card_group_left_quick, g_card_diag[9];
static u32 g_card_samples[8], g_card_sample_count;
static uint64_t PagesCleanWordMake() { return g_word; }
constexpr u8 kCardClean = 1;
constexpr bool renut_card_group_direct_spans = true;
#define REXCVAR_GET(x) x
#define RENUT_KEEP_TURNS 1
'''
T = r'''
static void Store(u32 page, u32 view) {  // a guest store's mark: the card, then its group
  const u32 card = view == 0 ? 0xA0000u + page : view == 1 ? 0xC0000u + page : view == 2 ? (page ? 0xE0000u + page - 1u : 0xA0000u) : (page < 0x1000u ? 0x7F000u + page : 0xA0000u + page);
  now_state->cards[card] &= 2; now_state->groups[card >> 6] = 0;
}
int main() {
  g_card_quick.window = StoreCards();
  std::memset(now_state->cards, 1, sizeof(now_state->cards)); std::memset(now_state->groups, 1, sizeof(now_state->groups));
  for (u32 i = 0; i < 0x100000; i += 37) now_state->cards[i] = 3;  // (bit 1 is the guard's)
  std::mt19937 rng(11);
  std::vector<uint64_t> stored(0x20000, 0), found(0x20000, 0);  // the interval of each page's last store; the last one it was found written in
  std::vector<int> stored_at(0x20000, -1);  // the step of its last store
  struct Range { u32 at, bytes; uint64_t proven; int proven_at = -1; };
  std::vector<Range> ranges;
  const u32 places[] = {0u, 0x1000u, 0x3F000u, 0x40000u, 0xFFE000u, 0x1000000u, 0x5000000u, 0x5040000u, 0x1FDFF000u, 0x1FFF0000u};
  for (int i = 0; i < 400; ++i) {
    const u32 at = places[rng() % 10] + rng() % 0x60000u, bytes = 1u + rng() % ((i % 8) ? 30000u : 3000000u);
    if (uint64_t(at) + bytes <= 0x20000000u) ranges.push_back({at, bytes, g_flush_serial});
  }
  const uint64_t base = kPcMade | kPcCardGroups | kPcSerialGroups | kPcSerialSupers | kPcQuick;
  uint64_t clean = 0, written = 0, wrong = 0, late = 0, behind = 0;
  for (int step = 0; step < 600000; ++step) {
    const u32 what = rng() % 16;
    if (what == 0) { ++g_flush_serial; continue; }
    if (what < 4) {  // stores: mostly to a few pages beside the ranges
      const Range &r = ranges[rng() % ((what == 1) ? ranges.size() : 12)];
      const u32 page = std::min(0x1FFFFu, (r.at >> 12) + rng() % 9);
      Store(page, rng() % 4); stored[page] = g_flush_serial; stored_at[page] = step;
      continue;
    }
    Range &r = ranges[rng() % ranges.size()];
    const u32 own = r.at >> 12, first = own ? own - 1 : 0, last = (r.at + r.bytes - 1) >> 12;
    bool any = false, none = true;
    for (u32 p = first; p <= last; ++p) any |= stored[p] > r.proven, none &= stored[p] < r.proven && now_state->page[p] < r.proven;
    std::memcpy(kept_state.get(), now_state.get(), sizeof(State));
    g_word = base;
    const bool before = PagesCleanImpl(physical + r.at, r.bytes, r.proven);
    std::swap(now_state, kept_state);
    g_card_quick.window = StoreCards();
    g_word = base | kPcLeft;
    const bool answer = PagesCleanImpl(physical + r.at, r.bytes, r.proven);
    if (answer != before || (answer && any) || (!answer && none)) {
      if (wrong++ < 10) std::printf("WRONG step %d: %X+%X proven %llu: %d, before %d, stored since %d, none %d\n", step, r.at, r.bytes, (unsigned long long)r.proven, answer, before, any, none);
    }
    for (u32 p = first; p <= last; ++p) {  // (exact, by the order of the steps: a store behind the proof in its own interval too)
      if (stored_at[p] <= r.proven_at) continue;
      ++behind;
      const bool says = now_state->page[p] >= r.proven;
      if ((answer || !says) && wrong++ < 10) std::printf("WRONG step %d: page %X was stored to at step %d, proven at %d: answer %d, serial %u of %llu\n", step, p, stored_at[p], r.proven_at, answer, now_state->page[p], (unsigned long long)r.proven);
    }
    late += !answer && !any;
    if (answer) ++clean; else ++written;
    r.proven_at = step;
    r.proven = g_flush_serial;  // (proven anew: by the cards, or by the hash that follows a no)
  }
  const bool reached = clean > 10000 && written > 10000 && g_card_group_left_quick > 10000 && g_card_group_sets > 100 && behind > 10000;
  std::printf("%llu clean, %llu not (%llu of them found late), %llu by their cards at once, %llu groups set, %llu pages stored to since their proof: %s\n", (unsigned long long)clean, (unsigned long long)written, (unsigned long long)late,
              (unsigned long long)g_card_group_left_quick, (unsigned long long)g_card_group_sets, (unsigned long long)behind, wrong ? "WRONG" : reached ? "ok" : "WRONG: the cases do not reach everything");
  return wrong || !reached;
}
'''
cxx = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
with tempfile.TemporaryDirectory() as d:
    src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
    open(src, 'w', encoding='utf-8').write(H + wait + '\n' + enum + '\n' + code + T)
    env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
    r = subprocess.run([cxx, '-std=c++20', '-O2', '-static', '-w', '-I', os.path.join(R, 'app/src'), src, '-o', exe], capture_output=True, text=True, env=env)
    if r.returncode:
        sys.exit('WRONG does not compile\n' + r.stderr[:3000])
    r = subprocess.run([exe], capture_output=True, text=True, env=env)
    print('cards_left_test:', r.stdout.strip())
    sys.exit(r.returncode)
