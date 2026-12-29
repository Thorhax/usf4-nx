#!/usr/bin/env python3
"""Port 1620, second part: the walk for idle render targets (render/surfaces.cpp RetireIdleTargetsNowLocked) skipped while its last answer
stands. The renderer's own text of it over targets made, used, taken as the interface's and released at random, with changes of scale and
short memory: a run where the walk is always made and a run where its answer is kept must release the same targets in the same frames.

    python tools/tests/idle_targets_test.py [--mutants]"""
import sys

import handover_share_test as h

SKIP = '  if (!emergency && g_sasrt_frames < next_due && now == last) [[likely]]\n    return;\n'
PRELUDE = r'''
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <limits>
#include <memory>
#include <random>
#include <unordered_map>
#include <vector>
#define RGPU_INFO(...) ((void)0)
#define REXCVAR_GET(n) FLAGS_##n
static int FLAGS_sasrt_retire_stale_frames = 8, FLAGS_sasrt_retire_current_idle_frames = 90; static bool FLAGS_sasrt_retire_stale_sets = true, FLAGS_renut_dynamic_keep_sets = true;
namespace rex { template <class F> bool LatchedFlag(std::atomic<int8_t> &, F f) { return f(); } template <class F> int32_t LatchedInt(std::atomic<int64_t> &, F f) { return f(); } }
namespace plume { enum class RenderFormat { A }; static uint32_t RenderFormatSize(RenderFormat) { return 4; } }
struct RenderScale { static constexpr uint32_t kHandheldCode = 4, kDockedCode = 6; uint32_t code = 0; static inline uint32_t ratio[8] = {4, 3, 6, 8, 5, 4, 7, 4}; uint32_t Size(uint32_t g) const { return g * ratio[code] / 4; } double Factor() const { return ratio[code] / 4.0; } bool operator==(const RenderScale &) const = default; };
struct HostSurface { RenderScale scale; uint32_t width = 1024, height = 512; int samples = 1; plume::RenderFormat format{}; std::unique_ptr<int> texture; uint64_t sasrt_used_frame = 0; int id = 0; };
static std::unordered_map<uint64_t, std::unique_ptr<HostSurface>> g_targets;
struct UiTarget { HostSurface *scene = nullptr; }; static UiTarget g_ui, g_ui_depth, g_ui_follow;
static RenderScale g_resolution_scale, g_ui_scale, g_prev_resolution_scale; static uint64_t g_sasrt_frames, g_sasrt_table_epoch, g_lookup_epoch, g_texture_table_epoch; static std::atomic<int> g_dynamic_active; static std::atomic<uint32_t> g_current_set_mb;
static bool g_low; namespace banjo::renut_gpu { static bool MemoryLow() { return g_low; } }
static uint64_t g_digest, g_walked, g_released; static bool g_kept;
static void RetireTarget(HostSurface &s) { ++g_sasrt_table_epoch; ++g_released; s.texture.reset(); g_digest = (g_digest ^ (s.id * 1000003ull + g_sasrt_frames)) * 0x100000001b3ull; for (UiTarget *u : {&g_ui, &g_ui_depth, &g_ui_follow}) if (u->scene == &s) u->scene = nullptr; }
'''
MAIN = r'''
static std::vector<uint64_t> Run(uint32_t seed, bool kept) {
  std::mt19937 r(seed); std::vector<uint64_t> out;
  g_kept = kept; decltype(g_targets)().swap(g_targets); g_current_set_mb = 0; g_ui = g_ui_depth = g_ui_follow = {}; g_digest = 1; g_low = false; g_dynamic_active = 0; g_resolution_scale = g_prev_resolution_scale = g_ui_scale = {}; RenderScale::ratio[4] = 5;
  g_sasrt_table_epoch += 1000; g_sasrt_frames = 1000;  // (the walk's own statics are another run's: no answer of theirs may stand)
  FLAGS_sasrt_retire_current_idle_frames = r() % 4 ? 90 : 0;
  const bool busy = r() % 4 == 0; int made = 0; std::unique_ptr<int> away;
  for (int f = 0; f < 1500; ++f) {
    ++g_sasrt_frames;
    const auto use = [&](uint64_t key) {
      auto &slot = g_targets[key];
      if (!slot) slot = std::make_unique<HostSurface>(), slot->id = ++made;
      if (!slot->texture) { slot->texture = std::make_unique<int>(1); slot->scale = g_resolution_scale; slot->width = 256 << r() % 4; ++g_sasrt_table_epoch; }
      slot->sasrt_used_frame = g_sasrt_frames; return slot.get();
    };
    for (uint64_t k = 0; k < 6; ++k) use(k | g_resolution_scale.code << 8);
    if (r() % (busy ? 20 : 400) == 0) use(6 + r() % 12 | uint64_t(g_resolution_scale.code) << 8);
    if (r() % (busy ? 60 : 700) == 0) { g_prev_resolution_scale = g_resolution_scale; g_resolution_scale.code = r() % 7; }
    if (r() % 40 == 0) { const uint64_t k = r() % 18 | uint64_t(g_resolution_scale.code) << 8; if (const auto it = g_targets.find(k); it != g_targets.end() && bool(it->second->texture) == !away) { std::swap(it->second->texture, away); ++g_lookup_epoch; } }  // its image exchanged for none, and back
    if (r() % 500 == 0) g_ui_scale.code = r() % 3;
    if (r() % 400 == 0) { RenderScale::ratio[4] = 4 + r() % 4; ++g_texture_table_epoch; }
    if (r() % 200 == 0) g_low = !g_low;
    if (r() % 200 == 0) g_dynamic_active = r() % 2;
    if (r() % 30 == 0) { UiTarget *u = r() % 3 == 0 ? &g_ui : r() % 2 ? &g_ui_depth : &g_ui_follow; u->scene = nullptr; if (r() % 2) for (auto &[k, s] : g_targets) if (s && s->texture && r() % 4 == 0) u->scene = s.get(); }
    const bool emergency = r() % 300 == 0;
    if (emergency || g_sasrt_frames % 10 == 0) RetireIdleTargetsNowLocked(emergency, 60);
    out.push_back(g_digest ^ uint64_t(g_current_set_mb.load()) << 40);
  }
  return out;
}
int main() {
  int wrong = 0; uint64_t walks[2] = {};
  for (uint32_t seed = 1; seed <= 600; ++seed) {
    std::vector<uint64_t> a, b;
    for (int k = 0; k < 2; ++k) { g_walked = 0; (k ? b : a) = Run(seed, k); walks[k] += g_walked; }
    if (a != b && ++wrong <= 5) std::printf("run %u: other targets released\n", seed);
  }
  std::printf("%llu walks, %llu with the kept answer, %llu targets released, %d runs wrong\n", (unsigned long long)walks[0], (unsigned long long)walks[1], (unsigned long long)g_released, wrong);
  if (walks[1] * 2 > walks[0] || g_released < 1000) ++wrong, std::printf("the kept answer hardly stands, or nothing was released\n");
  g_targets.clear();
  return wrong != 0;
}
'''
MUTANTS = [
    ('now == last)', 'true)'),
    ('now{g_sasrt_table_epoch, g_lookup_epoch, g_texture_table_epoch,', 'now{g_sasrt_table_epoch, g_lookup_epoch, 0,'),
    ('now{g_sasrt_table_epoch, g_lookup_epoch, g_texture_table_epoch,', 'now{0, g_lookup_epoch, g_texture_table_epoch,'),
    ('now{g_sasrt_table_epoch, g_lookup_epoch, g_texture_table_epoch,', 'now{g_sasrt_table_epoch, 0, g_texture_table_epoch,'),
    ('g_resolution_scale.code, g_ui_scale.code, g_prev_resolution_scale.code,', '0, g_ui_scale.code, g_prev_resolution_scale.code,'),
    ('g_resolution_scale.code, g_ui_scale.code, g_prev_resolution_scale.code,', 'g_resolution_scale.code, 0, g_prev_resolution_scale.code,'),
    ('stale_sets, low, drs_keep_on}', 'stale_sets, false, drs_keep_on}'),
    ('stale_sets, low, drs_keep_on}', 'stale_sets, low, false}'),
    ('      due = std::min(due, surface->sasrt_used_frame + uint64_t(limit));\n', ''),
    ('      due = 0;  // (as soon as it is no longer that one)\n', ''),
    ('  if (!emergency && g_sasrt_frames < next_due', '  if (g_sasrt_frames < next_due'),
]


def code(source):
    text = h.function(source, '[[gnu::noinline]] void RetireIdleTargetsNowLocked(')
    assert text.count('  uint64_t due = UINT64_MAX;\n') == 1
    text = text.replace('  if (!emergency && g_sasrt', '  if (g_kept && !emergency && g_sasrt').replace('  if (g_sasrt_frames < next_due', '  if (g_kept && g_sasrt_frames < next_due')
    return PRELUDE + text.replace('  uint64_t due = UINT64_MAX;\n', '  uint64_t due = UINT64_MAX;\n  ++g_walked;\n') + MAIN


def main():
    source = h.read('surfaces.cpp')
    assert source.count(SKIP) == 1
    status, out = h.program(code(source), {})
    print(out.strip()[:2000])
    if status:
        sys.exit('idle_targets_test: failed')
    if '--mutants' in sys.argv:
        for i, (a, b) in enumerate(MUTANTS):
            assert source.count(a) == 1, (i, source.count(a))
            status, out = h.program(code(source.replace(a, b)), {})
            print('mutant %d: %s' % (i, 'does not compile: ' + out[:300] if status == 2 else 'seen' if status else 'NOT SEEN'), flush=True)
    print('idle_targets_test: ok')


if __name__ == '__main__':
    main()
