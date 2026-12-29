// Ports 1096 and 1098: the draw path's index rules (renut_engine/gpu/render/index_rules.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/index_rules_test.cpp -o t && ./t
#include "renut_engine/gpu/render/index_rules.h"

#include <cstdio>
#include <random>

using namespace renut::gpu;

static int failed = 0;
#define CHECK(x) \
  do { \
    if (!(x)) { \
      std::printf("FAIL line %d: %s\n", __LINE__, #x); \
      ++failed; \
    } \
  } while (0)

using V = std::vector<uint32_t>;

static V Fan(const V &in, uint32_t restart) {
  V out(7, 0xDEAD);  // (an old, longer list must not show through)
  ExpandFan(in, restart, out);
  return out;
}
// The same thing said plainly: cut at the markers, each piece its own fan.
static V SlowFan(const V &in, uint32_t restart) {
  V out, piece;
  const auto flush = [&] {
    for (size_t i = 2; i < piece.size(); ++i)
      out.insert(out.end(), {piece[0], piece[i - 1], piece[i]});
    piece.clear();
  };
  for (uint32_t v : in) {
    if (restart != kNoFanRestart && v == restart)
      flush();
    else
      piece.push_back(v);
  }
  flush();
  return out;
}

int main() {
  // 24 bits: the high byte is ignored, all ones stays the marker.
  CHECK(VertexIndex24(5) == 5);
  CHECK(VertexIndex24(0xAB000005u) == 5);
  CHECK(VertexIndex24(0x00FFFFFEu) == 0x00FFFFFEu);
  CHECK(VertexIndex24(0x80FFFFFEu) == 0x00FFFFFEu);
  CHECK(VertexIndex24(0xFFFFFFFFu) == 0xFFFFFFFFu);
  CHECK(VertexIndex24(0x00FFFFFFu) == 0xFFFFFFFFu);
  CHECK(VertexIndex24(0x0000FFFFu) == 0x0000FFFFu);
  V many;
  std::mt19937 rng(7);
  for (int i = 0; i < 1003; ++i)
    many.push_back(i % 13 ? rng() : 0xFFFFFFFFu);
  V masked = many;
  MaskIndices24(masked.data(), masked.size());
  for (size_t i = 0; i < many.size(); ++i)
    CHECK(masked[i] == VertexIndex24(many[i]));

  // Fans.
  CHECK(Fan({}, kNoFanRestart).empty());
  CHECK(Fan({1, 2}, kNoFanRestart).empty());
  CHECK((Fan({1, 2, 3, 4}, kNoFanRestart) == V{1, 2, 3, 1, 3, 4}));
  CHECK((Fan({1, 2, 3, 0xFFFF, 4, 5, 6, 7, 0xFFFF, 8, 9}, 0xFFFF) == V{1, 2, 3, 4, 5, 6, 4, 6, 7}));
  CHECK((Fan({0xFFFF, 0xFFFF, 1, 2, 3, 0xFFFF}, 0xFFFF) == V{1, 2, 3}));
  CHECK((Fan({1, 2, 0xFFFF, 3}, kNoFanRestart) == V{1, 2, 0xFFFF, 1, 0xFFFF, 3}));  // reset off: a vertex like any other
  for (int round = 0; round < 2000; ++round) {
    V in(rng() % 24);
    for (auto &v : in)
      v = rng() % 5;
    const uint32_t restart = round & 1 ? 4u : kNoFanRestart;
    CHECK(Fan(in, restart) == SlowFan(in, restart));
  }

  // The reset index in the width of the draw's indices.
  CHECK(FanRestartOf(false, 0xFFFF, false) == kNoFanRestart);
  CHECK(FanRestartOf(true, 0xFFFF, false) == 0xFFFF);
  CHECK(FanRestartOf(true, 0xFFFFFFFFu, false) == 0xFFFF);
  CHECK(FanRestartOf(true, 0x00FFFFFFu, false) == 0xFFFF);
  CHECK(FanRestartOf(true, 0x12345u, false) == kNoFanRestart);
  CHECK(FanRestartOf(true, 0x12345u, true) == 0x12345u);
  CHECK(FanRestartOf(true, 0xFFFFFFFFu, true) == 0xFFFFFFFFu);
  CHECK(FanRestartOf(true, 0x00FFFFFFu, true) == 0xFFFFFFFFu);

  // The gate: lists that come again keep it open; new lists at every draw close it, and it is tried again.
  UpIndexGate hot;
  int refused = 0;
  for (uint64_t frame = 1; frame < 2000; ++frame)
    for (int i = 0; i < 10; ++i) {
      if (hot.Ask(frame))
        hot.Found();
      else
        ++refused;
    }
  CHECK(refused == 0);
  UpIndexGate cold;
  uint64_t asked = 0, all = 0;
  for (uint64_t frame = 1; frame < 2561; ++frame)
    for (int i = 0; i < 10; ++i, ++all)
      asked += cold.Ask(frame);
  CHECK(asked > 0 && asked < all / 10);
  UpIndexGate few;  // too few draws to judge by: stays open
  refused = 0;
  for (uint64_t frame = 1; frame < 2000; ++frame)
    refused += !few.Ask(frame);
  CHECK(refused == 0);
  // It opens again when a closed game's lists start to repeat.
  int late = 0;
  for (uint64_t frame = 3000; frame < 4000; ++frame)
    for (int i = 0; i < 10; ++i)
      if (cold.Ask(frame)) {
        cold.Found();
        late += frame >= 3500;
      }
  CHECK(late == 5000);

  std::printf(failed ? "%d failed\n" : "index_rules_test: all passed\n", failed);
  return failed != 0;
}
