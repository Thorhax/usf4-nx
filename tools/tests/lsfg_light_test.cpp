// Port 1210 (fh1-nx, 2026-12-26): LSFG's light chain (renut_engine/gpu/backend/lsfg_light.h) on lsfg-deko3d's own graph: for
// both networks, every flow scale and every phase, the passes that stay see the texels the graph's order without the left
// out ones gives them; what they read from a left out pass is the first step's start alone; and a graph that is not
// the one the light form was made for is refused.
//   L=app/thirdparty/lsfg-deko3d
//   clang++ -std=c++20 -O1 -I app/src -I $L/include tools/tests/lsfg_light_test.cpp $L/src/image_graph.cpp \
//     $L/src/shader_set.cpp $L/src/schedule.cpp $L/src/error.cpp $L/src/pe_resources.cpp $L/src/sha256.cpp \
//     $L/src/spirv_module.cpp -o lsfg_light_test && ./lsfg_light_test
#include "renut_engine/gpu/backend/lsfg_light.h"

#if __has_include("renut_engine/gpu/backend/lsfg_rules.h")
#include "renut_engine/gpu/backend/lsfg_rules.h"  // port 1112: the menu's sizes and flow scales
#define HAVE_LSFG_RULES 1
#endif

#include <lsfg/backend/schedule.hpp>

#include <cmath>
#include <cstdio>
#include <set>
#include <string>

namespace order = renut::gpu::lsfg_order;
namespace light = renut::gpu::lsfg_light;
namespace graph = lsfg::graph;

