// Ports 570-572: app/src/renut_engine/gpu/render/render_thread_rules.h, three of pgr4-nx's render-thread rules.
//  - ContainedOffsetOf (port 570): a range inside a queued copy only with the same end, a start at or after its start and
//    16-byte steps from it; its offset in the chunk; PGR4's case (five draws from their own offsets to one buffer's end);
//    no offset past 4 GB;
//  - ConstCompareSkip / ConstCompareNote (port 571): skipping starts only after 1,024 compares with under 1 in 10 the same,
//    still compares 1 group in 32 while skipping, and stops when the rate comes back;
//  - ContainedLookup (port 1101): a model of a game that appends to one buffer between draws of a kick interval: every
//    draw reads the bytes the game wrote before it, also from an earlier kick's copy; the peer's proof (the whole copy, once
//    an interval) does not hold there;
//  - MeshFillOther (port 572): a free first entry is filled, else a free or longer-unproven other.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/render_thread_rules_test.cpp -o rtr && ./rtr
#include "renut_engine/gpu/render/render_thread_rules.h"

#include <cstdio>
#include <cstring>
#include <random>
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

// Port 1101's model: a guest buffer in pages, the interval each page was last seen written in, copies that a kick fills,
// and draws that read [at, at + kVertex) through a range from 'at' to the buffer's end.
struct ContainedModel {
  static constexpr uint32_t kBytes = 4096, kPage = 64, kVertex = 16;
  alignas(64) uint8_t guest[kBytes] = {};
  uint64_t page_serial[kBytes / kPage] = {};
  std::vector<uint8_t> ring = std::vector<uint8_t>(1u << 20);
  uint32_t used = 0;
  struct Fill {
    uint32_t src, size, dst;
  };
  struct Read {
    uint32_t at, from;  // guest offset, ring offset
  };
  std::vector<Fill> fills;
  std::vector<Read> reads;
  ContainedNow now{1, 1, 1, true};
  ContainedEntry entry;
  uint64_t whole_checked = 0;
  bool peer = false;
  int wrong = 0, copies = 0, across = 0;

  uintptr_t G(uint32_t at) const { return reinterpret_cast<uintptr_t>(guest) + at; }
  bool Clean(uint32_t at, uint32_t size, uint64_t since) const {
    for (uint32_t p = at / kPage; p <= (at + size - 1) / kPage; ++p)
      if (page_serial[p] >= since)
        return false;
    return true;
  }
  void Write(uint32_t at, uint32_t size, uint8_t v) {
    std::memset(guest + at, v, size);
    for (uint32_t p = at / kPage; p <= (at + size - 1) / kPage; ++p)
      page_serial[p] = now.serial;
  }
  void Draw(uint32_t at) {
    const uint32_t size = kBytes - at;
    uint32_t from = UINT32_MAX;
    if (peer && entry.src && entry.generation != now.generation) {  // the whole copy, once an interval
      from = ContainedOffsetOf(entry.src, entry.end, entry.offset, G(at), size);
      if (from != UINT32_MAX && whole_checked != now.serial) {
        if (Clean(uint32_t(entry.src - G(0)), uint32_t(entry.end - entry.src), entry.made - 1)) {
          whole_checked = now.serial;
        } else {
          entry = {};
          from = UINT32_MAX;
        }
      }
    } else {
      from = ContainedLookup(entry, G(at), size, this, now, 15u,
                             [&](uintptr_t src, uint32_t n, uint64_t since, const uint8_t *) {
                               return Clean(uint32_t(src - G(0)), n, since);
                             });
    }
    across += from != UINT32_MAX && entry.generation != now.generation;
    if (from == UINT32_MAX) {
      from = used;
      used += size;
      fills.push_back({at, size, from});
      ++copies;
      entry = {G(at), G(at) + size, this, from, now.generation, now.serial + 1, now.resets, nullptr};
    }
    reads.push_back({at, from});
  }
  void Kick() {
    for (const Fill &f : fills)
      std::memcpy(ring.data() + f.dst, guest + f.src, f.size);
    fills.clear();
    for (const Read &r : reads)
      wrong += std::memcmp(ring.data() + r.from, guest + r.at, kVertex) != 0;
    reads.clear();
    ++now.generation;
    ++now.serial;
  }
  void Reset() {
    Kick();
    ++now.resets;
    used = 0;
  }
};

