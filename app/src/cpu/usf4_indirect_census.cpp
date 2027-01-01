// Temporary Switch indirect-call census (enabled only with -DUSF4_INDIRECT_CENSUS_SWITCH).
// Records (function, site, target) call counts in a fixed lock-free hash table and periodically
// dumps sdmc:/switch/usf4-nx/indirect_census.txt in the format tools/indirect_promotions.py reads.
#ifdef USF4_INDIRECT_CENSUS_SWITCH

#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <algorithm>
#include <unordered_map>
#include <vector>

#if defined(__SWITCH__)
#include <switch.h>
#endif

namespace {

constexpr uint32_t kTableSize = 1u << 17;  // 131072 slots (~2 MB in .bss)
constexpr uint32_t kTableMask = kTableSize - 1u;
constexpr uint32_t kMaxProbes = 64;

struct CensusSlot {
  // key_hi = (uint64_t(function) << 32) | site; empty if 0
  std::atomic<uint64_t> site_key{0};
  std::atomic<uint32_t> target{0};
  std::atomic<uint64_t> count{0};
};

CensusSlot g_slots[kTableSize];
std::atomic<uint64_t> g_total_calls{0};
std::atomic<uint64_t> g_overflow_calls{0};
std::atomic<uint64_t> g_last_dump_ticks{0};
std::atomic<int> g_dumping{0};
std::atomic<int> g_atexit_registered{0};

inline uint32_t HashKey(uint32_t fn, uint32_t site, uint32_t target) {
  uint64_t h = (uint64_t(fn) * 0x9E3779B97F4A7C15ULL) ^ (uint64_t(site) * 0xBF58476D1CE4E5B9ULL) ^
               (uint64_t(target) * 0x94D049BB133111EBULL);
  h ^= h >> 30;
  h *= 0xBF58476D1CE4E5B9ULL;
  h ^= h >> 27;
  return static_cast<uint32_t>(h) & kTableMask;
}

inline uint64_t NowTicks() {
#if defined(__SWITCH__)
  return armGetSystemTick();
#else
  return 0;
#endif
}

inline uint64_t DumpIntervalTicks() {
#if defined(__SWITCH__)
  return 19200000ULL * 20ULL;  // 20 seconds at 19.2 MHz Switch system tick
#else
  return 0;
#endif
}

void DumpCensus() noexcept {
  int expected = 0;
  if (!g_dumping.compare_exchange_strong(expected, 1, std::memory_order_acquire)) {
    return;
  }

  struct SiteData {
    uint64_t total = 0;
    std::vector<std::pair<uint32_t, uint64_t>> targets;
  };
  std::unordered_map<uint64_t, SiteData> by_site;
  by_site.reserve(4096);

  for (uint32_t i = 0; i < kTableSize; ++i) {
    uint64_t sk = g_slots[i].site_key.load(std::memory_order_relaxed);
    if (sk == 0) continue;
    uint32_t t = g_slots[i].target.load(std::memory_order_relaxed);
    uint64_t c = g_slots[i].count.load(std::memory_order_relaxed);
    if (c == 0) continue;
    auto& sd = by_site[sk];
    sd.total += c;
    sd.targets.emplace_back(t, c);
  }

  FILE* f = std::fopen("sdmc:/switch/usf4-nx/indirect_census.txt", "w");
  if (f) {
    std::fprintf(f, "# USF4 Switch indirect call census: total=%llu overflow=%llu sites=%zu\n",
                 static_cast<unsigned long long>(g_total_calls.load(std::memory_order_relaxed)),
                 static_cast<unsigned long long>(g_overflow_calls.load(std::memory_order_relaxed)),
                 by_site.size());
    for (auto& kv : by_site) {
      const uint32_t fn = static_cast<uint32_t>(kv.first >> 32);
      const uint32_t site = static_cast<uint32_t>(kv.first & 0xFFFFFFFFu);
      auto& sd = kv.second;
      std::sort(sd.targets.begin(), sd.targets.end(),
                [](const auto& a, const auto& b) { return a.second > b.second; });
      std::fprintf(f, "%08X %u %llu", fn, site, static_cast<unsigned long long>(sd.total));
      const size_t limit = std::min<size_t>(sd.targets.size(), 8);
      uint64_t other = 0;
      for (size_t j = 0; j < sd.targets.size(); ++j) {
        if (j < limit) {
          std::fprintf(f, " %08X:%llu", sd.targets[j].first,
                       static_cast<unsigned long long>(sd.targets[j].second));
        } else {
          other += sd.targets[j].second;
        }
      }
      if (other > 0) {
        std::fprintf(f, " other:%llu", static_cast<unsigned long long>(other));
      }
      std::fputc('\n', f);
    }
    std::fclose(f);
  }

  g_dumping.store(0, std::memory_order_release);
}

void DumpOnExit() { DumpCensus(); }

}  // namespace

extern "C" void RexIndirectCensus(unsigned function, unsigned site, unsigned target) noexcept {
  const uint64_t sk = (uint64_t(function) << 32) | uint64_t(site);
  uint32_t idx = HashKey(function, site, target);

  for (uint32_t probe = 0; probe < kMaxProbes; ++probe) {
    CensusSlot& s = g_slots[(idx + probe) & kTableMask];
    uint64_t cur_sk = s.site_key.load(std::memory_order_relaxed);
    if (cur_sk == sk) {
      uint32_t cur_t = s.target.load(std::memory_order_relaxed);
      if (cur_t == target) {
        s.count.fetch_add(1, std::memory_order_relaxed);
        goto done;
      }
      continue;
    }
    if (cur_sk == 0) {
      uint64_t expected = 0;
      if (s.site_key.compare_exchange_strong(expected, sk, std::memory_order_relaxed)) {
        s.target.store(target, std::memory_order_relaxed);
        s.count.fetch_add(1, std::memory_order_relaxed);
        goto done;
      }
      // Race lost: re-check if same (sk, target)
      if (expected == sk && s.target.load(std::memory_order_relaxed) == target) {
        s.count.fetch_add(1, std::memory_order_relaxed);
        goto done;
      }
    }
  }
  g_overflow_calls.fetch_add(1, std::memory_order_relaxed);

done:
  const uint64_t n = g_total_calls.fetch_add(1, std::memory_order_relaxed) + 1;
  if ((n & 0x3FFFFULL) == 0) {
    int reg = 0;
    if (g_atexit_registered.compare_exchange_strong(reg, 1, std::memory_order_relaxed)) {
      std::atexit(DumpOnExit);
    }
    const uint64_t now = NowTicks();
    const uint64_t last = g_last_dump_ticks.load(std::memory_order_relaxed);
    if (last == 0) {
      uint64_t exp0 = 0;
      g_last_dump_ticks.compare_exchange_strong(exp0, now, std::memory_order_relaxed);
    } else if (now - last >= DumpIntervalTicks()) {
      uint64_t exp = last;
      if (g_last_dump_ticks.compare_exchange_strong(exp, now, std::memory_order_relaxed)) {
        DumpCensus();
      }
    }
  }
}

#endif  // USF4_INDIRECT_CENSUS_SWITCH
