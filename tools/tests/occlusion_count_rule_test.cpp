// Port 550 (fnxf_xiii-2): app/src/renut_engine/gpu/occlusion_count_rule.h, a real occlusion query's count less the
// renderer's own draws.
//  - END - BEGIN - own; never negative (a counter gone back, more own than counted).
//  - One exclusion: its END - BEGIN, 0 when the counter went back.
//
//  - Port 1089: the guest's samples (never 0 when a sample passed), an answer kept for its own BEGIN only.
//  - Port 1091: a burst of answers never waits past its budget, and stops waiting where waits never help.
//  - Port 1092: the records of a query batch.
//  - Port 2021: an issued query object, in the two XDKs' forms.
//  - Port 1988: the renderer's own pairs come round while answers are out: a count is right or not known, never lessened by another's.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/occlusion_count_rule_test.cpp -o ocr && ./ocr (exit 0: all pass)
#include "renut_engine/gpu/occlusion_count_rule.h"

#include <cstdio>
#include <cstring>
#include <vector>

using namespace renut::gpu;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

// Port 1988: 'queries' queries a frame, each with a thing that is in sight (1000 + n samples) and 0 to 4 second draws of the renderer inside, their
// answers read 'late' frames after. The GPU's counter runs on through all of it. How many counts were wrong, and how many not known.
template <uint32_t kPairs>
void OwnPairs(uint32_t queries, uint32_t late, uint32_t &wrong, uint32_t &unknown) {
  static OcclusionOwnPairs<kPairs> ring;
  static uint64_t reports[kPairs][2];
  struct Query {
    uint64_t a, b;
    uint32_t game, own[4], count;
  };
  std::vector<std::vector<Query>> frames;
  uint64_t counter = 0;
  wrong = unknown = 0;
  for (uint32_t f = 0; f < 60; ++f) {
    std::vector<Query> now;
    for (uint32_t n = 0; n < queries; ++n) {
      Query q{counter, 0, 1000 + n, {}, (f + n) % 5};
      counter += q.game;
      for (uint32_t i = 0; i < q.count; ++i) {
        const uint32_t number = q.own[i] = ring.Take(), at = ring.Place(number);
        reports[at][0] = counter;
        reports[at][1] = counter += 5000 * (n % 3 + 1);
      }
      q.b = counter;
      now.push_back(q);
    }
    frames.push_back(now);
    if (f < late)
      continue;
    for (const Query &q : frames[f - late]) {
      uint64_t own = 0;
      bool known = true;
      for (uint32_t i = 0; i < q.count; ++i) {
        const uint64_t *w = reports[ring.Place(q.own[i])];
        own += OcclusionOwnSamples(w[0], w[1]);
        known = known && ring.Held(q.own[i]);
      }
      unknown += !known;
      wrong += known && OcclusionGameSamples(q.a, q.b, own) != q.game;
    }
  }
}

}  // namespace