void RunContainedModel(ContainedModel &m, uint32_t seed) {
  std::mt19937 rng(seed);
  for (int frame = 0; frame < 200; ++frame) {
    m.Write(0, ContainedModel::kBytes, uint8_t(rng()));
    m.Kick();
    uint32_t head = 0;  // what the game has appended this frame
    for (int op = 0; op < 60; ++op) {
      const uint32_t r = rng() % 8;
      if (r < 3 && head + 64 < ContainedModel::kBytes) {  // append, then draw it
        const uint32_t n = 16u * (1 + rng() % 3);
        m.Write(head, n, uint8_t(rng()));
        m.Draw(head);
        head += n;
      } else if (r < 6 && head) {  // draw something appended before again
        m.Draw(16u * (rng() % (head / 16)));
      } else if (r == 6) {
        m.Kick();
      }
    }
    m.Reset();
  }
}

}  // namespace

int main() {
  // Port 570.
  const uintptr_t base = 0x10000000u;
  const uint32_t whole = 2520000;  // PGR4's buffer, from the first draw's offset to its end
  Check(ContainedOffsetOf(base, base + whole, 4096, base, whole) == 4096, "the copy itself: its own offset");
  Check(ContainedOffsetOf(base, base + whole, 4096, base + 84, whole - 84) == UINT32_MAX,
        "84 bytes on (not a multiple of 16): its own copy");
  Check(ContainedOffsetOf(base, base + whole, 4096, base + 112, whole - 112) == 4096 + 112,
        "112 bytes on: inside, at the copy's offset + 112");
  Check(ContainedOffsetOf(base, base + whole, 4096, base + 112, whole - 116) == UINT32_MAX, "another end: not inside");
  Check(ContainedOffsetOf(base + 16, base + whole, 0, base, whole) == UINT32_MAX, "a start before the copy's: not inside");
  Check(ContainedOffsetOf(base, base + whole, 0, 0, whole) == UINT32_MAX, "no source: not inside");
  Check(ContainedOffsetOf(0, whole, 0, 16, whole - 16) == UINT32_MAX, "no copy: not inside");
  Check(ContainedOffsetOf(base, base + 0x100000000ull + 64, 0xFFFFFF00u, base + 0x100000000ull, 64) == UINT32_MAX,
        "an offset past 4 GB: not inside");
  // Port 696 (street12_fetch_suffix_align): a word's phase (mask 3), a double word's (7); any other mask is 16 bytes'.
  Check(ContainedOffsetOf(base, base + whole, 4096, base + 84, whole - 84, 3u) == 4096 + 84,
        "mask 3: 84 bytes on is inside (the crowd's 12-byte records)");
  Check(ContainedOffsetOf(base, base + whole, 4096, base + 82, whole - 82, 3u) == UINT32_MAX,
        "mask 3: 82 bytes on (not a word) is its own copy");
  Check(ContainedOffsetOf(base, base + whole, 4096, base + 84, whole - 84, 7u) == UINT32_MAX,
        "mask 7: 84 bytes on (not a multiple of 8) is its own copy");
  Check(ContainedOffsetOf(base, base + whole, 4096, base + 88, whole - 88, 7u) == 4096 + 88, "mask 7: 88 bytes on");
  Check(ContainedOffsetOf(base, base + whole, 4096, base + 84, whole - 84, 5u) == UINT32_MAX,
        "mask 5 (not a phase): taken as 15, 84 bytes on is its own copy");
  Check(ContainedOffsetOf(base, base + whole, 4096, base + 112, whole - 112, 0u) == 4096 + 112,
        "mask 0 (not a phase): taken as 15, 112 bytes on is inside");

  // Port 1101.
  {
    ContainedModel ours, before, peer;
    before.now.across_kicks = false;
    peer.peer = true;
    for (uint32_t seed = 1; seed < 20; ++seed) {
      RunContainedModel(ours, seed);
      RunContainedModel(before, seed);
      RunContainedModel(peer, seed);
    }
    Check(ours.wrong == 0 && before.wrong == 0, "every draw reads the bytes written before it");
    Check(ours.across > 0 && ours.copies < before.copies, "an earlier kick's copy is read, and fewer copies are made");
    Check(peer.wrong > 0, "the whole copy proven once an interval gives old bytes (the model sees it)");
    ContainedEntry e{0x1000, 0x2000, &ours, 256, 5, 6, 3, nullptr};
    int asked = 0;
    const auto yes = [&](uintptr_t, uint32_t, uint64_t since, const uint8_t *) { ++asked; return since == 5; };
    Check(ContainedLookup(e, 0x1100, 0xF00, &ours, {7, 7, 3, true}, 15u, yes) == 256 + 0x100 && asked == 1,
          "an earlier kick's copy: proven from the interval before the kick that made it");
    Check(ContainedLookup(e, 0x1000, 0x1000, &ours, {7, 7, 3, true}, 15u, yes) == UINT32_MAX && asked == 1,
          "the copy's own range is the other table's");
    Check(ContainedLookup(e, 0x1100, 0xF00, &ours, {7, 7, 4, true}, 15u, yes) == UINT32_MAX && asked == 1,
          "not after the rings were reset");
    Check(ContainedLookup(e, 0x1100, 0xF00, &before, {7, 7, 3, true}, 15u, yes) == UINT32_MAX && asked == 1,
          "not from another chunk");
    Check(ContainedLookup(e, 0x1100, 0xF00, &ours, {7, 7, 3, false}, 15u, yes) == UINT32_MAX && asked == 1,
          "the key off: this kick's copies only");
    Check(ContainedLookup(e, 0x1100, 0xF00, &ours, {5, 5, 3, false}, 15u, yes) == 256 + 0x100 && asked == 1,
          "queued this kick: no proof needed");
    const auto no = [](uintptr_t, uint32_t, uint64_t, const uint8_t *) { return false; };
    Check(ContainedLookup(e, 0x1100, 0xF00, &ours, {7, 7, 3, true}, 15u, no) == UINT32_MAX && !e.src,
          "written since: forgotten");
  }

  // Port 571.
  ConstCompareRate r;
  Check(!ConstCompareSkip(r), "no skipping before a rate is known");
  for (int i = 0; i < 1023; ++i)
    ConstCompareNote(r, i % 25 == 0);  // 4 % the same
  Check(!r.skip, "still compared before 1,024");
  ConstCompareNote(r, false);
  Check(r.skip && r.seen == 0, "under 1 in 10 the same over 1,024: skipping");
  int compared = 0;
  for (int i = 0; i < 3200; ++i)
    compared += ConstCompareSkip(r) ? 0 : 1;
  Check(compared == 100, "while skipping, 1 group in 32 is still compared");
  for (int i = 0; i < 1024; ++i)
    ConstCompareNote(r, i % 5 == 0);  // 20 % the same
  Check(!r.skip, "1 in 5 the same: compared again");
  ConstCompareRate at_ten;
  for (int i = 0; i < 1024; ++i)
    ConstCompareNote(at_ten, i % 10 == 0);  // 103 of 1,024: just over 1 in 10
  Check(!at_ten.skip, "1 in 10 the same: compared (skips only under it)");

  // Port 572.
  Check(!MeshFillOther(true, false, 5, 9), "a free first entry is filled");
  Check(!MeshFillOther(true, true, 5, 9), "both free: the first");
  Check(MeshFillOther(false, true, 5, 9), "first in use, other free: the other");
  Check(MeshFillOther(false, false, 9, 5), "both in use: the one proven longer ago (the other)");
  Check(!MeshFillOther(false, false, 5, 9), "both in use: the one proven longer ago (the first)");
  Check(!MeshFillOther(false, false, 7, 7), "proven at the same flush: the first");

  std::printf("render_thread_rules_test: %s\n", failures ? "FAILED" : "all pass");
  return failures ? 1 : 0;
}
