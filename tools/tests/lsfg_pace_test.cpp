// Port 2006 (scconv-nx and splatterhouse-nx, 2026-12-26): renut_lsfg_mode 4. (1) lsfg_pace.h's plans: even picture times at any rate, 60 images a
// second, a slow-down by the presents not kept, every real frame shown at the rate the game is held to. (2) lsfg_order.h's parts: a chain of one
// picture whose second stage runs once for each picture gives each the texels of a chain run for it alone, whole and light, both
// networks, every flow scale and phase; and a graph where that would not hold is refused.
//   L=app/thirdparty/lsfg-deko3d; clang++ -std=c++20 -O1 -I app/src -I $L/include tools/tests/lsfg_pace_test.cpp \
//     $L/src/image_graph.cpp $L/src/shader_set.cpp $L/src/schedule.cpp $L/src/error.cpp $L/src/pe_resources.cpp \
//     $L/src/sha256.cpp $L/src/spirv_module.cpp -o lsfg_pace_test && ./lsfg_pace_test
#include "renut_engine/gpu/backend/lsfg_light.h"
#include "renut_engine/gpu/backend/lsfg_pace.h"

#include <lsfg/backend/schedule.hpp>

#include <cstdio>
#include <vector>

namespace pace = renut::gpu::lsfg_pace;
namespace order = renut::gpu::lsfg_order;
namespace light = renut::gpu::lsfg_light;
namespace graph = lsfg::graph;

static int bad = 0;
#define CHECK(c, ...) do { if (!(c)) { std::printf("FAIL: " __VA_ARGS__); std::printf("\n"); ++bad; } } while (0)

// A game that does nothing for a while, a clock that stands still, a floor nobody means: a plan all the same.
static void Odd() {
  pace::Pacer p;
  for (const double ns : {0.0, -5.0, 1e18, 1e9 / 30, 1.0, 1e9 / 20})
    for (const double waited : {0.0, 1e18, -1.0})
      for (const double floor : {0.0, 1e12, -3.0})
        for (const uint32_t most : {0u, 2u, 99u}) {
          const pace::Plan plan = p.Next(ns, waited, floor, most, most);
          CHECK(plan.generated <= pace::kMaxGenerated && (plan.generated || plan.real) && plan.step_ns >= 1e6 && plan.step_ns <= 251e6,
                "an odd frame: %u pictures, a step of %.1f ms", plan.generated, plan.step_ns / 1e6);
          for (uint32_t i = 0; i < plan.generated; ++i)
            CHECK(plan.time[i] > 0.0f && plan.time[i] < 1.0f, "an odd frame: a picture at %.2f", plan.time[i]);
        }
}

static void Rates() {
  for (const uint32_t most : {1u, 2u, 3u})
    for (double fps = 10; fps <= 60; fps += 0.5) {
      pace::Pacer p;
      const double ns = 1e9 / fps;
      uint64_t images = 0, gens = 0;
      double worst = 0, last = -1;
      const int n = 2000;
      for (int f = 0; f < n; ++f) {
        const pace::Plan plan = p.Next(ns, 0, 0, most);
        CHECK(plan.generated <= most, "%.1f fps: %u generated", fps, plan.generated);
        CHECK(plan.generated + plan.real > 0, "%.1f fps: nothing shown", fps);
        const double span = ns / pace::kRefreshNs;
        for (uint32_t i = 0; i < plan.generated + plan.real; ++i) {
          const double t = (double(f) + (i < plan.generated ? plan.time[i] : 1.0)) * span;  // in refreshes
          CHECK(i == 0 || i >= plan.generated || plan.time[i] > plan.time[i - 1], "%.1f fps: out of order", fps);
          if (last >= 0 && f > 20) {
            CHECK(t > last, "%.1f fps: time runs back", fps);
            worst = std::max(worst, std::abs(t - last - plan.step_ns / pace::kRefreshNs));
          }
          last = t;
        }
        images += plan.generated + plan.real;
        gens += plan.generated;
      }
      const double shown = double(images) / n * fps, want = std::min(60.0, fps * (most + 1));
      if (fps <= 50) {
        CHECK(std::abs(shown - want) < want * 0.09, "%.1f fps, %u at most: %.1f shown, %.1f wanted", fps, most, shown, want);
        CHECK(worst < 0.8, "%.1f fps, %u at most: a step off by %.2f refreshes", fps, most, worst);
      }
      if (most == 2 && int(fps * 2) % 10 == 0)
        std::printf("%4.0f real: %.1f shown, %.2f generated a frame, worst step error %.2f refreshes\n", fps, shown,
                    double(gens) / n, worst);
    }
}

