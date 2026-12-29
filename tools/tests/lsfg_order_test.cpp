// LSFG GPU round (2026-12-17): the chain's dispatches in waves (renut_engine/gpu/backend/lsfg_order.h) give every
// dispatch the texels the graph's own order gives it, for every phase of every chain lsfg_present.cpp can build.
//   L=app/thirdparty/lsfg-deko3d
//   clang++ -std=c++20 -O1 -I app/src -I $L/include tools/tests/lsfg_order_test.cpp $L/src/image_graph.cpp \
//     $L/src/shader_set.cpp $L/src/schedule.cpp $L/src/error.cpp $L/src/pe_resources.cpp $L/src/sha256.cpp \
//     $L/src/spirv_module.cpp -o lsfg_order_test && ./lsfg_order_test
#include "renut_engine/gpu/backend/lsfg_order.h"

#include <lsfg/backend/schedule.hpp>
#include <lsfg/common/shader_set.hpp>

#include <cstdio>
#include <string>

namespace order = renut::gpu::lsfg_order;
namespace graph = lsfg::graph;

int main() {
  int bad = 0;
  const auto fail = [&](const std::string &what) {
    std::printf("FAIL: %s\n", what.c_str());
    ++bad;
  };
  for (const bool performance : {true, false})
    for (const uint32_t generated : {1u, 2u, 3u})
      for (const uint32_t flow : {1u, 2u, 4u}) {
        graph::Config config;
        config.performance = performance;
        config.generated_frames = generated;
        config.flow_denominator = flow;
        graph::Graph g;
        const std::string name = std::string(performance ? "performance" : "quality") + " x" +
                                 std::to_string(generated + 1) + " flow 1/" + std::to_string(flow);
        if (!lsfg::succeeded(graph::build(config, g))) {
          fail(name + ": no graph");
          continue;
        }
        lsfg::backend::Schedule schedule;
        if (!lsfg::succeeded(lsfg::backend::schedule(g, schedule)) || schedule.cycle == 0) {
          fail(name + ": no schedule");
          continue;
        }
        uint32_t waits_graph = 0, waits_waves = 0, loose = 0;
        for (uint32_t phase = 0; phase < schedule.cycle; ++phase) {
          std::vector<order::Step> plain, waves;
          if (!order::GraphOrder(g, phase, plain) || !order::Waves(g, phase, waves)) {
            fail(name + ": phase " + std::to_string(phase) + " not ordered");
            continue;
          }
          // The graph's own order by its own rule: the reference must pass its own test (the texture cache aside).
          if (!order::SameResult(g, phase, plain, false))
            fail(name + ": phase " + std::to_string(phase) + ": the graph's own order fails the check");
          loose += !order::SameResult(g, phase, plain, true);
          if (!order::SameResult(g, phase, waves))
            fail(name + ": phase " + std::to_string(phase) + ": the waves differ from the graph's order");
          if (order::Waits(waves) > order::Waits(plain))
            fail(name + ": phase " + std::to_string(phase) + ": more waits than the graph's order");
          if (waves.empty() || waves.front().wait)
            fail(name + ": phase " + std::to_string(phase) + ": a wait before the first dispatch");
          waits_graph = std::max(waits_graph, order::Waits(plain));
          waits_waves = std::max(waits_waves, order::Waits(waves));
        }
        std::printf("%-28s %3zu dispatches, cycle %u: %u waits in the graph's order, %u in waves%s\n", name.c_str(),
                    g.dispatches.size(), schedule.cycle, waits_graph, waits_waves,
                    loose ? " (the graph order's own waits leave a stale texture cache possible)" : "");
        // The check itself must catch a broken order: two dependent dispatches swapped, and a wait taken out.
        std::vector<order::Step> waves;
        (void)order::Waves(g, 0, waves);
        {
          std::vector<order::Step> broken = waves;
          size_t at = 0;
          for (size_t i = 1; i < broken.size(); ++i)
            if (broken[i].wait) {
              at = i;
              break;
            }
          if (at) {
            broken[at].wait = broken[at].invalidate = false;  // the second wave joins the first
            if (order::SameResult(g, 0, broken))
              fail(name + ": a missing wait went unnoticed");
          }
        }
        {
          std::vector<order::Step> broken;
          (void)order::GraphOrder(g, 0, broken);
          std::swap(broken[0].dispatch, broken[1].dispatch);  // alpha.0 before the mip levels it samples
          for (auto &s : broken)
            s.wait = s.invalidate = true;
          broken[0].wait = broken[0].invalidate = false;
          if (order::SameResult(g, 0, broken))
            fail(name + ": a swapped pair went unnoticed");
        }
      }
  // A graph whose tables are cut short is refused, not read past its end.
  {
    graph::Config config;
    config.performance = true;
    graph::Graph g;
    (void)graph::build(config, g);
    g.bindings.resize(g.bindings.size() / 2);
    std::vector<order::Step> steps;
    if (order::Waves(g, 0, steps) || !steps.empty())
      fail("a cut graph was ordered");
    if (order::GraphOrder(g, 0, steps) || !steps.empty())
      fail("a cut graph was ordered (the graph's order)");
  }
  if (bad)
    return 1;
  std::printf("lsfg_order_test: OK\n");
  return 0;
}
