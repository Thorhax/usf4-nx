// Port 1861 (2026-12-28): Beautiful Katamari's hand natives as the console runs them: the older form, the one that runs and the reference path of a native,
// their machine code translated by a64_on_pc.py, from the same memory, context and cards. hand_forms_a64_test.py builds and runs it.
//   hand_forms_a64_test SIDE.elf CASES [SEED]
// The same bits everywhere: guest memory, the context (its live registers against the reference path), the pages' cards. A sum or product of two NaNs gives
// one of them, which one is the order the compiler wrote them in: there any NaN is held equal to any NaN, and such cases are counted.
#include <immintrin.h>

#include <algorithm>
#include <functional>
#include <map>
#include <string>

#include "a64_machine.h"

namespace F {
extern const a64::Function functions[];
extern const size_t function_count;
}  // namespace F

using u8 = uint8_t;
using u32 = uint32_t;
using u64 = uint64_t;
static u64 state = 88172645463325252ull;
static u64 Random() {
  state ^= state << 13, state ^= state >> 7, state ^= state << 17;
  return state * 0x2545F4914F6CDD1Dull;
}
static u32 Below(u32 n) { return u32((Random() >> 32) * n >> 32); }
static u32 Bits(float f) { return std::bit_cast<u32>(f); }
static bool IsNan(u32 w) { return (w & 0x7FFFFFFFu) > 0x7F800000u; }

static u8* base;
static void Put(u32 va, u32 w) { w = __builtin_bswap32(w), std::memcpy(base + va, &w, 4); }
static u32 Get(u32 va) {
  u32 w;
  return std::memcpy(&w, base + va, 4), __builtin_bswap32(w);
}
static u32 Word(int kind) {
  static const u32 edge[] = {0, 0x80000000, 0x3F800000, 0xBF800000, 1, 0x80000001, 0x7FFFFF, 0x807FFFFF, 0x800000, 0x80800000, 0x7F7FFFFF, 0xFF7FFFFF,
                             0x7F800000, 0xFF800000, 0x7FC00000, 0xFFC00001, 0x7F800001, 0xFFBFFFFF, 0x7FFFFFFF, 0x20000000, 0x1FFFFFFF, 0x5F800000};
  switch (kind) {
    case 0: return Bits(float(int(Below(2001)) - 1000) / float(1 + Below(64)));
    case 1: return u32(Random());
    case 2: return edge[Below(sizeof(edge) / 4)];
    case 3: return (u32(Random()) & 0x807FFFFF) | Below(8) << 23;            // the smallest, and denormals
    case 4: return (u32(Random()) & 0x807FFFFF) | (0x3F + Below(3)) << 23;  // their products are the smallest
    case 5: return Below(3) ? 0 : Bits(Below(2) ? 1.0f : -1.0f);
    default: return (u32(Random()) & 0x807FFFFF) | (100 + Below(56)) << 23;
  }
}

// Guest memory: two arenas, a stack, the game's constants; cards for all of it.
struct Area {
  u32 at, bytes;
};
static constexpr Area kAreas[] = {{0x40000000, 0x10000}, {0x70000000, 0x8000}, {0x82000000, 0x1000}, {0x82AEC000, 0x1000}};
static constexpr u32 kObjects = 0x40000000, kStack = 0x70004000;
static constexpr size_t kBytes = 0x1A000, kCards = 0x100000;
static bool Inside(u32 va, u32 n) {
  for (const Area& a : kAreas)
    if (va >= a.at && u64(va) + n <= u64(a.at) + a.bytes) return true;
  return false;
}
struct Guest {
  std::vector<u8> bytes = std::vector<u8>(kBytes), cards = std::vector<u8>(0x20);
  void Take() {
    size_t o = 0;
    for (const Area& a : kAreas) std::memcpy(&bytes[o], base + a.at, a.bytes), o += a.bytes;
    std::memcpy(cards.data(), base + (kObjects >> 12), 0x20);
  }
  void Give() const {
    size_t o = 0;
    for (const Area& a : kAreas) std::memcpy(base + a.at, &bytes[o], a.bytes), o += a.bytes;
    std::memcpy(base + (kObjects >> 12), cards.data(), 0x20);
  }
  static u32 Va(size_t o) {
    for (const Area& a : kAreas) {
      if (o < a.bytes) return a.at + u32(o);
      o -= a.bytes;
    }
    return 0;
  }
};

struct Native {
  const char* name;
  // One case's memory and registers (r(k): the context's register k); false: outside the arenas, another case.
  std::function<bool(const std::function<u64&(int)>& r)> prepare;
  u32 live_r, live_v;          // what a caller reads afterwards (hand_live_out.h, native_vec_read.h)
  u32 frame_from, frame_size;  // the reference path's own frame, relative to r1 at the entry
  std::vector<int> scratch;    // float registers the new form leaves alone where hand_live_out.h says nobody reads them
};

