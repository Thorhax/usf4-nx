// Port 1487 (2026-12-27): rex/system/page_entry.h, a guest heap's page entries as words, beside BaseHeap's loops as they were (field by field, on
// the 16-byte entry): 400,000 random allocations, commits, decommits, protections, releases and questions on two tables. Also the entry's
// size and the saved word, and Memory's answers by address (LookupHeap, GetPhysicalAddress) against the compares they replace.
//
//   clang++ -std=c++23 -O2 -Isdk/include tools/tests/page_entry_test.cpp -o page_entry_test && ./page_entry_test
#include <rex/system/page_entry.h>

#include <cstdio>
#include <random>
#include <vector>

using namespace rex::memory;

int failures = 0;
void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  if (!ok) ++failures;
}

union Before {  // as it was
  uint64_t qword;
  struct {
    uint32_t base_address : 20;
    uint32_t region_page_count : 20;
    uint32_t allocation_protect : 4;
    uint32_t current_protect : 4;
    uint32_t state : 2;
    uint32_t reserved : 14;
  };
};
constexpr uint32_t kReserve = 1, kCommit = 2, kRead = 1, kWrite = 2, kWriteCombine = 8;

int main() {
  Check(sizeof(PageEntry) == 8 && sizeof(Before) == 16, "8 bytes, 16 before");
  constexpr uint32_t kPages = 700;
  std::vector<PageEntry> now(kPages, PageEntry{});
  std::vector<Before> before(kPages);
  for (Before& b : before) b.qword = 0;
  uint32_t free_now = kPages, free_before = kPages;
  std::mt19937 rng(1487);
  uint64_t wrong = 0, made = 0, did[8] = {};
  for (int step = 0; step < 400000; ++step) {
    const uint32_t what = rng() % 8, first = rng() % kPages, protect = rng() % 16, state = 1 + rng() % 3;
    uint32_t last = first + rng() % (rng() % 4 ? 5 : 90);
    if (last >= kPages) last = kPages - 1;
    const uint32_t count = last - first + 1;
    ++did[what];
    switch (what) {
      case 0: {  // AllocFixed with a reserve, AllocRange
        for (uint32_t i = first; i <= last; ++i) {
          Before& e = before[i];
          if (!e.state) free_before--;
          e.base_address = first, e.region_page_count = count, e.allocation_protect = protect, e.current_protect = protect;
          e.state = kReserve | state;
        }
        free_now -= page_entry::Assign(now.data(), first, last, 0, page_entry::Word(first, count, protect, protect, kReserve | state));
        break;
      }
      case 1: {  // AllocFixed, a commit alone
        for (uint32_t i = first; i <= last; ++i) before[i].allocation_protect = protect, before[i].current_protect = protect, before[i].state = kReserve | kCommit;
        page_entry::Change(now.data(), first, last, page_entry::Word(~0u, ~0u, 0, 0, 0), page_entry::Word(0, 0, protect, protect, kReserve | kCommit));
        for (uint32_t i = 0; i < kPages && step % 64 == 0; ++i) wrong += (now[i].state == 0) != (before[i].state == 0);
        free_now = free_before = 0;  // (counted again: a commit of a free page is not counted by either)
        for (uint32_t i = 0; i < kPages; ++i) free_now += !now[i].state, free_before += !before[i].state;
        break;
      }
      case 2:  // Decommit
        for (uint32_t i = first; i <= last; ++i) before[i].state &= ~kCommit;
        page_entry::Change(now.data(), first, last, ~page_entry::Word(0, 0, 0, 0, kCommit), 0);
        free_now = free_before = 0;
        for (uint32_t i = 0; i < kPages; ++i) free_now += !now[i].state, free_before += !before[i].state;
        break;
      case 3: {  // Release
        const Before e = before[first];
        wrong += page_entry::StartsRegion(now[first], first) != (e.base_address == first && e.region_page_count != 0);
        if (e.base_address != first || !e.region_page_count || first + e.region_page_count > kPages) break;
        for (uint32_t i = first; i < first + e.region_page_count; ++i) free_before += before[i].state != 0, before[i].qword = 0;
        for (uint32_t i = first; i < first + e.region_page_count; ++i) free_now += now[i].state != 0, now[i].qword = 0;
        break;
      }
      case 4: {  // Protect
        uint32_t base = 0xFFFFFFFFu;
        page_entry::Differs want = page_entry::Differs::kNot;
        for (uint32_t i = first; i <= last && want == page_entry::Differs::kNot; ++i) {
          if (base == 0xFFFFFFFFu) base = before[i].base_address;
          else if (base != before[i].base_address) {
            want = page_entry::Differs::kRegion;
            break;
          }
          if (!(before[i].state & kCommit)) want = page_entry::Differs::kState;
        }
        wrong += page_entry::FindOther(now.data(), first, last, kCommit) != want;
        if (want != page_entry::Differs::kNot) break;
        ++made;
        for (uint32_t i = first; i <= last; ++i) before[i].current_protect = protect;
        page_entry::Change(now.data(), first, last, ~page_entry::Word(0, 0, 0, ~0u, 0), page_entry::Word(0, 0, 0, protect, 0));
        break;
      }
      case 5: {  // QueryRegionInfo
        const Before s = before[first];
        uint32_t size = 0, got;
        if (s.state) {
          for (uint32_t i = first; i < s.base_address + s.region_page_count && i < kPages; ++i) {
            if (before[i].base_address != s.base_address || before[i].state != s.state || before[i].current_protect != s.current_protect) break;
            size += 4096;
          }
          got = page_entry::AlikeUntil(now.data(), first, std::min(kPages, uint32_t(now[first].base_address + now[first].region_page_count)),
                                       now[first].qword, page_entry::Word(~0u, 0, 0, ~0u, ~0u));
        } else {
          for (uint32_t i = first; i < kPages && !before[i].state; ++i) size += 4096;
          got = page_entry::AlikeUntil(now.data(), first, kPages, 0, page_entry::Word(0, 0, 0, 0, ~0u));
        }
        wrong += (got - first) * 4096 != size;
        break;
      }
      default: {  // QueryRangeAccess
        bool readable = true, writable = true;
        for (uint32_t i = first; i <= last; ++i) {
          const uint32_t p = before[i].current_protect;
          if (!(p & kRead)) readable = false;
          if (!(p & kWrite) && !(p & kWriteCombine)) writable = false;
        }
        const page_entry::Access a = page_entry::AccessOf(now.data(), first, last, kRead, kWrite);
        wrong += a.readable != readable || a.writable != writable;
      }
    }
    if (step % 16 == 0)
      for (uint32_t i = 0; i < kPages; ++i) wrong += now[i].qword != before[i].qword;  // the word Save writes, too
    wrong += free_now != free_before;
  }
  std::printf("  %llu protections made of %llu asked, %llu wrong\n", (unsigned long long)made, (unsigned long long)did[4], (unsigned long long)wrong);
  Check(!wrong && made > 500, "the same entries, counts, refusals and answers");

  // Release: only a region's first page, and never a free page (a heap's first one has the base of a free entry: 0).
  Check(page_entry::StartsRegion({page_entry::Word(0, 3, 0, 0, kReserve)}, 0) && page_entry::StartsRegion({page_entry::Word(7, 1, 0, 0, kReserve)}, 7) &&
            !page_entry::StartsRegion({page_entry::Word(7, 3, 0, 0, kReserve)}, 8) && !page_entry::StartsRegion({0}, 0) && !page_entry::StartsRegion({0}, 7),
        "a region's start, not a free page");

  // LookupHeap: the heap by the address's first digit, but for two holes; GetPhysicalAddress: base and offset of the physical ones.
  uint64_t other = 0;
  const auto HeapBefore = [](uint32_t a) {
    if (a < 0x40000000) return 0;
    if (a < 0x7F000000) return 1;
    if (a < 0x80000000) return -1;
    if (a < 0x90000000) return 2;
    if (a < 0xA0000000) return 3;
    if (a < 0xC0000000) return 4;
    if (a < 0xE0000000) return 5;
    return a < 0xFFD00000 ? 6 : -1;
  };
  static const int kHeapAt[16] = {0, 0, 0, 0, 1, 1, 1, 1, 2, 3, 4, 4, 5, 5, 6, 6};
  static const uint32_t kBase[7] = {0, 0x40000000, 0x80000000, 0x90000000, 0xA0000000, 0xC0000000, 0xE0000000};
  for (uint64_t k = 0; k < 0x100000000ull; k += 0x1000) {
    for (uint32_t a : {uint32_t(k), uint32_t(k + 0xFFF)}) {
      const int was = HeapBefore(a);
      other += was != (a - 0x7F000000u < 0x01000000u || a >= 0xFFD00000u ? -1 : kHeapAt[a >> 28]);
      const uint32_t physical = was < 4 ? 0xFFFFFFFFu : a - kBase[was] + (kBase[was] >= 0xE0000000u ? 0x1000u : 0u);
      other += physical != (a < 0xA0000000u || a >= 0xFFD00000u ? 0xFFFFFFFFu : (a & 0x1FFFFFFFu) + (a >= 0xE0000000u ? 0x1000u : 0u));
    }
  }
  Check(!other, "every page's heap and physical address");
  std::printf("page_entry_test: %s\n", failures ? "FAIL" : "PASS");
  return failures != 0;
}