// The presents take images every refresh, two jobs at most ahead; the game speeds up from 22 to 30.
static void Feedback() {
  pace::Pacer p;
  double game = 0, display = 0, last_done = 0, waited = 0;
  double done[2] = {0, 0};
  int at30 = 0;
  for (int f = 0; f < 600; ++f) {
    game += f < 300 ? 1e9 / 22 : 1e9 / 30;
    waited = std::max(0.0, done[f % 2] - game);  // the slot's last job still on the display's queue
    game += waited;
    const pace::Plan plan = p.Next(game - last_done, waited, 1e9 / 30, 2);
    last_done = game;
    display = std::max(display, game) + (plan.generated + plan.real) * plan.step_ns;
    done[f % 2] = display;
    if (f > 330 && plan.generated == 1 && plan.real && std::abs(plan.time[0] - 0.5f) < 0.01f)
      ++at30;
  }
  CHECK(at30 > 260, "after a rise to 30 only %d of 269 frames are 30 x2", at30);
  std::printf("rise from 22 to 30: %d of 269 frames at 30 x2; frame time %.1f ms\n", at30, p.IntervalNs() / 1e6);
}

// splatterhouse-nx's log: work of 22 to 34 ms a frame. Free running: real frames left out. Held to 30: none, x2.
static void Held() {
  for (const bool held : {false, true}) {
    pace::Pacer p;
    uint32_t seed = 1, left_out = 0, even = 0, n = 2000;
    for (uint32_t f = 0; f < n; ++f) {
      seed = seed * 1664525u + 1013904223u;
      const double work = 22e6 + double(seed >> 16) / 65536.0 * 12e6 + (f % 40 == 0 ? 12e6 : 0.0);  // and a late one
      const double ns = held ? std::max(work, 1e9 / 30) : work;
      const pace::Plan plan = p.Next(ns, 0, held ? 1e9 / 30 : 1e9 / 60, 2, held ? 2 : 0);
      if (f < 20) continue;
      left_out += !plan.real;
      even += plan.real && plan.generated == 1 && std::abs(plan.time[0] - 0.5f) < 0.01f;
    }
    std::printf("%s: %u of %u real frames left out, %u at an even x2\n", held ? "held to 30" : "free", left_out, n - 20, even);
    if (held) CHECK(left_out == 0 && even == n - 20, "held to 30 is not an even x2");
  }
  pace::Pacer p;  // slower than the hold: its own plans, as without one
  pace::Pacer q;
  for (int f = 0; f < 200; ++f) {
    const pace::Plan a = p.Next(1e9 / 20, 0, 1e9 / 30, 2, 2), b = q.Next(1e9 / 20, 0, 1e9 / 30, 2);
    CHECK(a.generated == 2 && a.real && a.generated == b.generated, "20 real: not x3");
  }
}