int main() {
  {  // port 1988
    uint32_t wrong = 0, unknown = 0;
    OwnPairs<1024>(120, 3, wrong, unknown);
    Check(!wrong && !unknown, "120 queries a frame, answers three frames late: every count known and right");
    OwnPairs<64>(120, 3, wrong, unknown);
    Check(!wrong && unknown, "a ring that comes round says so: no count is another's");
  }
  Check(OcclusionGameSamples(1000, 5000, 0) == 4000, "no own draws: END - BEGIN");
  Check(OcclusionGameSamples(1000, 5000, 1500) == 2500, "the renderer's own taken off");
  Check(OcclusionGameSamples(1000, 5000, 4000) == 0, "all own: 0");
  Check(OcclusionGameSamples(1000, 5000, 9000) == 0, "more own than counted: 0");
  Check(OcclusionGameSamples(5000, 1000, 0) == 0, "a counter gone back: 0");
  Check(OcclusionOwnSamples(200, 7573000) == 7572800, "an exclusion's samples");
  Check(OcclusionOwnSamples(7573000, 200) == 0, "an exclusion whose counter went back: 0");
  // Port 1250
  Check(OcclusionDrawRatio(1.0f, 1, 0) == 1.0f && OcclusionDrawRatio(1.0f, 4, 2) == 1.0f, "the console's size and samples: 1");
  Check(OcclusionDrawRatio(1.5f, 1, 0) == 2.25f, "1080 lines for 720: 2.25 times as many");
  Check(OcclusionDrawRatio(1.0f, 1, 2) == 0.25f, "4x drawn with one sample: a quarter");
  Check(OcclusionDrawRatio(1.5f, 2, 1) == 2.25f && OcclusionDrawRatio(1.0f, 4, 3) == 1.0f, "2x at 1080 lines; the field's 3 is 4x");
  {  // port 2021
    uint8_t q[24] = {};
    Check(!QueryIssued(q, QueryForm::kBitAt20) && !QueryIssued(q, QueryForm::kByteAt16), "a new query is not issued");
    q[16] = 1;
    Check(!QueryIssued(q, QueryForm::kBitAt20) && QueryIssued(q, QueryForm::kByteAt16), "XDK 5632: 1 in the byte at +16");
    q[16] = 0x40;
    Check(!QueryIssued(q, QueryForm::kBitAt20) && !QueryIssued(q, QueryForm::kByteAt16), "a pointer's byte at +16 is no mark");
    q[16] = 0, q[20] = 0x40;
    Check(QueryIssued(q, QueryForm::kBitAt20) && !QueryIssued(q, QueryForm::kByteAt16), "XDK 11164: bit 0x40 at +20");
    q[20] = 0xBF;
    Check(!QueryIssued(q, QueryForm::kBitAt20), "the byte's other bits are not the mark");
  }
  // port 1089
  Check(OcclusionGuestCount(0, 4.0f) == 0, "nothing seen stays nothing");
  Check(OcclusionGuestCount(1, 16.0f) == 1, "one host sample is still seen");
  Check(OcclusionGuestCount(4000, 4.0f) == 1000, "4x MSAA over 1x");
  Check(OcclusionGuestCount(4000, 0.0f) == 4000 && OcclusionGuestCount(4000, 1.0f) == 4000 &&
            OcclusionGuestCount(4000, -1.0f) == 4000, "a ratio not known: as it is");
  Check(OcclusionGuestCount(1000, 0.25f) == 4000, "a smaller host target");
  Check(OcclusionGuestCount(~0ull, 0.25f) == 0xFFFFFFFFu && OcclusionGuestCount(~0ull, 1.0f) == 0xFFFFFFFFu, "32 bits");
  {
    uint32_t v = 7;
    Check(!OcclusionMemoOf(0, 0, v) && !OcclusionMemoOf(0, 5, v) && !OcclusionMemoOf(0, 0xFFFFFFFFu, v) && v == 7,
          "an empty memo answers nothing");
    for (uint32_t serial : {0u, 1u, 4095u, 4096u, 0x7FFFFFFFu, 0xFFFFFFFEu})
      for (uint32_t samples : {0u, 1u, 1000u, 0xFFFFFFFFu}) {
        const uint64_t m = OcclusionMemo(serial, samples);
        Check(OcclusionMemoOf(m, serial, v) && v == samples, "a memo answers its own BEGIN");
        Check(!OcclusionMemoOf(m, serial + 4096, v) && !OcclusionMemoOf(m, serial - 4096, v), "and no other of the pair's");
      }
    Check(!OcclusionMemoOf(OcclusionMemo(0xFFFFFFFFu, 3), 0xFFFFFFFFu, v), "the last serial is never kept (0 is empty)");
  }
  {  // port 1091: 200 answers a burst, a burst every 33 ms, 60 ms budget, reports that never come
    OcclusionWaitBudget b;
    b.budget_us = 60'000;
    int64_t now = 5, waited_bursts = 0;
    for (int burst = 0; burst < 2000; ++burst) {
      int64_t in_burst = 0;
      for (int q = 0; q < 200; ++q) {
        bool first = false;
        const int64_t may = b.Ask(now, first);
        Check(first == (q == 0), "a burst starts at its first question");
        Check(may >= 0 && may + in_burst <= 60'000, "never past the budget");
        if (may) {
          const int64_t us = may < 7'000 ? may : 7'000;
          now += us;
          in_burst += us;
          b.Waited(now, us, false);
        }
        now += 20;
      }
      waited_bursts += in_burst != 0;
      now += 33'000;
    }
    Check(waited_bursts <= 2000 * 5 / 300 + 5, "waits that never help stop");
    // reports that come after 2 ms: every burst waits, for that long
    OcclusionWaitBudget c;
    c.budget_us = 60'000;
    int waits = 0;
    for (int burst = 0; burst < 1000; ++burst) {
      bool first = false;
      if (c.Ask(now, first)) {
        now += 2'000;
        c.Waited(now, 2'000, true);
        ++waits;
      }
      now += 33'000;
    }
    Check(waits == 1000, "waits that help go on");
    OcclusionWaitBudget off;
    bool first = false;
    Check(off.Ask(now, first) == 0, "no budget: no wait");
  }
  {  // port 1092
    std::vector<uint8_t> data(6 * 32 + 8, 0xAA);
    const auto sentinel = [&](uint32_t record, uint32_t word) {
      const uint8_t s[4] = {0xFF, 0xFF, 0xFE, 0xED};
      std::memcpy(&data[record * 32 + word * 4], s, 4);
    };
    const auto le = [&](uint32_t at) {
      return uint32_t(data[at]) | uint32_t(data[at + 1]) << 8 | uint32_t(data[at + 2]) << 16 | uint32_t(data[at + 3]) << 24;
    };
    sentinel(0, 0);
    sentinel(2, 7);
    sentinel(5, 4);
    Check(AnswerOcclusionRecords(data.data(), 6, 1000, false) == 3, "the records that hold the sentinel");
    for (uint32_t r : {0u, 2u, 5u})
      Check(le(r * 32) == 1000 && le(r * 32 + 16) == 1000 && le(r * 32 + 4) == 0 && le(r * 32 + 20) == 0 && le(r * 32 + 28) == 0,
            "Total_A and ZPass_A, the rest zero");
    for (uint32_t i = 32; i < 64; ++i)
      Check(data[i] == 0xAA, "a record without it is left alone");
    for (uint32_t i = 6 * 32; i < data.size(); ++i)
      Check(data[i] == 0xAA, "nothing past the records");
    Check(AnswerOcclusionRecords(data.data(), 6, 1000, false) == 0, "answered once");
    for (uint32_t r = 0; r < 6; ++r)
      sentinel(r, 5);
    Check(AnswerOcclusionRecords(data.data(), 6, 1000, true) == 6, "rising: all");
    for (uint32_t r = 1; r < 6; ++r)
      Check(le(r * 32 + 16) - le(r * 32 - 16) == 1000, "rising: each query reads 1000 samples");
  }
  if (failures) {
    std::printf("occlusion_count_rule: %d failed\n", failures);
    return 1;
  }
  std::printf("occlusion_count_rule: all pass\n");
  return 0;
}
