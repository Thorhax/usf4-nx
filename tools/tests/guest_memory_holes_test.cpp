// Port 990 (2026-12-26): sdk/src/core/guest_memory_switch.cpp against a pretend kernel, on the PC: a page that a view lacks is
// mapped at its first access, waited for or refused, and never faulted on for ever. After clos2-nx's
// sdk/tests/guest_memory_shortage_test.cpp (jetstrike94, GPL-3.0), with Enslaved-NX's case (0xD401 for a page in use).
//
//   python tools/tests/guest_memory_holes_test.py          (it cuts the file before the TLB test, which is ARM assembly)
//   python tools/tests/guest_memory_holes_test.py --old    the same with the key off (switch_gm_heal_holes = false), to see
//                                                          the endless faults the port is about: its failures are expected
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>
#include <random>
#include <set>
#include <vector>

typedef uint32_t Result;
typedef uint32_t Handle;
typedef uint32_t u32;
typedef uint64_t u64;
typedef uint8_t u8;
struct VirtmemReservation { int x; };
struct MemoryInfo { u64 addr, size; u32 type, attr, perm, ipc, dev, pad; };
#define R_SUCCEEDED(r) ((r) == 0)
#define R_FAILED(r) ((r) != 0)
enum { Perm_R = 1, Perm_Rw = 3, MemType_Unmapped = 0, INVALID_HANDLE = 0, CUR_PROCESS_HANDLE = 0xFFFF8001 };

namespace fake {
std::map<u64, u64> pages;     // what the kernel has in the window: its page -> the shadow page behind it
std::set<u64> busy;           // shadow pages in use (an IPC call, a device map): no map takes them, 0xD401
int short_for = 0;            // the next n maps answer 0xCE01
int short_after = -1;         // after n good maps every map answers 0xCE01
bool never = false;           // every map answers 0xCE01
int unmap_short_for = 0;      // the next n unmaps answer 0xCE01
int alias_stays_for = 0;      // port 1301: the next n code aliases do not come down
int frees = 0;                // port 1301: backings given back
u64 keep_lo = 0, keep_hi = 0; // port 1300: the reservation there is while the window is looked for
bool no_room = false;         // port 1300: nothing is found while there is one
int finds = 0;
u64 now_ns = 1000000000;
int sleeps = 0, maps = 0, unmaps = 0;
void reset() {
  busy.clear();
  short_for = unmap_short_for = 0;
  short_after = -1;
  never = false;
  sleeps = maps = unmaps = 0;
}
}  // namespace fake

