// tabletennis-nx (2026-12-27): real calls of hot guest functions recorded for the natives' bench (tools/native_bench).
// PC only, included by banjo_hot_guest.cpp. A function named in tabletennis_capture has its hook in the counting state;
// Counted hands each call here. About once a second per function (tabletennis_capture_gap_ms), from
// tabletennis_capture_after seconds on, a call runs the game's own code (Hook::orig) on a SECOND view of guest memory (the
// runtime's file mapping mapped again) whose pages are all PAGE_NOACCESS: the first touch of each page faults here, its
// content is kept (nothing of the call has written it yet) and the page opened. So a capture holds exactly the pages the
// call used, before and after, and the game's other threads, on the first view, notice nothing. The call's result is
// the game's own (both views are the same memory). The files hold game memory: out/captures only, never committed.
//
// Which calls (2026-12-28). Until then it was the first one after each pause, and that is always the same one of a frame's calls:
// all 41 of sub_82149CE8 were player 0's with r6 = 0, while half of the calls in play have r6 > 0. Now the callers are told apart
// (by the four return addresses above the hook): the first four calls of each are taken soon, and the others by chance, from
// anywhere in the tenth of a second after the pause.
//
// tabletennis_capture_if = "r6=82248FB8" takes only calls with that value in that register (r3 to r10), one after each pause: for
// the case a native still refuses, which is rare by then (0.7 % of the calls of sub_8224C4B0) and hardly comes by chance. "f1=odd":
// only calls whose f1 is no normal single-precision number (nor 0).
//
// File: "TTC1", u32 context bytes, u32 pages, u32 the registers' order (kOrder); the context before, the context after; then for each page u32
// index (host offset from the base >> 12) and u32 zero, 4096 bytes before, 4096 bytes after.
#pragma once
#if defined(_WIN32)

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

#include <rex/system/kernel_state.h>
#include <rex/system/xmemory.h>

#include <filesystem>
#include <unordered_map>

REXCVAR_DEFINE_STRING(tabletennis_capture, "", "TableTennis",
                      "PC diagnostic: guest functions (sub_X, comma separated) whose calls are recorded for "
                      "tools/native_bench; needs every copy off (banjo_cpu_native_bulk=false) to see calls from copies")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_STRING(tabletennis_capture_dir, "captures", "TableTennis", "PC diagnostic: where tabletennis_capture writes")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_INT32(tabletennis_capture_after, 0, "TableTennis", "PC diagnostic: seconds before the first capture")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_INT32(tabletennis_capture_calls, 60, "TableTennis", "PC diagnostic: captures of each function")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_INT32(tabletennis_capture_gap_ms, 1000, "TableTennis",
                     "PC diagnostic: milliseconds between two captures of a function")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_STRING(tabletennis_capture_if, "", "TableTennis",
                      "PC diagnostic: only calls with this value in this register are recorded, as r6=82248FB8 (r3 to r10)")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);

