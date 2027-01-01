// Port 1183 (mf2_nx, MasaGratoR): app/src/renut_engine/gpu/render/own_declaration_rule.h.
// A model of the draw queue: a game lays declarations out in a few places of its own memory again and again, or sets one of
// Renut's; the renderer gets to a draw some draws later. The renderer keeps the last draw's declaration while the
// changed-fields hint says nothing changed (the word is the same) and answers kept by the device's words, as FastDrawLocked
// does. Every draw must be drawn with the declaration the game had set, and without the rule it must not (the model shows
// the fault). Then the numbered records with a reader on another thread.
//
// clang++ -std=c++20 -O2 -static tools/tests/own_declaration_rule_test.cpp
#include "../../app/src/renut_engine/gpu/render/own_declaration_rule.h"

#include <cstdio>
#include <deque>
#include <memory>
#include <random>
#include <thread>
#include <unordered_map>
#include <vector>

using namespace renut::gpu;

namespace {
int bad = 0;
void expect(bool ok, const char *what) {
  if (!ok && ++bad < 10)
    std::printf("FAIL: %s\n", what);
}
struct Record {
  uint32_t elements;
  uint32_t number;
};

// The draws drawn with another declaration than the game had set.
uint32_t Wrong(bool at_draw, uint32_t seed) {
  std::mt19937 rng(seed);
  constexpr uint32_t kField = 1u << 8, kPlaces = 3, kRenut = 0x100;
  static NumberedRecords<Record, 64> *table;
  table = new NumberedRecords<Record, 64>;
  std::unordered_map<uint32_t, std::unique_ptr<Record>> records;
  const auto intern = [&](uint32_t elements) {
    auto &r = records[elements];
    if (!r) {
      r = std::make_unique<Record>(Record{elements, 0});
      r->number = table->Add(r.get());
    }
    return r.get();
  };
  uint32_t memory[kPlaces] = {1, 2, 3};  // what is laid out at each place
  struct Draw {
    uint32_t word, fields, number, truth;
    uint64_t key;
  };
  std::deque<Draw> queue;
  uint32_t word = 0, last_word = ~0u, last_own = 0, kept = 0, wrong = 0;
  std::unordered_map<uint64_t, uint32_t> packets;
  for (uint32_t n = 0; n < 4000; ++n) {
    if (rng() % 3 == 0)
      memory[rng() % kPlaces] = 1 + rng() % 20;
    if (rng() % 3 == 0)
      word = rng() % 4 ? rng() % kPlaces : kRenut + rng() % 3;
    const uint32_t truth = word >= kRenut ? word : memory[word];
    queue.push_back({word, word != last_word ? kField : 0u, at_draw && word < kRenut ? intern(truth)->number : 0, truth, word + 1});
    last_word = word;
    while (queue.size() > (n + 1 == 4000 ? 0 : rng() % 12)) {
      Draw d = queue.front();
      queue.pop_front();
      if (d.number | last_own)
        NoteOwnDeclaration(d.number, last_own, kField, d.fields, d.key);
      if (d.fields & kField) {
        const auto packet = d.key ? packets.find(d.key) : packets.end();
        if (packet != packets.end())
          kept = packet->second;
        else if (d.word >= kRenut)
          kept = d.word;
        else
          kept = d.number ? table->Find(d.number)->elements : memory[d.word];
        if (d.key)
          packets[d.key] = kept;
      }
      wrong += kept != d.truth;
    }
  }
  delete table;
  return wrong;
}
}  // namespace

int main() {
  uint32_t before = 0;
  for (uint32_t seed = 0; seed < 200; ++seed) {
    expect(Wrong(true, seed) == 0, "a draw with another declaration than the game had set");
    before += Wrong(false, seed);
  }
  expect(before > 0, "the model shows the fault without the rule");

  static NumberedRecords<Record, 1000> table;
  static Record all[1001];
  std::thread reader([] {
    uint32_t seen = 0;
    while (seen < 1000)
      if (const Record *r = table.Find(seen + 1)) {
        expect(r->elements == seen * 7 + 1 && r == &all[seen], "a record found whole by its number");
        ++seen;
      }
  });
  for (uint32_t i = 0; i < 1000; ++i) {
    all[i].elements = i * 7 + 1;
    expect(table.Add(&all[i]) == i + 1, "numbers from 1 on");
  }
  reader.join();
  expect(table.Add(&all[1000]) == 0, "none when full");
  expect(!table.Find(0) && !table.Find(1001) && !table.Find(0xFFFFFFFFu), "no record for a number never given");
  std::printf("own_declaration_rule_test: %s (without the rule %u of 800000 draws wrong)\n", bad ? "FAILED" : "OK", before);
  return bad ? 1 : 0;
}