static Handle envGetOwnProcessHandle() { return 7; }
static void virtmemLock() {}
static void virtmemUnlock() {}
static u8* g_fake_tls = nullptr;  // port 1300: the main thread's local page while the window is looked for
static void* armGetTls() { static thread_local int me; return g_fake_tls ? static_cast<void*>(g_fake_tls) : &me; }
enum { InfoType_AslrRegionAddress = 12, InfoType_AslrRegionSize = 13 };
static Result svcGetInfo(u64* out, u32 type, Handle, u64) {
  *out = type == InfoType_AslrRegionAddress ? 0x8000000ull : 0x7FF8000000ull;  // a 39-bit address space
  return 0;
}
static u64 armGetSystemTick() { return fake::now_ns += 1000; }
static u64 armTicksToNs(u64 t) { return t; }
static u64 g_next = 0x4000000000ull;
static void* virtmemFindAslr(size_t size, size_t) {
  ++fake::finds;
  if (fake::keep_hi && fake::no_room) return nullptr;
  if (fake::keep_hi > g_next && fake::keep_lo < g_next + size) g_next = fake::keep_hi;
  const u64 a = g_next;
  g_next += size + 0x1000000;
  return reinterpret_cast<void*>(a);
}
static void* virtmemFindCodeMemory(size_t size, size_t) {  // real memory: RexGmZero writes there (left to the process's end)
  void* const p = std::calloc(size + 0x1000, 1);
  return reinterpret_cast<void*>((reinterpret_cast<u64>(p) + 0xFFF) & ~0xFFFull);
}
static VirtmemReservation* virtmemAddReservation(void* at, size_t size) {
  static VirtmemReservation window, keep_out;
  if (size <= 0x40000000) return &window;
  fake::keep_lo = reinterpret_cast<u64>(at);
  fake::keep_hi = fake::keep_lo + size;
  return &keep_out;
}
static void virtmemRemoveReservation(VirtmemReservation*) { fake::keep_lo = fake::keep_hi = 0; }
static Result svcMapProcessCodeMemory(Handle, u64, u64, u64) { return 0; }
static Result svcUnmapProcessCodeMemory(Handle, u64, u64, u64) {
  if (fake::alias_stays_for > 0) { --fake::alias_stays_for; return 0xD401; }
  return 0;
}
// The shadow's takes permissions; a view's pages do not (the console's ProcessMem state).
static Result svcSetProcessMemoryPermission(Handle, u64 a, u64, u32) {
  return a >= 0x4000000000ull && a < g_next ? 0xD401 : 0;
}
static void svcSleepThread(int64_t ns) { ++fake::sleeps; fake::now_ns += u64(ns); }
static Result svcQueryMemory(MemoryInfo* mi, u32*, u64 a) {
  *mi = {};
  mi->type = fake::pages.count(a & ~0xFFFull) ? 0x10 : MemType_Unmapped;
  return 0;
}
static Result svcMapProcessMemory(void* dst, Handle, u64 src, u64 len) {
  ++fake::maps;
  if (fake::never) return 0xCE01;
  if (fake::short_for > 0) { --fake::short_for; return 0xCE01; }
  if (fake::short_after == 0) return 0xCE01;
  const u64 d = reinterpret_cast<u64>(dst);
  for (u64 p = 0; p < len; p += 0x1000)  // all or nothing, as the kernel
    if (fake::pages.count(d + p) || fake::busy.count(src + p)) return 0xD401;
  for (u64 p = 0; p < len; p += 0x1000) fake::pages[d + p] = src + p;
  if (fake::short_after > 0) --fake::short_after;
  return 0;
}
static Result svcUnmapProcessMemory(void* dst, Handle, u64, u64 len) {
  ++fake::unmaps;
  if (fake::unmap_short_for > 0) { --fake::unmap_short_for; return 0xCE01; }
  const u64 d = reinterpret_cast<u64>(dst);
  for (u64 p = 0; p < len; p += 0x1000)
    if (!fake::pages.count(d + p)) return 0xD401;
  for (u64 p = 0; p < len; p += 0x1000) fake::pages.erase(d + p);
  return 0;
}
#ifdef _WIN32
#include <malloc.h>
static void* memalign(size_t a, size_t n) { return _aligned_malloc(n, a); }
static void CountedFree(void* p) { fake::frees += p != nullptr; _aligned_free(p); }
#else
static void CountedFree(void* p) { fake::frees += p != nullptr; std::free(p); }
#endif
#define free CountedFree

#include "guest_memory_cut.inc"