int main() {
  int bad = 0;
  const auto fail = [&](const std::string &what) {
    std::printf("FAIL: %s\n", what.c_str());
    ++bad;
  };
  struct Flow {
    uint32_t numerator, denominator, kept, waits;
  };
  // The menu's three scales, then port 1112's fractions (36 % at 360 lines, 27 % at 480) and a scale smaller than a quarter.
  for (const bool performance : {true, false})
    for (const Flow flow : {Flow{1, 1, 51, 30}, Flow{1, 2, 42, 25}, Flow{1, 4, 33, 20}, Flow{9, 25, 42, 25}, Flow{27, 100, 42, 25},
                            Flow{1, 5, 33, 20}}) {
      graph::Config config;
      config.performance = performance;
      config.flow_numerator = flow.numerator;
      config.flow_denominator = flow.denominator;
      graph::Graph g;
      const std::string name = std::string(performance ? "performance" : "quality") + " flow " +
                               std::to_string(flow.numerator) + "/" + std::to_string(flow.denominator);
      if (!lsfg::succeeded(graph::build(config, g))) {
        fail(name + ": no graph");
        continue;
      }
      lsfg::backend::Schedule schedule;
      if (!lsfg::succeeded(lsfg::backend::schedule(g, schedule)) || !schedule.cycle) {
        fail(name + ": no schedule");
        continue;
      }
      if (schedule.warmup_frames == 0)
        fail(name + ": no frame before the first generated one");  // (the picture before is the last frame's)
      light::Plan plan;
      if (!light::MakePlan(g, plan)) {
        fail(name + ": refused: " + plan.why);
        continue;
      }
      if (plan.kept != flow.kept)
        fail(name + ": " + std::to_string(plan.kept) + " passes stay");
      std::set<std::string> kinds;
      for (uint32_t d = 0; d < g.dispatches.size(); ++d)
        if (!plan.skip[d])
          kinds.insert(std::string(light::PassName(g, d)));
      if (kinds.count("generate") || kinds.count("delta.0") || kinds.count("delta.5") || !kinds.count("mipmaps") ||
          !kinds.count("beta.0") || !kinds.count("beta.4") || !kinds.count("gamma.4") || !kinds.count("alpha.3"))
        fail(name + ": the wrong kinds of passes stay");
      if (g.images[plan.motion].format != uint8_t(graph::Format::rgba16f))
        fail(name + ": the motion field is no 16-bit float image");
      uint32_t waits = 0;
      for (uint32_t phase = 0; phase < schedule.cycle; ++phase) {
        std::vector<order::Step> steps;
        const std::string at = name + ": phase " + std::to_string(phase);
        if (!order::Waves(g, phase, steps, &plan.skip) || !order::SameResult(g, phase, steps, true, &plan.skip)) {
          fail(at + ": other texels than the graph's order without the left out passes");
          continue;
        }
        waits = std::max(waits, order::Waits(steps));
        if (order::SameResult(g, phase, steps))
          fail(at + ": passes for the whole chain");
        // The check notices a wait taken out, wherever it is, and a left out pass put back in.
        for (size_t i = 1; i < steps.size(); ++i)
          if (steps[i].wait) {
            std::vector<order::Step> broken = steps;
            broken[i].wait = broken[i].invalidate = false;
            if (order::SameResult(g, phase, broken, true, &plan.skip))
              fail(at + ": the wait before step " + std::to_string(i) + " is not needed, or its loss goes unnoticed");
          }
        std::vector<order::Step> more = steps;
        more.back().dispatch = uint32_t(g.dispatches.size() - 1);
        if (order::SameResult(g, phase, more, true, &plan.skip))
          fail(at + ": a left out pass among the steps went unnoticed");
      }
      if (waits != flow.waits)
        fail(name + ": " + std::to_string(waits) + " waits");
      const auto k = light::Constants(config, 1920, 1080, 1280, 720);
      const float unit = float(flow.denominator) / float(flow.numerator);
      if (std::fabs(k[0] * 1920 - 1) > 1e-6f || std::fabs(k[1] * 1080 - 1) > 1e-6f || std::fabs(k[2] * 1280 - unit) > 1e-5f ||
          std::fabs(k[3] * 720 - unit) > 1e-5f)
        fail(name + ": the blend's constants");
      std::printf("%-28s %u of %zu passes, %u waits, cycle %u, warmup %u\n", name.c_str(), plan.kept, g.dispatches.size(), waits,
                  schedule.cycle, schedule.warmup_frames);

      // Graphs that are not this one.
      const auto refused = [&](const char *what, auto &&change) {
        graph::Graph other = g;
        change(other);
        light::Plan p;
        if (light::MakePlan(other, p) || !p.skip.empty() || !*p.why)
          fail(name + ": taken: " + what);
      };
      const auto bindings = [](graph::Graph &x, uint32_t dispatch, uint32_t variant) {
        return x.bindings.data() + x.variants[x.dispatches[dispatch].variant_first + variant].binding_first;
      };
      const uint32_t last = uint32_t(g.dispatches.size() - 1);
      refused("two generated frames", [](graph::Graph &x) { x.config.generated_frames = 2; });
      refused("another last pass", [&](graph::Graph &x) { std::swap(x.dispatches[last], x.dispatches[last - 1]); });
      refused("the blend with its two pictures the other way", [&](graph::Graph &x) {
        std::swap(bindings(x, last, 0)[0], bindings(x, last, 0)[1]);
      });
      refused("the blend with its motion elsewhere", [&](graph::Graph &x) {
        std::swap(bindings(x, last, 1)[2], bindings(x, last, 1)[3]);
      });
      refused("a pass that stays reading what a left out one makes", [&](graph::Graph &x) {
        for (uint32_t d = 0; d < last; ++d)
          if (light::PassName(x, d) == "beta.4")
            bindings(x, d, 0)[0] = bindings(x, last, 0)[3];  // the second motion field
      });
      refused("a pass that stays reading the motion field", [&](graph::Graph &x) {
        for (uint32_t d = 0; d < last; ++d)
          if (light::PassName(x, d) == "alpha.1" && !plan.skip[d])
            bindings(x, d, 0)[0] = plan.motion;
      });
      refused("tables cut short", [](graph::Graph &x) { x.bindings.resize(x.bindings.size() / 2); });
    }
#if HAVE_LSFG_RULES
  // It is on by default, so: every output, frame size and motion detail the game menu offers, and every size a toml can
  // name, on both networks, has a light chain, and a motion field with texels in it and the output's shape.
  {
    namespace rules = renut::gpu::lsfg_rules;
    uint32_t settings = 0;
    std::set<std::string> flows;
    for (const auto [ow, oh] : {rules::Size{1280, 720}, rules::Size{1920, 1080}, rules::Size{1600, 900}})
      for (uint32_t lines = 360; lines <= 1080; lines += 4)
        for (uint32_t divisor = 1; divisor <= 4; ++divisor)
          for (const bool performance : {true, false}) {
            const rules::Settings s = rules::SettingsFor(ow, oh, lines, divisor, performance);
            graph::Config config;
            config.performance = performance;
            config.flow_numerator = s.flow.numerator;
            config.flow_denominator = s.flow.denominator;
            const std::string name = std::to_string(ow) + "x" + std::to_string(oh) + " at " + std::to_string(s.size.width) + "x" +
                                     std::to_string(s.size.height) + " flow " + std::to_string(s.flow.numerator) + "/" +
                                     std::to_string(s.flow.denominator) + (performance ? " performance" : " quality");
            graph::Graph g;
            light::Plan plan;
            if (!lsfg::succeeded(graph::build(config, g)) || !light::MakePlan(g, plan)) {
              fail(name + ": no light chain: " + plan.why);
              continue;
            }
            const graph::Extent output{s.size.width, s.size.height}, flow = graph::flow_extent(config, output);
            const graph::Extent motion = graph::evaluate(g.images[plan.motion], output, flow);
            // A quarter of the motion search's own size (the whole chain's field has that size too), never below 128 / 4
            // lines (port 1112's least): 80x45 for the menu's quarter of 1280x720.
            const auto quarter = [](uint32_t a, uint32_t b) { return b * 4 + 4 > a && b * 4 < a + 4; };
            if (motion.width < 32 || motion.height < 32 || !quarter(flow.width, motion.width) ||
                !quarter(flow.height, motion.height))
              fail(name + ": a motion field of " + std::to_string(motion.width) + "x" + std::to_string(motion.height));
            // Half the output's width in the motion's unit is half of it again on the screen, whatever the sizes.
            const auto k = light::Constants(config, ow, oh, s.size.width, s.size.height);
            const float inverse = graph::constant_buffer(1, config).resolution_inverse_scale;
            if (std::fabs(k[2] * s.size.width - inverse) > 1e-4f || std::fabs(k[3] * s.size.height - inverse) > 1e-4f)
              fail(name + ": the blend's constants");
            ++settings;
            flows.insert(std::to_string(s.flow.numerator) + "/" + std::to_string(s.flow.denominator));
          }
    std::printf("the menu's and a toml's settings: %u, flow scales:", settings);
    for (const std::string &f : flows)
      std::printf(" %s", f.c_str());
    std::printf("\n");
  }
#endif
  // A skip list of another chain's length is refused.
  {
    graph::Graph g;
    (void)graph::build(graph::Config{}, g);
    const order::Skip skip(3, 0);
    std::vector<order::Step> steps;
    if (order::Waves(g, 0, steps, &skip) || order::SameResult(g, 0, steps, true, &skip))
      fail("a skip list of another length");
  }
  if (bad)
    return 1;
  std::printf("lsfg_light_test: OK\n");
  return 0;
}