static bool PrepareChain(const std::function<u64&(int)>& r) {
  const bool odd = Below(16) == 0;
  const int k1 = int(Below(8)), k2 = Below(3) ? k1 : int(Below(8));
  const u32 path = Below(4), O = kObjects + 0x1000 + (odd ? Below(0x4000) : Below(0x400) * 16);
  u32 a = kObjects + 0x7000 + (odd ? Below(0x2000) : Below(0x200) * 16), b = kObjects + 0xB000 + (odd ? Below(0x2000) : Below(0x200) * 16);
  if (Below(40) == 0) a = O + Below(4096) - 2048 - 1596;  // over the object
  if (Below(40) == 0) b = O + Below(2048) - 200;
  const auto fill = [](u32 va, int n, int kind) {
    for (int i = 0; i < n; ++i) Put(va + 4 * i, Word(kind));
  };
  fill(O + 192, 16, k2), fill(O + 256, 16, k1), fill(a + 1596, 16, Below(4) ? k1 : k2), fill(b, 16, Below(4) ? k2 : k1);
  fill(O + 1504, 3, k1), fill(O + 1660, 3, k2), fill(b + 100, 3, k1);
  const int first = Below(4) ? -1 : int(Below(8));
  for (int i = 0; i < 16; ++i) Put(0x82AEC618 + 4 * i, first < 0 ? (i % 5 ? 0 : 0x3F800000) : Word(first));
  Put(0x82000B34, Below(16) ? 0 : Word(Below(8))), Put(0x82000B38, Below(16) ? 0x3F800000 : Word(Below(8)));
  base[O + 1678] = u8(path & 1 ? 1 + Below(255) : Below(2));
  base[b + 150] = u8(Below(2) ? 1 : Below(256));
  Put(O + 1728, path & 1 ? a : base[O + 1678] ? 0 : Below(2) * a);
  Put(O + 1788, path & 2 ? b : 0);
  if (Below(300) == 0) Put(O + 1788, u32(Random()));
  if (Below(300) == 0) Put(O + 1728, u32(Random()));
  r(3) = r(3) << 32 | O;
  r(1) = r(1) << 32 | (kStack + Below(0x80) * 16);
  const u32 aa = Get(O + 1728), bb = Get(O + 1788);
  return (!aa || !base[O + 1678] || Inside(aa + 1596, 64)) && (!bb || Inside(bb, 152));
}

static const Native kNativeList[] = {
    {"chain", PrepareChain, 0x77A, 1u << 1, u32(-176), 400, {11, 12, 13}},  // sub_82277E70
};