static int g_failed = 0;
#define CHECK(x) \
  do { if (!(x)) { ++g_failed; std::printf("  FAILED line %d: %s\n", __LINE__, #x); } } while (0)

enum Outcome { kThere, kThroughShadow, kEnded, kForEver, kNotAccessible };
static u32 g_why = 0;

// HandleSwitchException's order for one access: again until the page is there. `atomic`: an access that rex_decode.h does not
// know. kForEver: still faulting after 200,000 tries (the freeze). page_faults: the page is there and faults all the same.
static Outcome Access(u64 a, bool atomic = false, bool page_faults = false) {
  for (int i = 0; i < 200000; ++i) {
    fake::now_ns += 10000;  // a fault's way through the kernel
    if (fake::pages.count(a & ~0xFFFull) && !page_faults) return kThere;
    g_why = 0;
    const RexGmFault f = RexGmFaultInResult(a, &g_why);
    if (f == REX_GM_FAULT_RETRY) continue;
    if (f == REX_GM_FAULT_REFUSED) {  // ServeRefusedFault
      if (g_why != REX_GM_ERR_OUT_OF_BLOCKS) {
        if (!atomic) { CHECK(RexGmShadowFor(a) != nullptr); return kThroughShadow; }
        if (RexGmRefusedWait(a)) continue;
      }
      return kEnded;
    }
    size_t len = 0x1000;
    RexGmAccess acc = REX_GM_NONE;
    if (!RexGmQueryProtect(reinterpret_cast<u8*>(a), &len, &acc) || acc != REX_GM_WRITE) return kNotAccessible;
    // "accessible": the SDK's handler answers "handled" and the access is made again
  }
  return kForEver;
}

int main(int argc, char** argv) {
  const bool heal = !(argc > 1 && std::strcmp(argv[1], "old") == 0);
  constexpr size_t kView = 0x20000000;
  RexGmSetHealHoles(heal, 0);
  // Port 1300: the search would find the window right over the thread-local region; it ends up behind the span.
  g_fake_tls = reinterpret_cast<u8*>(g_next + 0x10000);
  u8* const base = RexGmInit(0x40000000);
  {
    uint64_t tls = 0, lo = 0, hi = 0;
    CHECK(RexGmTlsSpan(&tls, &lo, &hi) == 1 && tls == reinterpret_cast<u64>(g_fake_tls));
    CHECK(lo == tls - (64ull << 30) && hi == tls + (64ull << 30) && reinterpret_cast<u64>(base) >= hi);
    CHECK(fake::finds == 1 && fake::keep_hi == 0 && (reinterpret_cast<u64>(base) & 0x1FFFFF) == 0);
  }
  g_fake_tls = nullptr;
  RexGmAddView(base, 0, kView);
  RexGmAddView(base + kView, 0, kView);  // the same memory a second time
  const auto at = [&](size_t off) { return reinterpret_cast<u64>(base) + off; };
  const auto shadow_of = [&](size_t off) { return reinterpret_cast<u64>(RexGmShadowFor(at(off))); };
  const auto fresh = [&](size_t off) { fake::reset(); CHECK(RexGmCommit(off, 0x400000, REX_GM_WRITE)); };
  const auto mapped_of = [&](size_t off) {
    size_t n = 0;
    for (size_t p = 0; p < 0x400000; p += 0x1000) n += fake::pages.count(at(off + p));
    return n;
  };
  // Every page of the window has the right memory behind it, and RexGmMappedBytes counts what is there.
  const auto consistent = [&] {
    bool ok = true;
    for (const auto& [page, behind] : fake::pages) {
      const u64 want = reinterpret_cast<u64>(RexGmShadowFor(page));
      if (behind != 1 && behind != want) ok = false;
    }
    return ok;
  };
  const auto step = [](const char* s) { std::printf("%s\n", s); };

  step("1 nothing wrong: one map, no wait");
  fresh(0);
  CHECK(Access(at(0x1234)) == kThere);
  CHECK(fake::maps == 1 && fake::sleeps == 0 && mapped_of(0) == 1024);

  step("2 out of blocks for a moment: it waits, then goes on");
  fresh(0x400000);
  fake::short_for = 7;
  CHECK(Access(at(0x400010)) == kThere);
  CHECK(fake::sleeps == 7 && mapped_of(0x400000) == 1024);

  step("3 out of blocks for good: it ends with the reason after 5 s; the blocks back, it goes on");
  fresh(0x800000);
  fake::never = true;
  { const u64 t0 = fake::now_ns; CHECK(Access(at(0x800010)) == kEnded); CHECK(g_why == 0xCE01);
    CHECK(fake::now_ns - t0 > 4900000000ull && fake::now_ns - t0 < 5200000000ull); }
  fake::reset();
  CHECK(Access(at(0x800010)) == kThere);

  step("4 part of the range is there already (0xD401, port 56's case): the rest goes in page by page");
  fresh(0xC00000);
  fake::pages[at(0xC05000)] = shadow_of(0xC05000);
  fake::pages[at(0xC06000)] = shadow_of(0xC06000);
  CHECK(Access(at(0xC00010)) == kThere);
  CHECK(fake::sleeps == 0 && mapped_of(0xC00000) == 1024);

  step("5 the same, and the blocks run out for good meanwhile; then they are back");
  fresh(0x1000000);
  fake::pages[at(0x1005000)] = shadow_of(0x1005000);
  fake::short_after = 100;
  CHECK(Access(at(0x1300000)) == kEnded);
  CHECK(g_why == 0xCE01);
  fake::reset();
  CHECK(Access(at(0x1300000)) == kThere);
  CHECK(Access(at(0x13FF000)) == kThere);

  step("6 noted as in the view, the kernel does not have it: mapped again, with the right memory behind it");
  fresh(0);
  fake::pages.erase(at(0x3000));
  CHECK(Access(at(0x3FFC)) == kThere);
  CHECK(fake::pages[at(0x3000)] == shadow_of(0x3000));

  step("7 a page of the source in use (Enslaved-NX's freeze): through the shadow meanwhile, mapped once it is free");
  fresh(0x1400000);
  fake::busy.insert(shadow_of(0x1407000));
  CHECK(Access(at(0x1407010)) == kThroughShadow);
  CHECK(mapped_of(0x1400000) == 1023);
  CHECK(Access(at(0x1408010)) == kThere);
  CHECK(Access(at(0x1407010)) == kThroughShadow);
  { const u64 t0 = fake::now_ns; CHECK(Access(at(0x1407010), true) == kEnded);  // an atomic access: 5 s, then the report
    CHECK(g_why == 0xD401); CHECK(fake::now_ns - t0 > 4900000000ull && fake::now_ns - t0 < 6500000000ull); }
  fake::busy.clear();
  CHECK(Access(at(0x1407010), true) == kThere);
  CHECK(mapped_of(0x1400000) == 1024);

  step("8 the second view; a watched page stays out, and comes back when the watch goes");
  fresh(0);
  CHECK(Access(at(kView + 0x1234)) == kThere);
  CHECK(fake::pages[at(kView + 0x3000)] == shadow_of(0x3000));
  CHECK(RexGmProtect(base + 0x7000, 0x1000, REX_GM_READ, nullptr));
  CHECK(!fake::pages.count(at(0x7000)));
  CHECK(!RexGmFaultIn(at(0x7008)));
  CHECK(Access(at(0x7008)) == kNotAccessible);
  CHECK(RexGmProtect(base + 0x7000, 0x1000, REX_GM_WRITE, nullptr));
  CHECK(fake::pages.count(at(0x7000)) == 1);

  step("9 a page watched before its chunk enters, while the blocks are short: only that page stays out");
  fresh(0x1800000);
  CHECK(RexGmProtect(base + 0x1809000, 0x1000, REX_GM_READ, nullptr));
  fake::short_for = 3;
  CHECK(Access(at(0x1800010)) == kThere);
  CHECK(!fake::pages.count(at(0x1809000)) && fake::pages.count(at(0x180A000)) && fake::sleeps == 3);

  step("10 a watch taken off when the page cannot be mapped: the watch is gone all the same, the page comes at its access");
  fresh(0x1C00000);
  CHECK(Access(at(0x1C00010)) == kThere);
  CHECK(RexGmProtect(base + 0x1C02000, 0x3000, REX_GM_READ, nullptr));
  fake::busy.insert(shadow_of(0x1C03000));
  CHECK(RexGmProtect(base + 0x1C02000, 0x3000, REX_GM_WRITE, nullptr));
  CHECK(fake::pages.count(at(0x1C02000)) && !fake::pages.count(at(0x1C03000)) && fake::pages.count(at(0x1C04000)));
  fake::busy.clear();
  CHECK(Access(at(0x1C03000)) == kThere);

  step("11 a watch set while the kernel is out of blocks: waited for; set on a page that is missing: it stays out");
  fake::unmap_short_for = 4;
  CHECK(RexGmProtect(base + 0x1C06000, 0x2000, REX_GM_READ, nullptr));
  CHECK(!fake::pages.count(at(0x1C06000)) && !fake::pages.count(at(0x1C07000)) && fake::sleeps == 3);  // (port 1488: the call for both pages is the first of the four)
  fake::pages.erase(at(0x1C09000));
  CHECK(RexGmProtect(base + 0x1C09000, 0x1000, REX_GM_READ, nullptr));
  CHECK(Access(at(0x1C09010)) == kNotAccessible);
  CHECK(RexGmProtect(base + 0x1C09000, 0x1000, REX_GM_WRITE, nullptr));
  CHECK(Access(at(0x1C09010)) == kThere);

  step("12 a page that is there and faults all the same: another thread's map is no error, 64 times running is");
  fresh(0);
  u32 why = 0;
  CHECK(RexGmFaultInResult(at(0x9000), &why) == REX_GM_FAULT_OTHER && why == 0);
  CHECK(Access(at(0x9000), false, true) == kThroughShadow);
  CHECK(g_why == REX_GM_ERR_STUCK);
  CHECK(Access(at(0xA000), true, true) == kEnded);
  fake::now_ns += 1000000000;
  CHECK(RexGmFaultInResult(at(0x9000), &why) == REX_GM_FAULT_OTHER);

  step("13 the test key's holes: every page comes back at its access");
  RexGmSetHealHoles(heal, 1);
  fresh(0x2000000);
  CHECK(Access(at(0x2001000)) == kThere);
  const size_t holes = 1024 - mapped_of(0x2000000);
  CHECK(holes == 64);
  for (size_t p = 0; p < 0x400000; p += 0x1000) CHECK(Access(at(0x2000000 + p)) == kThere);
  CHECK(mapped_of(0x2000000) == 1024);
  RexGmSetHealHoles(heal, 0);

  step("14 port 993: a large commit gets its memory at the first touch, 4 MB at a time, and reads as committed before");
  {
    fake::reset();
    RexGmSetHealHoles(true, 0);
    CHECK(!RexGmAnyLazy(0, 0x40000000));
    RexGmSetLazyCommit(0x2000000);
    const size_t before = RexGmCommittedBytes();
    CHECK(RexGmCommit(0x3000000, 0x1000000, REX_GM_WRITE) && RexGmCommittedBytes() == before + 0x1000000);  // 16 MB: at once
    CHECK(RexGmCommit(0x3E00000, 0x8000000, REX_GM_WRITE));  // 128 MB, the first 2 of them backed above
    CHECK(RexGmCommittedBytes() == before + 0x1000000 && RexGmAnyLazy(0x5000000, 1));
    CHECK(RexGmIsCommitted(at(0x9000000)));
    size_t len = 0x1000;
    RexGmAccess acc = REX_GM_NONE;
    CHECK(RexGmQueryProtect(base + 0x9000000, &len, &acc) && acc == REX_GM_WRITE);
    CHECK(!RexGmFaultIn(at(0x9000000)));  // a look-ahead's guess backs nothing
    CHECK(Access(at(0x9000010)) == kThere && RexGmCommittedBytes() == before + 0x1400000);
    CHECK(Access(at(0x93FF000)) == kThere && RexGmCommittedBytes() == before + 0x1400000);
    CHECK(Access(at(kView + 0x9001000)) == kThere && RexGmCommittedBytes() == before + 0x1400000);
    CHECK(Access(at(0x3E00000)) == kThere && RexGmCommittedBytes() == before + 0x1400000);
    CHECK(Access(at(0x4000000)) == kThere && RexGmCommittedBytes() == before + 0x1800000);
    CHECK(RexGmProtect(base + 0xA000000, 0x1000, REX_GM_NONE, nullptr));  // a page without access stays without
    CHECK(Access(at(0xA001000)) == kThere && !fake::pages.count(at(0xA000000)));
    CHECK(Access(at(0xA000000)) == kNotAccessible);
    CHECK(RexGmShadowFor(at(0xB000000)) != nullptr && RexGmCommittedBytes() == before + 0x2000000);
    CHECK(RexGmCommit(0x5000000, 0x10000, REX_GM_WRITE) && RexGmCommittedBytes() == before + 0x2000000);  // a part again
    CHECK(RexGmAnyLazy(0x5000000, 0x10000));
    CHECK(RexGmZero(0x3E00000, 0x8000000) && RexGmCommittedBytes() == before + 0x2000000);
    fake::never = true;
    CHECK(Access(at(0x6000000)) == kEnded);  // no blocks for the view's map
    fake::reset();
    CHECK(Access(at(0x6000000)) == kThere);
    CHECK(!RexGmFaultIn(at(0xC000000)) && Access(at(0xC000000)) == kNotAccessible);  // behind its end
    RexGmSetLazyCommit(0);
  }

  step("port 1301: a code alias that stays: its backing is not given back");
  {
    uint64_t bytes = 0;
    CHECK(RexGmKeptBackings(&bytes) == 0 && bytes == 0);
    fake::reset();
    CHECK(RexGmCommit(0x18000000, 0x200000, REX_GM_WRITE));
    fake::frees = 0;
    fake::alias_stays_for = 1;
    RexGmDecommit(0x18000000, 0x200000);
    CHECK(RexGmKeptBackings(&bytes) == 1 && bytes == 0x200000 && fake::frees == 0);
    CHECK(RexGmCommit(0x18000000, 0x200000, REX_GM_WRITE));
    RexGmDecommit(0x18000000, 0x200000);
    CHECK(RexGmKeptBackings(&bytes) == 1 && fake::frees == 1);
  }

  step("15 port 1488: random ranges watched, taken away and given back, over the borders of chunks and views, page by page against a model");
  for (const bool runs : {true, false}) {  // switch_gm_protect_runs
    if (!heal) break;
    RexGmSetProtectRuns(runs);
    fake::reset();
    constexpr size_t kFirst = 0x10000000, kSpan = 0x1000000, kStep = 0x1000, kPages = kSpan / kStep;  // 16 MB in both views, at the borders of 2 MB chunks
    std::mt19937_64 rng(1488);
    std::vector<int> want(2 * kPages, REX_GM_WRITE);
    std::vector<char> in_view(2 * 8, 0);
    const auto address = [&](size_t page) { return page < kPages ? kFirst + page * kStep : kView + kFirst + (page - kPages) * kStep; };
    size_t wrong = 0, ranges = 0;
    const auto look = [&] {
      for (size_t page = 0; page < 2 * kPages; ++page) {
        const bool there = in_view[page / 512] && want[page] == REX_GM_WRITE;
        const auto it = fake::pages.find(at(address(page)));
        wrong += (it != fake::pages.end()) != there;
        if (it != fake::pages.end() && page % 37 == 0) wrong += it->second != reinterpret_cast<u64>(RexGmShadowFor(at(address(page))));
      }
    };
    for (size_t chunk : {0, 1, 3, 4, 6, 7}) CHECK(RexGmCommit(kFirst + chunk * 0x200000, 0x200000, REX_GM_WRITE));
    for (int round = 0; round < 1500; ++round) {
      const size_t half = rng() % 2 * kPages, a = rng() % kPages, n = std::min<size_t>(kPages - a, 1 + (rng() % 3 ? rng() % 40 : rng() % 2000));
      const RexGmAccess to = std::array{REX_GM_NONE, REX_GM_READ, REX_GM_WRITE, REX_GM_WRITE}[rng() % 4];
      if (rng() % 16 == 0) fake::unmap_short_for = 1 + rng() % 3;
      if (rng() % 8 == 0) {  // a first touch, where the page has full access and its chunk is committed
        const size_t page = half + a, chunk = a / 512;
        const bool committed = chunk != 2 && chunk != 5;
        const Outcome got = Access(at(address(page)) + 8);
        wrong += got != (committed && want[page] == REX_GM_WRITE ? kThere : kNotAccessible);
        if (committed && want[page] == REX_GM_WRITE) in_view[page / 512] = 1;
      }
      RexGmAccess old = REX_GM_NONE;
      wrong += !RexGmProtect(base + address(half + a), n * kStep, to, &old) || old != want[half + a];
      for (size_t page = a; page < a + n; ++page) want[half + page] = to;
      ++ranges;
      size_t length = kSpan;
      RexGmAccess now = REX_GM_NONE;
      wrong += !RexGmQueryProtect(base + address(half + a), &length, &now);
      const auto reads = [&](size_t page) { return page / 512 % 8 == 2 || page / 512 % 8 == 5 ? int(REX_GM_NONE) : want[page]; };
      wrong += now != reads(half + a);
      if (round % 8 == 0) look();
    }
    look();
    std::printf("  %s: %zu ranges, %d maps and %d unmaps asked of the kernel, %zu wrong\n", runs ? "by runs" : "by pages", ranges, fake::maps, fake::unmaps, wrong);
    CHECK(wrong == 0);
    CHECK(RexGmProtect(base + kFirst, kSpan, REX_GM_WRITE, nullptr) && RexGmProtect(base + kView + kFirst, kSpan, REX_GM_WRITE, nullptr));
    fake::reset();  // 1 MB in one chunk, given back and taken again: a call each, or one a page
    CHECK(Access(at(kFirst + 0x10)) == kThere);
    const int maps = fake::maps;
    CHECK(RexGmProtect(base + kFirst, 0x100000, REX_GM_NONE, nullptr) && RexGmProtect(base + kFirst, 0x100000, REX_GM_WRITE, nullptr));
    std::printf("  1 MB: %d unmaps, %d maps\n", fake::unmaps, fake::maps - maps);
    if (argc < 3) CHECK(fake::unmaps == (runs ? 1 : 256) && fake::maps - maps == (runs ? 1 : 256));
    CHECK(RexGmDecommit(kFirst, kSpan));
  }
  RexGmSetProtectRuns(true);

  CHECK(consistent());
  CHECK(!RexGmFaultIn(at(0x3FFFF000)));  // never committed
  uint64_t left = 0, healed = 0, refused = 0, stuck = 0;
  RexGmHoles(&left, &healed, &refused, &stuck);
  std::printf("left out %llu, healed %llu, refused %llu, stuck %llu\n", (unsigned long long)left, (unsigned long long)healed,
              (unsigned long long)refused, (unsigned long long)stuck);
  // Port 1300: no room outside the span: the window is found without it, and says so.
  RexGmShutdown();
  fake::pages.clear();
  g_fake_tls = reinterpret_cast<u8*>(g_next + 0x10000);
  fake::no_room = true;
  fake::finds = 0;
  CHECK(RexGmInit(0x40000000) != nullptr && fake::finds == 2);
  { uint64_t tls, lo, hi; CHECK(RexGmTlsSpan(&tls, &lo, &hi) == 2); }
  std::printf(g_failed ? "%d checks FAILED\n" : "all checks passed\n", g_failed);
  return g_failed != 0;
}
