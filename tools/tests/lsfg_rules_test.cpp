// Ports 1112 and 1114 (2026-12-26): backend/lsfg_rules.h against lsfg-deko3d's own chain (graph::build, evaluate).
//  - every output, size and flow scale the game menu offers gives a chain with no empty level; with the plain divisor, 640x360 at
//    the quarter scale does not (the fault);
//  - a size and scale whose plain divisor works keeps it (what ran before runs the same);
//  - the settings' key: a different number for different settings, never 0.
//
// Build: L=app/thirdparty/lsfg-deko3d; clang++ -std=c++20 -O2 -static -I app/src -I $L/include tools/tests/lsfg_rules_test.cpp
//          $L/src/image_graph.cpp $L/src/shader_set.cpp $L/src/spirv_module.cpp $L/src/pe_resources.cpp -o lrt && ./lrt
#include "renut_engine/gpu/backend/lsfg_rules.h"

#include <lsfg/common/image_graph.hpp>

#include <cstdio>
#include <map>
#include <tuple>

namespace rules = renut::gpu::lsfg_rules;
namespace graph = lsfg::graph;

namespace {
int failures = 0;
void Check(bool ok, const char *what, uint32_t a = 0, uint32_t b = 0, uint32_t c = 0) {
  if (!ok) {
    std::printf("FAIL: %s (%u %u %u)\n", what, a, b, c);
    ++failures;
  }
}

// As backend::accept: every image of the chain has a texel at least.
bool ChainFits(rules::Size size, rules::Fraction flow, bool performance) {
  graph::Config config;
  config.performance = performance;
  config.generated_frames = 1;
  config.flow_numerator = flow.numerator;
  config.flow_denominator = flow.denominator;
  graph::Graph g;
  if (graph::build(config, g) != lsfg::ErrorCode::ok)
    return false;
  const graph::Extent output{size.width, size.height}, f = graph::flow_extent(config, output);
  for (const graph::ImageDesc &image : g.images) {
    const graph::Extent e = graph::evaluate(image, output, f);
    if (!e.width || !e.height)
      return false;
  }
  return true;
}
}  // namespace

int main() {
  Check(!ChainFits({640, 360}, {1, 4}, true), "640x360 at 1/4: the chain refuses it (the fault this is for)");
  std::map<uint64_t, std::tuple<uint32_t, uint32_t, uint32_t, uint32_t, bool>> keys;
  uint32_t changed = 0, kept = 0;
  for (const auto [ow, oh] : {rules::Size{1280, 720}, rules::Size{1920, 1080}, rules::Size{1600, 900}, rules::Size{960, 544}})
    for (uint32_t lines = 360; lines <= 1080; lines += 4)
      for (uint32_t divisor = 1; divisor <= 4; ++divisor)
        for (const bool performance : {true, false}) {
          const rules::Settings s = rules::SettingsFor(ow, oh, lines, divisor, performance);
          Check(s.size.width <= ow && s.size.height <= oh && s.size.height <= lines, "never above the output or the lines", ow, lines);
          const uint32_t asked = divisor >= 3 ? 4 : divisor;
          Check(s.flow.numerator && s.flow.numerator <= s.flow.denominator, "a fraction of the output", lines, divisor);
          const bool plain = ChainFits(s.size, {1, asked}, performance);
          if (plain) {
            Check(s.flow == rules::Fraction{1, asked}, "a scale that works is kept", s.size.height, asked);
            ++kept;
          } else {
            Check(s.flow.numerator * asked > s.flow.denominator, "a larger one where it does not", s.size.height, asked);
            ++changed;
          }
          Check(ChainFits(s.size, s.flow, performance), "the chain fits", s.size.width, s.size.height, divisor);
          const auto tuple = std::make_tuple(s.size.width, s.size.height, s.flow.numerator, s.flow.denominator, performance);
          const auto [at, fresh] = keys.emplace(s.Key(), tuple);
          Check(s.Key() != 0 && at->second == tuple, "one key, one set of settings", s.size.width, s.size.height);
          (void)fresh;
        }
  // The menu's handheld and docked rows, as said in the port's text.
  Check(rules::FlowFor(640, 360, 4) == rules::Fraction{9, 25}, "360 lines: 36 %");
  Check(rules::FlowFor(852, 480, 4) == rules::Fraction{27, 100}, "480 lines: 27 %");
  Check(rules::FlowFor(960, 540, 4) == rules::Fraction{1, 4}, "540 lines: a quarter");
  Check(rules::FlowFor(640, 360, 3) == rules::FlowFor(640, 360, 4) && rules::FlowFor(1280, 720, 2) == rules::Fraction{1, 2} &&
            rules::FlowFor(1280, 720, 1) == rules::Fraction{1, 1}, "the menu's other scales");
  Check(rules::FlowFor(100, 100, 4) == rules::Fraction{1, 1}, "too small for any scale: the whole output");
  std::printf("lsfg_rules_test: %s (%u settings kept their scale, %u needed a larger one, %zu keys)\n", failures ? "FAIL" : "PASS",
              kept, changed, keys.size());
  return failures != 0;
}
