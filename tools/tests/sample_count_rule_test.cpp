// Port 1974 (8x MSAA): gpu/render/sample_count_rule.h, the samples of a target and where eight stand among the console's.
//
// What is checked: a target the game makes without MSAA stays so at every level; 1, 2 and 4 give what they gave before (the
// lower of the two counts); 8 gives every multisampled target eight; the key's bits differ for every level; the eight
// positions fall two in each quarter and four in each half; a full mask stays full, each single bit gives its quarter's two
// (its half's four), and no bit gives none; the shader's two tables (edram_inherit.hlsli) agree with the rule both ways.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/sample_count_rule_test.cpp -o scr && ./scr
#include "renut_engine/gpu/render/sample_count_rule.h"

#include <bit>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <set>
#include <string>

using namespace renut::gpu;

static int failures = 0;
static void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL %s\n", what);
    ++failures;
  }
}

static uint32_t TableOf(const std::string &text, const char *name) {
  const size_t at = text.find(std::string(name) + " = 0x");
  return at == std::string::npos ? 0u : uint32_t(std::stoul(text.substr(at + std::string(name).size() + 3), nullptr, 16));
}

int main() {
  bool single = true, before = true, eight = true;
  for (uint32_t most : {1u, 2u, 4u, 8u})
    single = single && TargetSamples(1, most) == 1;
  for (uint32_t guest : {2u, 4u}) {
    for (uint32_t most : {1u, 2u, 4u})
      before = before && TargetSamples(guest, most) == (guest > most ? most : guest);
    eight = eight && TargetSamples(guest, 8) == 8;
  }
  Check(single, "a target without MSAA stays so at every level");
  Check(before, "1, 2 and 4: the lower count, as before");
  Check(eight, "8: every multisampled target");
  std::set<uint32_t> keys;
  for (uint32_t level : {1u, 2u, 4u, 8u})
    keys.insert(MsaaKeyBits(level));
  Check(keys.size() == 4 && *keys.rbegin() <= 3, "the key's two bits differ for every level");

  for (uint32_t guest : {2u, 4u}) {
    uint32_t in[4] = {};
    for (uint32_t i = 0; i < 8; ++i)
      ++in[GuestSampleOf8(i, guest)];
    bool even = true;
    for (uint32_t q = 0; q < guest; ++q)
      even = even && in[q] == 8 / guest;
    Check(even, guest == 4 ? "two samples in each quarter" : "four samples in each half");
    Check(SampleMaskOf8((1u << guest) - 1, guest) == 0xFF, "a full mask stays full");
    Check(SampleMaskOf8(0, guest) == 0, "no bit: none");
    uint32_t all = 0;
    bool share = true;
    for (uint32_t q = 0; q < guest; ++q) {
      const uint32_t m = SampleMaskOf8(1u << q, guest);
      share = share && std::popcount(m) == int(8 / guest) && !(all & m);
      all |= m;
    }
    Check(share && all == 0xFF, "each bit gives its own samples only");
  }

  std::ifstream file("app/src/renut_engine/gpu/shaders/host/edram_inherit.hlsli", std::ios::binary);
  const std::string text((std::istreambuf_iterator<char>(file)), {});
  const uint32_t to = TableOf(text, "kQuarterOf8"), from = TableOf(text, "kSampleOfQuarter");
  bool same = !text.empty() && to == QuarterTable();
  for (uint32_t q = 0; q < 4; ++q) {
    const uint32_t s = from >> (4 * q) & 7;
    same = same && GuestSampleOf8(s, 4) == q && GuestSampleOf8(s, 2) == q >> 1;
  }
  Check(same, "the shader's two tables are the rule's");

  // Port 1980: a target of another level is one no key leads to any more; one without MSAA is of every level.
  bool levels = true;
  for (const uint32_t was : {1u, 2u, 4u, 8u})
    for (const uint32_t now : {1u, 2u, 4u, 8u})
      for (uint64_t guest = 0; guest < 3; ++guest) {
        const uint64_t rest = 0x00FFFFFFF3FFFFFFull;  // every other bit of the key set
        const uint64_t key = rest | guest << 26 | (guest ? uint64_t(MsaaKeyBits(was)) : 0) << 56;
        levels = levels && KeyOfLevel(key, MsaaKeyBits(now)) == (guest == 0 || was == now);
      }
  Check(levels, "the targets of another level, and no others, are given back");

  if (!failures)
    std::printf("all pass\n");
  return failures ? 1 : 0;
}