namespace banjo::hot::capture {

inline bool Wanted(const char* name) {
  static const std::string list = "," + std::string(REXCVAR_GET(tabletennis_capture)) + ",";
  return list.size() > 2 && list.find("," + std::string(name) + ",") != std::string::npos;
}

struct View {
  uint32_t start, last;
  uint64_t target;
};
// sdk/src/system/xmemory.cpp, map_info (the raw physical view at 4 GB is not a guest address: left out).
inline constexpr View kViews[] = {
    {0x00000000u, 0x3FFFFFFFu, 0x000000000ull}, {0x40000000u, 0x7EFFFFFFu, 0x040000000ull},
    {0x7F000000u, 0x7FFFFFFFu, 0x100000000ull}, {0x80000000u, 0x8FFFFFFFu, 0x080000000ull},
    {0x90000000u, 0x9FFFFFFFu, 0x080000000ull}, {0xA0000000u, 0xBFFFFFFFu, 0x100000000ull},
    {0xC0000000u, 0xDFFFFFFFu, 0x100000000ull}, {0xE0000000u, 0xFFFFFFFFu, 0x100000000ull},
};
constexpr uint64_t kSpan = 0x100000000ull;

struct Page {
  uint32_t index;
  uint8_t before[4096];
};

struct State {
  std::mutex mutex;
  uint8_t* main = nullptr;
  uint8_t* alias = nullptr;
  bool failed = false;
  DWORD thread = 0;  // the thread whose call is being captured
  std::vector<Page> pages;
  struct Per {
    uint32_t taken = 0;
    uint64_t last_ms = 0, calls = 0;
    uint64_t due_ms = 0;                             // when the next one by chance may be taken (0: not drawn yet)
    std::unordered_map<uint64_t, uint32_t> callers;  // how many of each were taken
  };
  std::unordered_map<const Hook*, Per> per;
};
inline State g;

inline LONG CALLBACK OnFault(EXCEPTION_POINTERS* e) {
  const EXCEPTION_RECORD& r = *e->ExceptionRecord;
  if (r.ExceptionCode != EXCEPTION_ACCESS_VIOLATION || r.NumberParameters < 2) return EXCEPTION_CONTINUE_SEARCH;
  const uint64_t at = r.ExceptionInformation[1];
  const uint64_t from = reinterpret_cast<uint64_t>(g.alias);
  if (!from || at < from || at >= from + kSpan || GetCurrentThreadId() != g.thread) return EXCEPTION_CONTINUE_SEARCH;
  const uint64_t off = (at - from) & ~0xFFFull;
  MEMORY_BASIC_INFORMATION m{};
  if (!VirtualQuery(g.main + off, &m, sizeof m) || m.State != MEM_COMMIT || (m.Protect & PAGE_NOACCESS))
    return EXCEPTION_CONTINUE_SEARCH;  // the game's own fault
  Page p;
  p.index = uint32_t(off >> 12);
  std::memcpy(p.before, g.main + off, 4096);
  DWORD old;
  if (!VirtualProtect(g.alias + off, 4096, PAGE_READWRITE, &old)) return EXCEPTION_CONTINUE_SEARCH;
  g.pages.push_back(p);
  return EXCEPTION_CONTINUE_EXECUTION;
}

inline bool MapAlias(uint8_t* base) {
  const auto* memory = rex::system::kernel_state()->memory();
  const std::filesystem::path full = "Local" / memory->file_name();
  HANDLE h = OpenFileMappingW(FILE_MAP_READ | FILE_MAP_WRITE, FALSE, full.c_str());
  if (!h) {
    REXLOG_ERROR("[capture] OpenFileMapping: {}", GetLastError());
    return false;
  }
  for (int attempt = 0; attempt < 8; ++attempt) {
    uint8_t* want = static_cast<uint8_t*>(VirtualAlloc(nullptr, kSpan + 0x10000, MEM_RESERVE, PAGE_NOACCESS));
    if (!want) return false;
    VirtualFree(want, 0, MEM_RELEASE);
    want = reinterpret_cast<uint8_t*>((reinterpret_cast<uint64_t>(want) + 0xFFFF) & ~0xFFFFull);
    size_t n = 0;
    for (; n < std::size(kViews); ++n) {
      const View& v = kViews[n];
      if (!MapViewOfFileEx(h, FILE_MAP_READ | FILE_MAP_WRITE, DWORD(v.target >> 32), DWORD(v.target),
                           SIZE_T(v.last - v.start) + 1, want + v.start))
        break;
    }
    if (n == std::size(kViews)) {
      g.main = base;
      g.alias = want;
      g.pages.reserve(1u << 14);
      AddVectoredExceptionHandler(1, OnFault);
      REXLOG_INFO("[capture] second view of guest memory at {:p}", static_cast<void*>(want));
      return true;
    }
    while (n-- > 0) UnmapViewOfFile(want + kViews[n].start);
  }
  REXLOG_ERROR("[capture] no room for a second view: {}", GetLastError());
  return false;
}

// Every committed page of the second view closed (pages committed since the last capture come in open).
inline void Close() {
  uint8_t* at = g.alias;
  uint8_t* const end = g.alias + kSpan;
  while (at < end) {
    MEMORY_BASIC_INFORMATION m{};
    if (!VirtualQuery(at, &m, sizeof m) || m.RegionSize == 0) break;
    uint8_t* next = static_cast<uint8_t*>(m.BaseAddress) + m.RegionSize;
    if (next > end) next = end;
    if (m.State == MEM_COMMIT && !(m.Protect & PAGE_NOACCESS)) {
      DWORD old;
      VirtualProtect(at, size_t(next - at), PAGE_NOACCESS, &old);
    }
    at = next;
  }
}

// The order of PPCContext's fields, so that the bench can read recordings of an earlier one. 0: r3 r0 r1 r2 r4 .. r31 lr (until the base's
// port 1424). A new order: a new number here, and the way from the old one in tools/native_bench/replay.cpp (Load) and nb.py (regs).
inline constexpr uint32_t kOrder = 1;
static_assert(offsetof(PPCContext, r0) == 0 && offsetof(PPCContext, lr) == 8 && offsetof(PPCContext, r1) == 16 &&
              offsetof(PPCContext, r3) == 24 && offsetof(PPCContext, r4) == 32, "the registers' order has changed: see kOrder");

inline void Write(const Hook& h, uint32_t n, const PPCContext& before, const PPCContext& after) {
  const std::filesystem::path dir = std::filesystem::path(std::string(REXCVAR_GET(tabletennis_capture_dir))) / h.name;
  std::error_code ec;
  std::filesystem::create_directories(dir, ec);
  FILE* f = std::fopen((dir / fmt::format("{:03}.bin", n)).string().c_str(), "wb");
  if (!f) return;
  const uint32_t head[4] = {0x31435454u, uint32_t(sizeof(PPCContext)), uint32_t(g.pages.size()), kOrder};
  std::fwrite(head, 1, sizeof head, f);
  std::fwrite(&before, 1, sizeof before, f);
  std::fwrite(&after, 1, sizeof after, f);
  for (const Page& p : g.pages) {
    const uint32_t idx[2] = {p.index, 0u};
    std::fwrite(idx, 1, sizeof idx, f);
    std::fwrite(p.before, 1, 4096, f);
    std::fwrite(g.main + (uint64_t(p.index) << 12), 1, 4096, f);
  }
  std::fclose(f);
}

// Who called: the return addresses above the hook, as one number.
inline uint64_t Caller() {
  void* at[7] = {};
  const int n = RtlCaptureStackBackTrace(1, 7, at, nullptr);
  uint64_t hash = 1469598103934665603ull;
  for (int i = 0; i < n; ++i) hash = (hash ^ reinterpret_cast<uint64_t>(at[i])) * 1099511628211ull;
  return hash;
}

constexpr uint32_t kOfEachCaller = 4;
inline uint32_t Chance() {  // (under g.mutex)
  static uint64_t state = GetTickCount64() * 6364136223846793005ull + 1;
  state = state * 6364136223846793005ull + 1442695040888963407ull;
  return uint32_t(state >> 33);
}
inline bool MyTurn(State::Per& p, uint64_t now, uint64_t gap) {
  if (now - p.last_ms < gap / 8) return false;
  const uint64_t caller = Caller();
  const auto known = p.callers.find(caller);
  bool take = known == p.callers.end() || known->second < kOfEachCaller;
  if (!take && now - p.last_ms >= gap) {
    if (p.due_ms == 0) p.due_ms = now + Chance() % 100;
    // One in four from there on: the moment alone would mostly fall between two frames, and then the first call would come again.
    take = now >= p.due_ms && Chance() % 4 == 0;
  }
  if (take) ++p.callers[caller], p.due_ms = 0;
  return take;
}

// tabletennis_capture_if. 1: this call is meant, 0: it is not, -1: nothing is asked for.
inline int Meant(const PPCContext& ctx) {
  struct Test {
    uint32_t reg = 0, value = 0;  // reg 1: "f1=odd"
  };
  static const Test test = [] {
    const std::string s(REXCVAR_GET(tabletennis_capture_if));
    const size_t eq = s.find('=');
    Test t;
    if (s == "f1=odd") {
      t.reg = 1;
      REXLOG_INFO("[capture] only calls whose f1 is no normal single");
      return t;
    }
    if (eq == std::string::npos || s[0] != 'r') return t;
    t.reg = uint32_t(std::strtoul(s.c_str() + 1, nullptr, 10));
    t.value = uint32_t(std::strtoul(s.c_str() + eq + 1, nullptr, 16));
    if (t.reg < 3 || t.reg > 10) t.reg = 0;
    REXLOG_INFO("[capture] only calls with r{} = {:08X}", t.reg, t.value);
    return t;
  }();
  if (test.reg == 0) return -1;
  if (test.reg == 1) {
    // By its bits: the thread may be flushing small numbers to 0 (then the comparison itself would).
    const uint64_t bits = ctx.f1.u64 & ~(1ull << 63), exponent = bits >> 52;
    return bits != 0 && ((bits & 0x1FFFFFFFull) != 0 || exponent < 1023 - 126 || exponent > 1023 + 127);
  }
  const uint32_t have = test.reg == 3 ? ctx.r3.u32 : (&ctx.r4)[test.reg - 4].u32;  // (r3 has a place of its own in the context)
  return have == test.value;
}

// One call of a captured hook: always the game's own code, recorded when its turn has come.
inline void Call(Hook& h, PPCContext& ctx, uint8_t* base) {
  static const uint64_t start = GetTickCount64();
  const uint64_t now = GetTickCount64();
  static thread_local bool inside = false;
  bool take = false;
  uint32_t n = 0;
  std::unique_lock lock(g.mutex, std::defer_lock);
  const int meant = Meant(ctx);
  const uint64_t gap = uint64_t(REXCVAR_GET(tabletennis_capture_gap_ms));
  if (!inside && meant != 0 && now - start >= uint64_t(std::max(0, REXCVAR_GET(tabletennis_capture_after))) * 1000 && lock.try_lock()) {
    State::Per& p = g.per[&h];
    ++p.calls;
    if (!g.failed && p.taken < uint32_t(REXCVAR_GET(tabletennis_capture_calls)) &&
        (meant < 0 ? MyTurn(p, now, gap) : meant != 0 && now - p.last_ms >= gap)) {
      if (!g.alias && !MapAlias(base)) g.failed = true;
      if (!g.failed) {
        take = true;
        n = p.taken++;
        p.last_ms = now;
      }
    }
    if (!take) lock.unlock();
  }
  if (!take) {
    h.orig(ctx, base);
    return;
  }
  Close();
  g.pages.clear();
  g.thread = GetCurrentThreadId();
  const PPCContext before = ctx;
  inside = true;
  h.orig(ctx, g.alias);
  inside = false;
  g.thread = 0;
  Write(h, n, before, ctx);
  if (n % 20 == 0 || n + 1 == uint32_t(REXCVAR_GET(tabletennis_capture_calls)))
    REXLOG_INFO("[capture] {}: {} captured ({} pages in this one, {} calls seen, {} callers)", h.name, n + 1, g.pages.size(),
                g.per[&h].calls, g.per[&h].callers.size());
}

}  // namespace banjo::hot::capture

#endif  // _WIN32