int main(int argc, char** argv) {
  if (argc < 3) return 2;
  const long cases = std::atol(argv[2]);
  if (argc > 3) state ^= std::strtoull(argv[3], nullptr, 10) * 0x9E3779B97F4A7C15ull;
  Machine m(argv[1], F::functions, F::function_count);
  base = static_cast<u8*>(VirtualAlloc(nullptr, (size_t(1) << 32) + 65536, MEM_RESERVE, PAGE_NOACCESS));
  for (const Area& a : kAreas)
    if (!base || !VirtualAlloc(base + a.at, a.bytes + 4096, MEM_COMMIT, PAGE_READWRITE)) return 2;
  if (!VirtualAlloc(base, kCards, MEM_COMMIT, PAGE_READWRITE)) return 2;
  m.Call("set_base", {P(base)});
  alignas(64) static u8 contexts[3][16384];
  size_t at[97];
  for (int k = 0; k < 97; ++k) at[k] = m.Call("context_at", {P(contexts[0]), u64(k)});
  if (at[96] > sizeof(contexts[0])) return 2;
  _MM_SET_FLUSH_ZERO_MODE(_MM_FLUSH_ZERO_ON), _MM_SET_DENORMALS_ZERO_MODE(_MM_DENORMALS_ZERO_ON);  // the mode the console's build stays in
  int bad = 0;
  // The exact single load: every denormal and zero, and words of every kind; the double by arithmetic on the bits.
  const auto load = [&](u32 w) {
    u64 want = u64(w >> 31) << 63;
    const u32 e = w >> 23 & 0xFF, f = w & 0x7FFFFF;
    if (e == 0xFF) want |= u64(0x7FF) << 52 | (f ? u64(f | 0x400000) << 29 : 0);
    else if (e) want |= u64(e + 896) << 52 | u64(f) << 29;
    else if (f) want |= u64(896 - (__builtin_clz(f) - 9)) << 52 | (u64(f) << (__builtin_clz(f) - 8 + 29) & 0xFFFFFFFFFFFFFull);
    for (const char* form : {"lfs_bits", "lfs_float"}) {
      if (form[4] == 'f') m.s.v[0] = {};
      const u64 got = m.Call(form, {w});
      if (got != want && ++bad <= 5) std::printf("%s of %08x: %016llx, not %016llx\n", form, w, (unsigned long long)got, (unsigned long long)want);
    }
  };
  for (u32 f = 0; f < 0x800000; f += 1 + (f > 64) * Below(16)) load(f), load(f | 0x80000000u);
  for (int i = 0; i < 200000; ++i) load(Word(i % 8));
  std::printf("the exact single load: %d differ\n", bad);
  for (const Native& n : kNativeList) {
    const u32 live_f = u32(m.Call((std::string(n.name) + "_live_f").c_str(), {}));
    long ran[3] = {}, declined = 0, now = 0, against = 0, nans = 0, wrong = 0;
    Guest before, a, b;
    for (long k = 0; k < cases; ++k) {
      if (k % 256 == 0)
        for (const Area& area : kAreas)
          for (u32 i = 0; i < area.bytes; i += 8) {
            const u64 v = Random();
            std::memcpy(base + area.at + i, &v, 8);
          }
      for (int i = 0; i < 0x20; ++i) base[(kObjects >> 12) + i] = u8(Below(4) == 0);
      for (size_t i = 0; i < at[96]; i += 8) {
        const u64 v = Random();
        std::memcpy(contexts[0] + i, &v, 8);
      }
      if (!n.prepare([&](int r) -> u64& { return *reinterpret_cast<u64*>(contexts[0] + at[r]); })) continue;
      const u32 r1 = u32(*reinterpret_cast<u64*>(contexts[0] + at[1])), f0 = r1 + n.frame_from;
      std::memcpy(contexts[1], contexts[0], at[96]), std::memcpy(contexts[2], contexts[0], at[96]);
      before.Take();
      const auto run = [&](const char* form, u8* ctx, Guest& after) {
        before.Give();
        const bool r = m.Call((std::string(n.name) + form).c_str(), {P(ctx), P(base)}) & 1;
        return after.Take(), r;
      };
      const bool r_old = run("_old", contexts[0], a), r_new = run("_new", contexts[1], b);
      bool differs = false, only_nan = true;
      std::string what;
      const auto word = [&](const u8* x, const u8* y, bool guest, const std::string& where) {
        u32 p, q;
        std::memcpy(&p, x, 4), std::memcpy(&q, y, 4);
        if (p == q) return;
        if (guest) p = __builtin_bswap32(p), q = __builtin_bswap32(q);
        if (!IsNan(p) || !IsNan(q)) {
          if (only_nan) what = where;
          only_nan = false;
        }
        differs = true;
      };
      const auto whole = [&](const u8* x, const u8* y, const std::string& where) {  // a float register: a NaN's low word is no NaN by itself
        double p, q;
        std::memcpy(&p, x, 8), std::memcpy(&q, y, 8);
        if (std::memcmp(x, y, 8) == 0) return;
        if (p == p || q == q) {
          if (only_nan) what = where;
          only_nan = false;
        }
        differs = true;
      };
      const auto memory = [&](const Guest& x, const Guest& y, bool frame) {
        const size_t skew = u32(*reinterpret_cast<u64*>(contexts[2] + at[3])) & 3;
        for (size_t i = 0; i < kBytes; i += 4) {
          const size_t o = i < kAreas[0].bytes - 4 ? i + skew : i;
          if (frame && Guest::Va(o) - f0 < n.frame_size) continue;
          char where[64];
          if (std::memcmp(&x.bytes[o], &y.bytes[o], 4)) std::snprintf(where, 64, "memory at %#x", Guest::Va(o)), word(&x.bytes[o], &y.bytes[o], true, where);
        }
      };
      if (!r_old && r_new) {
        ++now;  // the older form declined (a signalling NaN): the reference path says what is right
      } else if (r_old != r_new) {
        differs = true, only_nan = false, what = "declined";
      } else {
        memory(a, b, false);
        if (a.cards != b.cards) differs = true, only_nan = false, what = "a card";
        for (size_t i = 0; i < at[96]; i += 4) {
          bool dead = false;
          for (int f : n.scratch) dead |= i >= at[32 + f] && i < at[32 + f] + 8;
          if (!dead) word(contexts[0] + i, contexts[1] + i, false, "the context at " + std::to_string(i));
        }
      }
      if (!r_new) ++declined;
      if (m.Call("was_reached", {})) differs = true, only_nan = false, what = "a call out of the native";
      if (r_new) run("_ref", contexts[2], a);
      if (r_new && !m.Call("was_reached", {})) {
        ++against;
        memory(a, b, true);
        for (int i = 0; i < 11; ++i)
          if (n.live_r >> i & 1)
            for (int h = 0; h < 8; h += 4) word(contexts[2] + at[i] + h, contexts[1] + at[i] + h, false, "r" + std::to_string(i));
        for (int f : n.scratch)
          if (live_f >> f & 1)
            whole(contexts[2] + at[32 + f], contexts[1] + at[32 + f], "f" + std::to_string(f));
        for (int i = 0; i < 14; ++i)
          if (n.live_v >> i & 1)
            for (int h = 0; h < 16; h += 4) word(contexts[2] + at[64 + i] + h, contexts[1] + at[64 + i] + h, false, "v" + std::to_string(i));
      }
      ++ran[0];
      if (differs && only_nan) ++nans;
      if (differs && !only_nan && ++wrong <= 5) std::printf("%s, case %ld: %s\n", n.name, k, what.c_str());
      before.Give();
    }
    std::printf("%s: %ld cases, %ld declined, %ld more taken than before, %ld against the reference path; %ld differ, %ld in which of two NaNs\n", n.name, ran[0],
                declined, now, against, wrong, nans);
    bad += wrong != 0 || against < ran[0] / 4;
  }
  return bad;
}
