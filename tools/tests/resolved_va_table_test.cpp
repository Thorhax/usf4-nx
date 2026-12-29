// Port 618 (f3-nx, f3_resolve_lock_readback): app/src/renut_engine/gpu/render/resolved_va_table.h.
//  - ResolvedVaTable: a noted address is found, a forgotten one is not, an address never noted is not; addresses sharing
//    a home slot each keep a note along the probe; a forgotten note in the middle of a chain does not hide the notes
//    after it; an address noted again behind a forgotten slot leaves no second note (F3NX's form failed this); a full probe replaces the home slot's note (the newest counts) and leaves the others findable; 0 and 1
//    (the empty and forgotten marks) are never noted; random notes and forgets against a set (no false "not noted" for
//    an address noted and not forgotten since, while no probe overflowed).
//  - GuestPixelWord: the bytes FF RR GG BB stored for each endian field (none, 8in16, 8in32, 16in32).
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/resolved_va_table_test.cpp -o rvt && ./rvt
#include "renut_engine/gpu/render/resolved_va_table.h"

#include <cstdio>
#include <cstring>
#include <random>
#include <set>
#include <vector>

using renut::gpu::thumbnail::GuestPixelWord;
using renut::gpu::thumbnail::ResolvedVaTable;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

// Addresses with the same home slot in a table of kSlots.
template <uint32_t kSlots>
std::vector<uint32_t> SameHome(uint32_t home, size_t count) {
  std::vector<uint32_t> out;
  for (uint32_t va = 0x40000000u; out.size() < count; va += 16)
    if (ResolvedVaTable<kSlots>::Home(va) == home)
      out.push_back(va);
  return out;
}

}  // namespace

int main() {
  {
    static ResolvedVaTable<1024> t;
    Check(!t.Maybe(0x4A000000u), "never noted: not found");
    t.Note(0x4A000000u);
    Check(t.Maybe(0x4A000000u), "noted: found");
    t.Note(0x4A000000u);  // twice: one note
    t.Forget(0x4A000000u);
    Check(!t.Maybe(0x4A000000u), "forgotten: not found");
    t.Note(0);
    t.Note(1);
    Check(!t.Maybe(0) && !t.Maybe(1), "0 and 1 never noted");
  }
  {
    static ResolvedVaTable<1024> t;
    const std::vector<uint32_t> same = SameHome<1024>(7, 5);
    for (uint32_t va : same)
      t.Note(va);
    bool all = true;
    for (uint32_t va : same)
      all = all && t.Maybe(va);
    Check(all, "five addresses of one home slot each found");
    t.Forget(same[1]);
    Check(!t.Maybe(same[1]), "the forgotten one of the chain not found");
    Check(t.Maybe(same[2]) && t.Maybe(same[4]), "the notes after a forgotten one still found");
    t.Note(same[1]);
    Check(t.Maybe(same[1]), "noted again (into the forgotten slot)");
  }
  {
    // F3NX's duplicate: A and B of one home, B forgotten, A noted again (F3NX's took B's forgotten slot ahead of A's own
    // note), then A forgotten: no note of A may be left.
    static ResolvedVaTable<1024> t;
    const std::vector<uint32_t> same = SameHome<1024>(300, 2);
    t.Note(same[0]);
    t.Note(same[1]);
    t.Forget(same[0]);
    t.Note(same[1]);
    t.Forget(same[1]);
    Check(!t.Maybe(same[1]), "noted again after a forgotten note ahead of it, then forgotten: not found");
    Check(!t.Maybe(same[0]), "the first one still forgotten");
  }
  {
    // A full probe: 16 of one home, then a 17th: it takes the home slot (the newest counts).
    static ResolvedVaTable<1024> t;
    const std::vector<uint32_t> same = SameHome<1024>(100, 17);
    for (size_t i = 0; i < 16; ++i)
      t.Note(same[i]);
    t.Note(same[16]);
    Check(t.Maybe(same[16]), "a full probe: the newest note found");
    Check(!t.Maybe(same[0]), "a full probe: the home slot's old note replaced");
    bool rest = true;
    for (size_t i = 1; i < 16; ++i)
      rest = rest && t.Maybe(same[i]);
    Check(rest, "a full probe: the other notes still found");
  }
  {
    // Random notes and forgets against a set, a table large enough that no probe fills.
    static ResolvedVaTable<4096> t;
    std::set<uint32_t> noted;
    std::mt19937 rng(618);
    int wrong = 0;
    for (int step = 0; step < 200000; ++step) {
      const uint32_t va = 0x40000000u + (rng() % 512) * 0x1000u;
      if (rng() % 3) {
        t.Note(va);
        noted.insert(va);
      } else {
        t.Forget(va);
        noted.erase(va);
      }
      const uint32_t probe = 0x40000000u + (rng() % 512) * 0x1000u;
      if (t.Maybe(probe) != (noted.count(probe) != 0))
        ++wrong;
    }
    Check(wrong == 0, "random notes and forgets: the table agrees with the set");
  }
  {
    // The bytes FF 11 22 33 (alpha, red, green, blue) as the texture stores them, by endian field.
    uint32_t word;
    const unsigned char bytes[4] = {0xFF, 0x11, 0x22, 0x33};
    std::memcpy(&word, bytes, 4);
    auto stored = [&](uint32_t endian, const unsigned char want[4]) {
      const uint32_t v = GuestPixelWord(word, endian);
      return std::memcmp(&v, want, 4) == 0;
    };
    const unsigned char e2[4] = {0xFF, 0x11, 0x22, 0x33};  // 8in32: as read
    const unsigned char e0[4] = {0x33, 0x22, 0x11, 0xFF};  // none: the value's bytes reversed
    const unsigned char e1[4] = {0x22, 0x33, 0xFF, 0x11};  // 8in16: then each half's bytes swapped
    const unsigned char e3[4] = {0x11, 0xFF, 0x33, 0x22};  // 16in32: then the halves swapped
    Check(stored(2, e2), "8in32 stores the bytes as read");
    Check(stored(0, e0), "no swap stores the GPU's value");
    Check(stored(1, e1), "8in16");
    Check(stored(3, e3), "16in32");
  }
  std::printf("resolved_va_table_test: %s\n", failures ? "FAILED" : "PASS");
  return failures ? 1 : 0;
}
