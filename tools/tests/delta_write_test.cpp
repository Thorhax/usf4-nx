// Port 1411 (2026-12-27): a marked delta's bytes as app/src/renut_engine/gpu/backend/delta_write.h writes them, against the
// loops backend/queued.cpp had before (a table's byte a chunk for the header; the groups compared in one pass and
// copied in a second): the same header words, bytes, order, masks and shadow, over random masks and changes.
// The Switch's NEON forms run here too, through simde.
// Build: clang++ -std=c++20 -O2 -I app/src -I sdk/thirdparty/simde tools/tests/delta_write_test.cpp && ./a.out (exit 0: all pass)
#define SIMDE_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>
#define RENUT_DELTA_WRITE_NEON 1
#include "renut_engine/gpu/backend/delta_write.h"

#include <cstdio>
#include <random>
#include <vector>

namespace dw = renut::gpu::delta_write;

namespace {
int g_fail = 0;
void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++g_fail;
  }
}
constexpr uint32_t kFirstChunk = 18;

void OldHeader(uint64_t take, uint64_t (&chunks)[2]) {
  chunks[0] = chunks[1] = 0;
  for (uint64_t m = take; m; m &= m - 1) {
    const uint32_t i = kFirstChunk + uint32_t(std::countr_zero(m));
    chunks[i / 64] |= uint64_t(1) << (i % 64);
  }
}
uint64_t OldGroups(uint64_t dirty, const uint8_t *now, uint8_t *was, std::vector<uint8_t> &out) {
  uint64_t changed = 0;
  for (uint64_t m = dirty; m; m &= m - 1) {
    const uint32_t bit = uint32_t(std::countr_zero(m));
    const uint32_t at = (63 - bit) * 64;
    changed |= uint64_t(std::memcmp(now + at, was + at, 64) != 0) << bit;
  }
  for (uint64_t m = changed; m;) {
    const uint32_t group = uint32_t(std::countl_zero(m));
    out.insert(out.end(), now + group * 64, now + group * 64 + 64);
    std::memcpy(was + group * 64, now + group * 64, 64);
    m &= ~(uint64_t(1) << (63 - group));
  }
  return changed;
}
template <bool kNeon>
void Round(std::mt19937_64 &rng, int density) {
  std::vector<uint8_t> now(4096), was(4096);
  for (auto &b : now) b = uint8_t(rng());
  was = now;
  for (int k = 0; k < 64; ++k)
    if (int(rng() % 4) < density)
      was[size_t(k) * 64 + rng() % 64] ^= uint8_t(1u << (rng() % 8));  // one bit anywhere in the group
  uint64_t dirty = rng();
  switch (rng() % 6) {
    case 0: dirty = 0; break;
    case 1: dirty = ~uint64_t(0); break;
    case 2: dirty = uint64_t(1) << (rng() % 64); break;
    case 3: dirty &= rng() & rng(); break;
    default: break;
  }
  std::vector<uint8_t> was_old = was, was_new = was, old_out;
  const uint64_t old_taken = OldGroups(dirty, now.data(), was_old.data(), old_out);
  std::vector<uint8_t> out(size_t(std::popcount(dirty)) * 64 + 64, 0xEE);
  const bool asked = rng() % 2;  // (port 1841: the shadow's lines asked for by the caller)
  if (asked)
    dw::AskGroups(dirty, was_new.data());
  const dw::Groups g = dw::WriteChangedGroups<kNeon>(dirty, now.data(), was_new.data(), out.data(), asked);
  Check(g.taken == old_taken, "the groups taken");
  Check(size_t(g.to - out.data()) == old_out.size(), "the bytes' count");
  Check(std::memcmp(out.data(), old_out.data(), old_out.size()) == 0, "the groups' bytes and order");
  Check(was_new == was_old, "the shadow");
  bool clean = true;
  for (size_t k = old_out.size(); k < out.size(); ++k) clean &= out[k] == 0xEE;
  Check(clean, "nothing written behind the last group");
}
// The chunks: those of a device of 53 bits in two rows (as queued.cpp TouchBitOffset), copied lowest first to both places.
uint32_t OffsetOf(uint32_t b) { return b * 64 + (b < 12 ? 0x480 : 0x2480); }
void Chunks(std::mt19937_64 &rng) {
  std::vector<uint8_t> now(0x3200), was(0x3200);
  for (auto &b : now) b = uint8_t(rng());
  for (auto &b : was) b = uint8_t(rng());
  const uint64_t bits = rng() & (rng() | rng()) & 0x000FFFC000FFFFFFull;
  std::vector<uint8_t> was_old = was, was_new = was, old_out, out(size_t(std::popcount(bits)) * 64 + 64, 0xEE);
  for (uint64_t m = bits; m; m &= m - 1) {
    const uint32_t at = OffsetOf(uint32_t(std::countr_zero(m)));
    std::memcpy(was_old.data() + at, now.data() + at, 64);
    old_out.insert(old_out.end(), now.begin() + at, now.begin() + at + 64);
  }
  const uint8_t *const end = dw::WriteChunks(bits, now.data(), was_new.data(), out.data(), OffsetOf);
  Check(size_t(end - out.data()) == old_out.size(), "the chunks' count");
  Check(std::memcmp(out.data(), old_out.data(), old_out.size()) == 0, "the chunks' bytes and order");
  Check(was_new == was_old, "the shadow's chunks");
  Check(out[old_out.size()] == 0xEE, "nothing written behind the last chunk");
}
}  // namespace

int main() {
  std::mt19937_64 rng(1411);
  for (int n = 0; n < 200000; ++n) {
    const uint64_t take = rng() & rng() & (n % 3 ? ~uint64_t(0) : rng());
    uint64_t old_chunks[2];
    OldHeader(take, old_chunks);
    const dw::ChunkBits c = dw::ChunkBitsOf(take, kFirstChunk);
    Check(c.word[0] == old_chunks[0] && c.word[1] == old_chunks[1], "the header's chunk bits");
    const uint64_t a = rng(), b = n % 5 ? rng() : ~uint64_t(0), d = n % 7 ? rng() : 0;
    Check(dw::PopCount3(a, b, d) == uint32_t(std::popcount(a) + std::popcount(b) + std::popcount(d)), "PopCount3");
    if (g_fail > 10) break;
  }
  Check(dw::PopCount3(~uint64_t(0), ~uint64_t(0), ~uint64_t(0)) == 192, "PopCount3's most");
  for (int n = 0; n < 40000 && g_fail <= 10; ++n) {
    Round<false>(rng, n % 5);
    Round<true>(rng, n % 5);
    if (n % 8 == 0)
      Chunks(rng);
  }
  std::printf("delta_write_test: %s\n", g_fail ? "FAILED" : "ok");
  return g_fail != 0;
}