// The images' last writers, run by run: 'runs' pictures after one first stage, against a chain run for one picture alone.
static void Parts() {
  int chains = 0;
  for (const bool performance : {true, false})
    for (const uint32_t flow : {1u, 2u, 4u})
      for (const bool is_light : {false, true}) {
        graph::Config config;
        config.performance = performance;
        config.flow_denominator = flow;
        graph::Graph g;
        lsfg::backend::Schedule s;
        light::Plan plan;
        CHECK(lsfg::succeeded(graph::build(config, g)) && lsfg::succeeded(lsfg::backend::schedule(g, s)), "no graph");
        CHECK(!is_light || light::MakePlan(g, plan), "no light plan");
        const order::Skip *skip = is_light ? &plan.skip : nullptr;
        CHECK(order::PictureRepeats(g, s.cycle, skip), "its picture's stage cannot be run again");
        uint32_t first_part = 0, picture_part = 0, waits = 0, waits_whole = 0;
        for (uint32_t phase = 0; phase < s.cycle; ++phase) {
          std::vector<order::Step> whole;
          CHECK(order::Waves(g, phase, whole, skip), "no waves");
          const order::Skip skips[2] = {order::SkipForPart(g, false, skip), order::SkipForPart(g, true, skip)};
          std::vector<order::Step> first, picture;
          CHECK(order::Waves(g, phase, first, &skips[0]) && order::Waves(g, phase, picture, &skips[1]), "no waves of its parts");
          CHECK(!first.empty() && !picture.empty() && first.size() + picture.size() == whole.size(), "the parts are not the chain");
          CHECK(!first.front().wait && !picture.front().wait, "a part begins with a wait of its own");
          const std::vector<order::Step> both = order::PartsAsOne(first, picture);
          CHECK(order::SameResult(g, phase, both, true, skip), "the parts one after the other are not the graph's order");
          for (size_t i = 1; i < both.size(); ++i)  // a wait taken out is noticed (the one between the parts is for the second picture)
            if (both[i].wait && i != first.size()) {
              auto broken = both;
              broken[i].wait = broken[i].invalidate = false;
              CHECK(!order::SameResult(g, phase, broken, true, skip), "a wait of the parts that nothing needs");
            }
          first_part = uint32_t(first.size()), picture_part = uint32_t(picture.size());
          waits = order::Waits(both), waits_whole = order::Waits(whole);
          // Which run stored into an image last: 0 before this frame, 1 the first stage, 2 + r picture r.
          std::vector<uint32_t> run(g.images.size(), 0);
          std::vector<uint8_t> of_picture(g.images.size(), 0);
          for (const auto &step : picture) {
            order::Access a;
            (void)order::AccessOf(g, step.dispatch, phase, a);
            for (uint32_t i = 0; i < a.write_count; ++i)
              of_picture[a.writes[i]] = 1;
          }
          const auto play = [&](const std::vector<order::Step> &steps, uint32_t who) {
            for (const auto &step : steps) {
              order::Access a;
              (void)order::AccessOf(g, step.dispatch, phase, a);
              for (uint32_t i = 0; i < a.read_count; ++i) {
                if (of_picture[a.reads[i]])
                  CHECK(who >= 2 && run[a.reads[i]] == who, "phase %u: run %u samples what run %u made", phase, who, run[a.reads[i]]);
                else
                  CHECK(run[a.reads[i]] < 2, "phase %u: a picture's image of another kind", phase);
              }
              for (uint32_t i = 0; i < a.write_count; ++i)
                run[a.writes[i]] = who;
            }
          };
          play(first, 1);
          for (uint32_t r = 0; r < pace::kMaxGenerated; ++r)
            play(picture, 2 + r);
        }
        std::printf("%s flow 1/%u%s: %u dispatches once, %u a picture; %u waits a frame of one picture (%u in one piece)\n",
                    performance ? "performance" : "quality", flow, is_light ? " light" : "", first_part, picture_part, waits, waits_whole);
        ++chains;
        // Graphs of another form are refused.
        graph::Graph other = g;
        for (auto &d : other.dispatches)
          d.stage = 0;
        CHECK(!order::PictureRepeats(other, s.cycle, skip), "a chain without a picture's stage");
        other = g;
        order::Access a, from;
        const uint32_t last = uint32_t(g.dispatches.size()) - 1;
        CHECK(order::AccessOf(other, last, 0, a) && order::AccessOf(other, 0, 0, from), "its ends");
        const_cast<uint32_t *>(a.writes)[0] = from.writes[0];  // the picture stored over a level of the real frame
        CHECK(is_light || !order::PictureRepeats(other, s.cycle, skip), "a picture stored over what the next one samples");
        other = g;
        for (uint32_t d = 0; d < other.dispatches.size(); ++d) {  // the picture's first dispatch samples the last image it makes
          if (!order::OfPicture(other, d) || order::Skipped(skip, d))
            continue;
          uint32_t end = 0;
          for (uint32_t e = d; e < other.dispatches.size(); ++e)
            if (!order::Skipped(skip, e))
              end = e;
          CHECK(order::AccessOf(other, d, 0, a) && order::AccessOf(other, end, 0, from), "its tables");
          const_cast<uint32_t *>(a.reads)[0] = from.writes[0];
          CHECK(!order::PictureRepeats(other, s.cycle, skip), "a picture made from the last frame's");
          break;
        }
      }
  graph::Config two;
  two.generated_frames = 2;
  graph::Graph g;
  CHECK(lsfg::succeeded(graph::build(two, g)) && !order::PictureRepeats(g, 6), "a chain of two pictures");
  std::printf("%d chains\n", chains);
}

int main() {
  Rates();
  Feedback();
  Held();
  Odd();
  Parts();
  std::printf(bad ? "%d failures\n" : "lsfg_pace_test: OK\n", bad);
  return bad != 0;
}
