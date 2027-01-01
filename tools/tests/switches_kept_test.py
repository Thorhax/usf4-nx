"""Port 1840 (backend/queued.cpp): the drawing thread's switches kept over a frame's end (RefreshAtSwap) against RefreshDrawHot at every frame,
which it was: the same words behind each of them while everything that can change in play changes at random (RefreshSees), with every other
switch of a run fixed, as they are latched; a change nobody told of is seen at the 64th frame, and at once with the verify, which then ends it.
And the list of names: whatever RefreshDrawHot asks is here as fixed once read, as an input of RefreshSees, or as something it sets. A new name
fails until it is said what it is. The functions are the program's own text. Needs a host C++ compiler (CXX, or clang++/g++); skipped without.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu/'

# Read once and the same from then on (each looked up: a LatchedFlag, a LatchedSwitch, a LatchedKey, a function's static or a struct filled as the
# game starts), or worked out from an A/B word alone.
FIXED = set('''REXCVAR_GET LatchedFlag On HookFastPathsOn DeltasNarrowOn DeltaPrefetchOn VerifyOn MarkCheckEvery H30AbOff UnmarkedAnyLatched StagingOn
    TwinOnLatched DeltasOn BindingSwitchesNow BindingResetOn DirectOn DirectAskAheadOn StackHeadersFastKey StackHeaderModeNow BeginsUsual
    DeferredChainOn SasrtKickNotesOn NarrowHowAsk g_narrow_how H N'''.split())
# RefreshSees has them, or reads the A/B words beside it.
INPUTS = {'g_ab_off_plain', 'g_marks_failed', 'g_layout_mismatch', 'g_layout_guard', 'g_tags_narrow'}
# What it sets (SwitchesNow has them), or does in every frame.
SETS = {'g_draw_hot', 'g_delta', 'DropUsualDraws', 'g_host_round', 'g_deferred_mutex', 'g_held_clears_mutex', 'g_setter_hot', 'SetKernelFastOff', 'DropUsualWay',
        'DropUnusualBeginWay', 'RefreshPushHot'}
WORDS = {'if', 'store', 'load', 'uint8_t', 'uint32_t', 'int8_t', 'bool', 'return', 'set', 'defined', 'RefreshDrawHot'}

TEST = r"""
#include <atomic>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string_view>
#include "rex/latched_switch.h"
#include "renut_engine/gpu/host30_ab.h"
using u8 = uint8_t;
using u32 = uint32_t;
int g_wrong = 0, g_warned = 0, g_asked = 0, g_pushes = 0;
void Check(bool ok, const char *what) {
  if (!ok && ++g_wrong < 10)
    std::printf("WRONG %s\n", what);
}
#define RGPU_WARN(...) (++g_warned)
unsigned g_seed = 0;
bool g_key = true, g_verify = false, g_hidden = false;  // ('hidden': a switch that is not as fixed as the program takes it for)
// A switch of this run: its usual value, now and then the other.
bool Fixed(std::string_view name, bool usual = true) {
  uint64_t h = 1469598103934665603u + g_seed * 1099511628211u;
  for (const char c : name)
    h = (h ^ u8(c)) * 1099511628211u;
  h ^= h >> 29, h *= 0xBF58476D1CE4E5B9u, h ^= h >> 32;
  return usual != (g_seed && h % 9 == 0);
}
bool Key(std::string_view name) { return name == "renut_switches_kept" ? g_key : name == "renut_draw_stream_verify" ? g_verify : Fixed(name); }
#define REXCVAR_GET(name) Key(#name)
namespace ssasr::host50 {
constexpr int H(int n) { return 100 + n; }
constexpr int N(int n) { return 300 + n; }
bool On(int n) { char s[8]; std::snprintf(s, sizeof(s), "%d", n); return ++g_asked, Fixed(s); }
bool VerifyOn() { return Fixed("verify", false) != g_hidden; }
int MarkCheckEvery() { return Fixed("every") ? 512 : 0; }
std::atomic<bool> g_marks_failed{false};
}  // namespace ssasr::host50
namespace banjo::renut_gpu { int g_ab_off_plain = 0; std::atomic<int> g_ab_off{0}; }
namespace rex::kernel {
enum : uint32_t { kKernelOffHandleWords = 16u, kKernelOffEventWords = 32u, kKernelOffWordWaits = 64u, kKernelOffWaitLists = 128u,
                  kKernelOffSemaphoreSleeps = 256u, kKernelOffStraightWaits = 512u };
struct { std::atomic<uint32_t> off{0}; } g_kernel_fast;
void SetKernelFastOff(uint32_t off) { g_kernel_fast.off = off; }
}  // namespace rex::kernel
namespace native {
bool g_tags_narrow = false;
constexpr uint8_t kRound3Blend = 1, kRound3SsFilter = 2, kRound3Viewport = 4, kRound3Scissor = 8, kRound3SurfaceInfo = 16, kRound3Predication = 32,
                  kRound3StreamWords = 64, kRound4ListLines = 16, kRound4AskDraw = 32, kRound4AskBinding = 64, kRound4AskRecords = 128,
                  kRound4AskStream = 1, kRound4AskGroups = 2;
struct { uint8_t round3 = 0, round4 = 0; } g_setter_hot;
}  // namespace native
namespace render_thread { bool DirectOn() { return Fixed("direct", false); } void RefreshPushHot() { ++g_pushes; } }
bool HookFastPathsOn() { return Fixed("paths"); }
bool DeltasNarrowOn() { return Fixed("narrow"); }
bool DeltaPrefetchOn() { return Fixed("prefetch") && banjo::renut_gpu::g_ab_off.load(std::memory_order_relaxed) != 84; }
bool UnmarkedAnyLatched() { return Fixed("unmarked", false); }
bool StagingOn() { return Fixed("staging", false); }
bool TwinOnLatched() { return Fixed("twin", false); }
bool DeltasOn() { return Fixed("deltas"); }
int8_t BindingSwitchesNow() { return int8_t(Fixed("binds") | Fixed("free") << 1); }
bool BindingResetOn() { return Fixed("reset"); }
bool DirectAskAheadOn() { return Fixed("ahead"); }
bool StackHeadersFastKey() { return Fixed("headers"); }
int StackHeaderModeNow() { return Fixed("mode") ? 2 : 3; }
bool DeferredChainOn() { return Fixed("chain", false); }
bool SasrtKickNotesOn() { return Fixed("kicks", false); }
enum : u8 { kNarrowKnown = 1, kNarrowOn = 2, kNarrowPoison = 4, kNarrowGroups = 8, kNarrowKept = 16 };
std::atomic<u8> g_narrow_how{0};
u8 NarrowHowAsk() { const u8 how = kNarrowKnown | kNarrowOn | kNarrowGroups | (Fixed("kept") ? kNarrowKept : 0); g_narrow_how = how; return how; }
@ROUND@
@HOT@
struct { std::atomic<bool> fast_{false}; } g_deferred_mutex, g_held_clears_mutex;
constexpr u32 kNoUsualDevice = 0;
struct DeltaChain {
  struct { std::atomic<bool> fast_{false}; } mutex;
  std::atomic<int8_t> skip_unmarked{0}, staging{-1}, skip_guard{0}, skip_twin{0}, deltas_on{-1}, ready_inline{0};
  bool guard_ready = false;
  std::atomic<u32> usual_va{0};
  std::atomic<u8> joins{0};
} g_delta;
@JOINBITS@
void DropUsualDraws() { g_delta.usual_va = kNoUsualDevice; }
void DropUsualWay() { DropUsualDraws(), g_delta.joins = 0; }
template <class T> T LoadWord(const std::atomic<T> &a) { return a.load(std::memory_order_relaxed); }
struct { uint32_t period = 1000; } g_layout_guard;
std::atomic<bool> g_layout_mismatch{false};
std::atomic<uint64_t> g_stream_checked{0}, g_stream_differ{0};
struct { std::atomic<uint64_t> way{0}; } g_waiting_image;
@BEGINS@
@DROP@
@REFRESH@
@KEEP@
int main(int argc, char **argv) {
  g_seed = unsigned(std::atoi(argv[1]));
  const int mode = std::atoi(argv[2]);  // 0: as in a game, 1: with the verify, 2: the key off
  g_verify = mode == 1, g_key = mode != 2;
  std::mt19937 rng(1840 + g_seed);
  int kept = 0, frames = 0, ways = 0, joins_kept = 0;
  const auto frame = [&](bool compare) {
    using namespace banjo::renut_gpu;
    const uint64_t way = rng() % 3 ? 0x1234 : 0;
    g_waiting_image.way = way;
    g_delta.usual_va = 7;
    const u8 joins = u8(rng() % 4);  // (port 1891)
    g_delta.joins = joins;
    const int left = g_switches_kept.left, warned = g_warned;
    const u32 sees = RefreshSees();
    const bool same = left && g_switches_kept.ab == g_ab_off_plain && g_switches_kept.ab_off == g_ab_off && g_switches_kept.sees == (sees | RefreshLeft());
    const int asked = g_asked, pushes = g_pushes;
    RefreshAtSwap();
    kept += g_asked == asked, ++frames;
    Check(g_ab_off_plain != 1270 || g_asked != asked, "the A/B's off half reads them all in every frame");
    Check(g_pushes == pushes + 1, "the push's line is made in every frame, once");
    Check(g_delta.usual_va == kNoUsualDevice, "the usual way is dropped in every frame");
    Check(g_delta.joins == (same && warned == g_warned && (joins & kJoinKept) ? joins : 0), "the joins by the marks stay with the switches, if their key says so");
    joins_kept += g_delta.joins != 0;
    if (!compare)
      return;
    const SwitchesSet is = SwitchesNow();
    Check(g_waiting_image.way == (g_host_round.begins_usual && g_ab_off_plain != 1134 ? way : 0), "the Begin way is dropped where it is not usual");
    ways += g_waiting_image.way != 0;
    RefreshDrawHot();
    const SwitchesSet want = SwitchesNow();
    Check(!std::memcmp(&is, &want, sizeof(is)), "the switches are what reading them all gives");
  };
  frame(true);
  for (int i = 0; i < 60000; ++i) {
    using namespace banjo::renut_gpu;
    if (rng() % 24 == 0)
      switch (rng() % 8) {
        case 0: {
          static constexpr int kTargets[] = {0, 606, 84, 695, 699, 712, 728, 745, 750, 1000, 1134, 1170, 1174, 1260, 646, 215, 1270, 1271, 1272};
          g_ab_off_plain = kTargets[rng() % std::size(kTargets)];
          g_ab_off = rng() % 4 ? g_ab_off_plain : kTargets[rng() % std::size(kTargets)];  // (one is stored before the other)
          break;
        }
        case 1: ssasr::host50::g_marks_failed = rng() % 2; break;
        case 2: g_layout_mismatch = rng() % 2; g_draw_hot.marked = g_draw_hot.marked && !g_layout_mismatch; break;
        case 3: g_draw_hot.marked = false; break;  // (DrawHotMarksFailed)
        case 4: g_delta.guard_ready = rng() % 4 != 0; break;
        case 5: g_layout_guard.period = rng() % 2 ? 0 : 500; break;
        case 6: g_delta.skip_guard = 0; break;  // (ForgetSnapshotDeltas)
        case 7: native::g_tags_narrow = rng() % 2; break;
      }
    frame(true);
  }
  Check(!g_warned && !g_stream_differ, "nothing for the verify to say");
  std::printf("seed %u mode %d: %d of %d frames kept, the Begin way in %d, %d looks\n", g_seed, mode, kept, frames, ways, int(g_stream_checked));
  Check(mode == 0 ? kept > frames * 6 / 10 && kept < frames : kept == 0, "how often the switches are kept");
  Check((mode == 1) == (g_stream_checked > 0), "the verify looks");
  Check((mode != 2) == (joins_kept > frames / 4), "the joins stay over most frames' ends, with the verify too");
  // A switch that changes although it is latched.
  banjo::renut_gpu::g_ab_off_plain = 0, banjo::renut_gpu::g_ab_off = 0, ssasr::host50::g_marks_failed = false, g_layout_mismatch = false;
  for (int i = 0; i < 70; ++i)
    frame(false);
  const SwitchesSet before = SwitchesNow();
  g_hidden = true;
  int behind = 0;
  for (; behind < 200; ++behind) {
    frame(false);
    const SwitchesSet now = SwitchesNow();
    if (std::memcmp(&before, &now, sizeof(now)))
      break;
  }
  Check(mode == 0 ? behind < 64 : behind == 0, "a change nobody told of is seen at the 64th frame at the latest, at once with the verify");
  Check(mode != 1 || (g_warned == 1 && g_switches_kept.failed), "the verify says so, once");
  if (mode == 1) {
    frame(false), frame(false);
    const auto looks = g_stream_checked.load();
    g_hidden = false;
    frame(false);
    Check(looks == g_stream_checked, "and nothing is kept any more");
  }
  return g_wrong != 0;
}
"""


def between(text, start, end, more=0):
    a = text.index(start)
    b = text.index(end, a)
    return text[a:b + more]


def main():
    text = open(GPU + 'backend/queued.cpp', encoding='utf-8').read()
    refresh = between(text, '[[gnu::cold, gnu::noinline]] void RefreshDrawHot() {', '\n}\n', 3)
    begins = between(text, 'bool BeginsUsual() {', '\n}\n', 3)
    code = re.sub(r'"[^"]*"', '', re.sub(r'//[^\n]*', '', refresh + begins))
    names = set(re.findall(r'\b([A-Za-z_]\w*)\s*\(', code)) | set(re.findall(r'\bg_\w+', code))
    new = sorted(n for n in names - FIXED - INPUTS - SETS - WORDS if not re.search(r'(?:auto|int|bool|int8_t)\s+(?:\w+ = \w+, )*%s\b' % n, code))
    if new:
        print('WRONG RefreshDrawHot reads what this test does not know: %s (port 1840 keeps its answers over a frame: say in RefreshSees, or here '
              'in FIXED, whether it can change while a game runs)' % ', '.join(new))
        return 1
    # A key is read once.
    for m in re.finditer(r'REXCVAR_GET\((\w+)\)', code):
        line = code[code.rindex(';', 0, m.start()) + 1:m.start()]
        if 'static const bool' not in line and 'LatchedFlag' not in line and 'return bool(' not in line[-14:]:
            print('WRONG RefreshDrawHot reads the key %s at every call' % m[1])
            return 1
    sees = between(text, 'inline u32 RefreshSees() {', '\n}\n', 3)
    for name in ('g_marks_failed', 'g_layout_mismatch', 'c.guard_ready', 'g_layout_guard.period', 'g_tags_narrow'):
        if name not in sees:
            print('WRONG RefreshSees does not look at %s' % name)
            return 1
    calls = [m.start() for m in re.finditer(r'^\s+Refresh(?:DrawHot|AtSwap)\(\);', text, re.M)]
    if text.count('  RefreshAtSwap();') != 1 or len(calls) != 4:  # (the Swap's; the verify's, the kept way's own and the first draw's)
        print('WRONG the calls: %d' % len(calls))
        return 1
    parts = {
        'JOINBITS': between(text, 'constexpr u8 kJoinMarks = ', '\n', 1),
        'ROUND': between(text, 'struct alignas(64) HostRoundFlags {', '\n};\n', 4) + 'HostRoundFlags g_host_round;\n',
        'HOT': between(text, 'struct alignas(64) DrawHot {', '\n};\n', 4) + 'DrawHot g_draw_hot;\n',
        'BEGINS': begins,
        'DROP': between(text, '[[gnu::always_inline]] inline void DropUnusualBeginWay() {', '\n}\n', 3),
        'REFRESH': refresh,
        'KEEP': between(text, 'constexpr u32 kSwitchesKeptFor = ', '[[gnu::always_inline]] inline const DrawHot &DrawHotNow() {'),
    }
    source = TEST
    for name, piece in parts.items():
        source = source.replace('@%s@' % name, piece)
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe', r'C:\Program Files\LLVM\bin\clang++.exe') if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    work = tempfile.mkdtemp(prefix='switches_kept_')
    try:
        path = os.path.join(work, 'test.cpp')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(source)
        exe = os.path.join(work, 'test.exe')
        done = subprocess.run([cxx, '-std=c++20', '-O1', '-w', '-I', ROOT + '/app/src', '-I', ROOT + '/sdk/include', path, '-o', exe,
                               *(['-static'] if os.name == 'nt' else [])], capture_output=True, text=True)
        if done.returncode:
            print(done.stderr[:4000])
            print('WRONG does not compile')
            return 1
        bad = 0
        for seed in range(12):
            for mode in range(3):
                ran = subprocess.run([exe, str(seed), str(mode)], capture_output=True, text=True, timeout=120)
                bad += ran.returncode != 0
                if ran.returncode or seed == 0:
                    print(ran.stdout, end='')
        print('FAILED' if bad else 'ALL OK')
        return bad != 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
