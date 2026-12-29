// tabletennis-nx (2026-12-27): replays recorded guest calls (app/src/cpu/tabletennis_capture.h) through the game's own code and
// through a hand-written native, and compares every byte and register a caller can see. Built by tools/native_bench/nb.py.
//
//   replay DIR [--fuzz N] [--seed S] [--stale] [--time] [--verbose] [--only K] [--r3] [--f1] [--v1]
//
// Each case gets exactly the pages its call touched; anything else is unmapped, so a stray read or write of the native is
// reported with its guest address. Dead stack (below the call's r1) is not compared. Card marks: every page the
// original marks must be marked by the native (more is allowed). --fuzz: N more cases, each a capture with some float
// words changed (a case the original itself faults on is skipped). --r3 / --f1 / --v1: the return register is compared.
// --stale: every call three times more with other words below its r1 (zeros, any bits, ordinary floats). What lies there is
// left over from earlier calls: the recordings hold what the game's own code left, a native caller leaves something else.
// --paths (a build of its own, nb.py paths): how often each block of the original ran, a line a call.
#define REX_GUEST_TU 1
#include "renut_pch.h"

#include <windows.h>

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <random>
#include <string>
#include <unordered_map>
#include <vector>

extern "C" void tt_bench_original(PPCContext& ctx, uint8_t* base);
extern "C" bool tt_bench_native(PPCContext& ctx, uint8_t* base);
// nb.py paths links the original with a counter in every block; without it these stand for nothing.
extern "C" __attribute__((weak)) void tt_bench_counted(PPCContext&, uint8_t*) {}
extern "C" __attribute__((weak)) uint64_t* tt_bench_blocks(uint32_t* n) { return *n = 0, nullptr; }
extern std::vector<uint32_t> g_bench_calls;  // hooks.cpp
extern "C" const char* tt_bench_missing;  // stubs.cpp: the kernel function called last that the bench does not have

namespace {

struct Page {
  uint32_t index;
  std::vector<uint8_t> before, after;
};
struct Case {
  std::string name;
  std::vector<uint8_t> ctx0, ctx1;
  std::vector<Page> pages;
};

uint8_t* g_base = nullptr;
constexpr uint32_t kCardPages = 0x100;  // the store-card table: one byte a guest page, at the bottom of the space

// Recordings from before the base's port 1424 (order 0, tabletennis_capture.h) hold r3 r0 r1 r2 r4 .. r31 lr. Read as they are, a call would
// start with the link register in r1 and the stack in r3: the original runs for ever or faults, or both do the same nonsense and agree.
static_assert(offsetof(PPCContext, r0) == 0 && offsetof(PPCContext, lr) == 8 && offsetof(PPCContext, r1) == 16 &&
              offsetof(PPCContext, r3) == 24 && offsetof(PPCContext, r4) == 32, "the registers' order has changed: see kOrder in tabletennis_capture.h");
constexpr uint32_t kOrder = 1;
void FromOrder0(std::vector<uint8_t>& context) {
  uint64_t r3_r0_r1_r2[4], lr;
  std::memcpy(r3_r0_r1_r2, context.data(), sizeof r3_r0_r1_r2);
  std::memcpy(&lr, context.data() + offsetof(PPCContext, r2), sizeof lr);
  PPCContext& x = *reinterpret_cast<PPCContext*>(context.data());
  x.r3.u64 = r3_r0_r1_r2[0], x.r0.u64 = r3_r0_r1_r2[1], x.r1.u64 = r3_r0_r1_r2[2], x.r2.u64 = r3_r0_r1_r2[3];
  x.lr = lr;
}

bool Load(const std::filesystem::path& p, Case& c) {
  FILE* f = std::fopen(p.string().c_str(), "rb");
  if (!f) return false;
  uint32_t h[4];
  bool ok = std::fread(h, 4, 4, f) == 4 && h[0] == 0x31435454u && h[1] == sizeof(PPCContext) && h[3] <= kOrder;
  if (ok) {
    c.name = p.stem().string();
    c.ctx0.resize(h[1]), c.ctx1.resize(h[1]);
    ok = std::fread(c.ctx0.data(), 1, h[1], f) == h[1] && std::fread(c.ctx1.data(), 1, h[1], f) == h[1];
    if (ok && h[3] == 0) FromOrder0(c.ctx0), FromOrder0(c.ctx1);
    for (uint32_t i = 0; ok && i < h[2]; ++i) {
      uint32_t idx[2];
      Page q;
      q.before.resize(4096), q.after.resize(4096);
      ok = std::fread(idx, 4, 2, f) == 2 && std::fread(q.before.data(), 1, 4096, f) == 4096 &&
           std::fread(q.after.data(), 1, 4096, f) == 4096;
      q.index = idx[0];
      if (q.index >= kCardPages) c.pages.push_back(std::move(q));
    }
  }
  std::fclose(f);
  return ok;
}

thread_local uint64_t t_fault = 0;
thread_local uint32_t t_code = 0;
thread_local uint64_t t_rip = 0;
bool g_paths = false;
int Filter(EXCEPTION_POINTERS* e) {
  t_code = e->ExceptionRecord->ExceptionCode;
  t_fault = e->ExceptionRecord->NumberParameters > 1 ? e->ExceptionRecord->ExceptionInformation[1] : 0;
  const uint64_t me = uint64_t(GetModuleHandleW(nullptr)), size = 0x20000000;
  t_rip = uint64_t(e->ExceptionRecord->ExceptionAddress);
  // A call of something unresolved: its caller, from the return address on the stack.
  if (t_rip - me >= size) t_rip = *reinterpret_cast<const uint64_t*>(e->ContextRecord->Rsp);
  t_rip -= me;
  return EXCEPTION_EXECUTE_HANDLER;
}
// 0: ran, 1: the native declined, 2: a fault.
[[gnu::noinline]] int Guarded(bool native, PPCContext& ctx) {
  __try {
    if (native) return tt_bench_native(ctx, g_base) ? 0 : 1;
    if (g_paths) tt_bench_counted(ctx, g_base); else tt_bench_original(ctx, g_base);
    return 0;
  } __except (Filter(GetExceptionInformation())) {
    return 2;
  }
}

// A run that never ends (a wait for another thread, a loop the native got wrong) ends the bench with where it stands.
std::atomic<uint64_t> g_started{0};
std::atomic<bool> g_in_native{false};
const char* g_case = "";
DWORD WINAPI Watch(void* main) {
  for (;;) {
    Sleep(250);
    const uint64_t at = g_started.load();
    if (!at || GetTickCount64() - at < 3000) continue;
    SuspendThread(HANDLE(main));
    CONTEXT x{};
    x.ContextFlags = CONTEXT_CONTROL;
    GetThreadContext(HANDLE(main), &x);
    std::printf("  %s: the %s runs for 3 seconds without an end, at rva %llX: stopped\n", g_case, g_in_native ? "NATIVE" : "ORIGINAL",
                (unsigned long long)(x.Rip - uint64_t(GetModuleHandleW(nullptr))));
    std::fflush(stdout);
    TerminateProcess(GetCurrentProcess(), 3);
  }
}

// The stack below a call: its frames are dead when it returns. (820ECA18 has one of 76 to 121 KB.)
constexpr uint32_t kDeadFrame = 0x20000u;

struct Result {
  int status = 0;
  bool wrote = false;  // declined, but something but the dead frame had changed
  std::vector<uint8_t> ctx;
  std::vector<std::vector<uint8_t>> mem;
  std::vector<uint8_t> cards;
  std::vector<uint32_t> calls;
  uint64_t fault = 0, rip = 0;
  uint32_t code = 0;
};

const uint32_t kHostMode = _mm_getcsr();

uint32_t GuestOf(uint64_t host);
bool InTable(uint32_t index) {
  const uint64_t table = uint64_t(REX_IMAGE_BASE) + REX_IMAGE_SIZE, at = uint64_t(index) << 12;
  return at + 4096 > table && at < table + 2 * uint64_t(REX_CODE_SIZE + REX_THUNK_RESERVE_SIZE);
}
// The table of host functions behind an indirect call (REX_LOOKUP_FUNC) holds the recording process's addresses: this one's
// instead, for the pages a case has.
void FunctionTable(const Case& c) {
  const uint64_t table = uint64_t(REX_IMAGE_BASE) + REX_IMAGE_SIZE;
  const uint64_t end = table + 2 * uint64_t(REX_CODE_SIZE + REX_THUNK_RESERVE_SIZE);
  bool any = false;
  for (const Page& q : c.pages) {
    const uint64_t at = uint64_t(q.index) << 12;
    if (at + 4096 <= table || at >= end) continue;
    for (uint64_t k = std::max(at, table); k < std::min(at + 4096, end); k += 8) std::memset(g_base + k, 0, 8);
    any = true;
  }
  if (!any) return;
  for (const PPCFuncMapping* m = PPCFuncMappings; m->host; ++m) {
    const uint64_t at = table + 2 * uint64_t(uint32_t(m->guest) - uint32_t(REX_CODE_BASE));
    for (const Page& q : c.pages)
      if (at >> 12 == q.index) std::memcpy(g_base + at, &m->host, 8);
  }
}
void Fill(const Case& c, const std::vector<std::vector<uint8_t>>& in) {
  for (size_t i = 0; i < c.pages.size(); ++i) std::memcpy(g_base + (uint64_t(c.pages[i].index) << 12), in[i].data(), 4096);
  std::memset(g_base, 0xFF, size_t(kCardPages) << 12);
  FunctionTable(c);
}
void Context(const Case& c, PPCContext& ctx) {
  std::memcpy(static_cast<void*>(&ctx), c.ctx0.data(), sizeof ctx);
  ctx.fpscr.setcsr(ctx.fpscr.csr);
}
Result Run(const Case& c, const std::vector<std::vector<uint8_t>>& in, bool native) {
  Result r;
  Fill(c, in);
  alignas(64) PPCContext ctx;
  Context(c, ctx);
  g_bench_calls.clear();
  g_case = c.name.c_str(), g_in_native = native, g_started = GetTickCount64();
  r.status = Guarded(native, ctx);
  if (native && r.status == 1) {  // declined: as in the game, the copy goes on with the registers and the memory as they were left
    const uint32_t r1 = reinterpret_cast<const PPCContext*>(c.ctx0.data())->r1.u32;
    for (size_t i = 0; i < c.pages.size() && !r.wrote; ++i) {
      const uint32_t ga = GuestOf(uint64_t(c.pages[i].index) << 12);
      if (InTable(c.pages[i].index) || (ga < r1 + 0x1000u && ga + kDeadFrame > r1)) continue;
      r.wrote = std::memcmp(g_base + (uint64_t(c.pages[i].index) << 12), in[i].data(), 4096) != 0;
    }
    _mm_setcsr(kHostMode);
    g_in_native = false;
    if (Guarded(false, ctx) == 2) r.status = 3;
  }
  g_started = 0;
  _mm_setcsr(kHostMode);
  r.calls = g_bench_calls;
  r.fault = t_fault, r.code = t_code, r.rip = t_rip;
  const uint8_t* p = reinterpret_cast<const uint8_t*>(&ctx);
  r.ctx.assign(p, p + sizeof ctx);
  for (const Page& q : c.pages) {
    const uint8_t* m = g_base + (uint64_t(q.index) << 12);
    r.mem.emplace_back(m, m + 4096);
  }
  r.cards.assign(g_base, g_base + (size_t(kCardPages) << 12));
  return r;
}

uint32_t Be(const uint8_t* p) { return (uint32_t(p[0]) << 24) | (uint32_t(p[1]) << 16) | (uint32_t(p[2]) << 8) | p[3]; }
uint32_t GuestOf(uint64_t host) {  // the 0xE0000000 view stands 4 KB up
  return host >= 0xE0001000ull ? uint32_t(host - 0x1000) : uint32_t(host);
}

bool g_r3 = false, g_f1 = false, g_v1 = false, g_verbose = false;
int g_said = 0;
bool g_only_nans = false;  // Compare's last answer: words of memory differ, and each is one NaN for another

// "" or what a caller could tell apart.
std::string Compare(const Case& c, const Result& a, const Result& b, bool cards) {
  std::string out;
  char t[256];
  const PPCContext& x = *reinterpret_cast<const PPCContext*>(a.ctx.data());
  const PPCContext& y = *reinterpret_cast<const PPCContext*>(b.ctx.data());
  const uint32_t r1 = reinterpret_cast<const PPCContext*>(c.ctx0.data())->r1.u32;
  uint32_t words = 0, nans = 0;
  for (size_t i = 0; i < c.pages.size(); ++i) {
    if (a.mem[i] == b.mem[i] || InTable(c.pages[i].index)) continue;
    for (uint32_t k = 0; k < 4096; k += 4) {
      const uint32_t ga = GuestOf((uint64_t(c.pages[i].index) << 12) + k);
      if (ga < r1 && ga >= r1 - kDeadFrame) continue;  // the callee's dead frame
      const uint32_t u = Be(a.mem[i].data() + k), v = Be(b.mem[i].data() + k);
      if (u == v) continue;
      nans += (u & 0x7FFFFFFFu) > 0x7F800000u && (v & 0x7FFFFFFFu) > 0x7F800000u;
      if (words++ < 6) {
        std::snprintf(t, sizeof t, "\n      %08X: game %08X (%g), native %08X (%g)", ga, u, std::bit_cast<float>(u), v,
                      std::bit_cast<float>(v));
        out += t;
      }
    }
  }
  if (words) {
    std::snprintf(t, sizeof t, "\n    %u words of memory differ (%u of them one NaN for another)", words, nans);
    out = t + out;
  }
  const size_t told = out.size();
  const auto reg = [&](const char* n, uint64_t u, uint64_t v) {
    if (u == v) return;
    std::snprintf(t, sizeof t, "\n    %s: game %016llX, native %016llX", n, (unsigned long long)u, (unsigned long long)v);
    out += t;
  };
  reg("r1", x.r1.u32, y.r1.u32), reg("r2", x.r2.u32, y.r2.u32), reg("r13", x.r13.u32, y.r13.u32);
  const PPCRegister* gx = &x.r14;
  const PPCRegister* gy = &y.r14;
  for (int i = 0; i < 18; ++i) reg(("r" + std::to_string(14 + i)).c_str(), gx[i].u64, gy[i].u64);
  const PPCRegister* fx = &x.f14;
  const PPCRegister* fy = &y.f14;
  for (int i = 0; i < 18; ++i) reg(("f" + std::to_string(14 + i)).c_str(), fx[i].u64, fy[i].u64);
  for (int i = 0; i < 128; ++i) {
    if (i < 14 || (i >= 32 && i < 64)) continue;  // v0-v13 and v32-v63 are the callee's
    if (std::memcmp(&(&x.v0)[i], &(&y.v0)[i], 16) != 0) out += "\n    v" + std::to_string(i) + " differs";
  }
  if (g_r3) reg("r3", x.r3.u64, y.r3.u64);
  if (g_f1) reg("f1", x.f1.u64, y.f1.u64);
  if (g_v1 && std::memcmp(&x.v1, &y.v1, 16) != 0) out += "\n    v1 differs";
  if (cards && a.calls != b.calls) {  // the renderer's functions (hooks.cpp): id, arguments, data
    size_t k = 0;
    while (k < a.calls.size() && k < b.calls.size() && a.calls[k] == b.calls[k]) ++k;
    size_t from = k;
    while (from > 0 && k - from < 12 && a.calls[from] >> 16 != 0x8235u) --from;
    std::snprintf(t, sizeof t, "\n    the calls into the renderer differ at word %zu of %zu / %zu (the call of sub_%08X): game %08X, native %08X", k,
                  a.calls.size(), b.calls.size(), from < a.calls.size() ? a.calls[from] : 0u, k < a.calls.size() ? a.calls[k] : 0u,
                  k < b.calls.size() ? b.calls[k] : 0u);
    out += t;
  }
  if (cards) {
    uint32_t missing = 0, first = 0;
    for (size_t i = 0; i < a.cards.size(); ++i)
      if (a.cards[i] != 0xFF && b.cards[i] == 0xFF) {
        const uint32_t page = uint32_t(i);
        // The threads' stacks (70000000 to 7EFFEFFF): the renderer never reads their cards, and Card() (banjo_hot_common.h) leaves
        // them out too. (It was only the page of r1 and those below: a result that went to a caller's frame a page up was called wrong.)
        if (page >= 0x70000u && page < 0x7EFFFu) continue;
        // A page that ends as it was (a reference taken and given back): a card says that a page may have changed.
        const auto it = std::find_if(c.pages.begin(), c.pages.end(), [&](const Page& p) { return p.index == page; });
        if (it != c.pages.end() && a.mem[size_t(it - c.pages.begin())] == it->before) continue;
        if (!missing++) first = page;
      }
    if (missing) {
      std::snprintf(t, sizeof t, "\n    %u store cards missing, first page %05X000", missing, first);
      out += t;
    }
  }
  g_only_nans = words && nans == words && out.size() == told;
  return out;
}

void Map(const Case& c, bool on) {
  for (const Page& q : c.pages) {
    uint8_t* p = g_base + (uint64_t(q.index) << 12);
    if (on)
      VirtualAlloc(p, 4096, MEM_COMMIT, PAGE_READWRITE);
    else
      VirtualFree(p, 4096, MEM_DECOMMIT);
  }
}

double Time(const Case& c, const std::vector<std::vector<uint8_t>>& in, bool native) {
  LARGE_INTEGER hz, a, b;
  QueryPerformanceFrequency(&hz);
  double best = 1e30;
  alignas(64) PPCContext ctx;
  for (int k = 0; k < 200; ++k) {
    for (size_t i = 0; i < c.pages.size(); ++i)  // (the table of functions is the bench's own, as in Run)
      if (!InTable(c.pages[i].index)) std::memcpy(g_base + (uint64_t(c.pages[i].index) << 12), in[i].data(), 4096);
    Context(c, ctx);
    g_bench_calls.clear();
    QueryPerformanceCounter(&a);
    if (native) tt_bench_native(ctx, g_base); else tt_bench_original(ctx, g_base);
    QueryPerformanceCounter(&b);
    best = std::min(best, double(b.QuadPart - a.QuadPart) * 1e9 / double(hz.QuadPart));
  }
  _mm_setcsr(kHostMode);
  return best;
}

// --pack FILE: the calls for the replay inside the game (app/src/cpu/tabletennis_replay.cpp), which runs the Switch's own code:
// registers in an order of their own (the two builds' contexts differ), each different page once, a changed call as a list
// of changed words. Only calls that reach the renderer for its fences at most: there it is the real one. Little endian:
//   "TTR1", u32 function, u32 what it returns (1 r3, 2 f1, 4 v1), u32 pages, u32 cases, u32 changed calls; the pages, 4096 bytes each
//   a case: r0-r31, f0-f31 (u64 each), v0-v127 (16 bytes each, as the context holds them), u32 n, n x {u32 guest page address, u32 page}
//   a changed call: u32 case, u32 n, n x {u32 which of the case's pages << 12 | byte, u32 the word as memory holds it}
struct Pack {
  std::vector<std::vector<uint8_t>> pages;
  std::unordered_map<std::string, uint32_t> known;
  std::vector<uint8_t> cases, changed;
  uint32_t n_cases = 0, n_changed = 0, of = 0;
  std::vector<int> slot;  // the case's pages -> their number in the file, or -1

  static void Put(std::vector<uint8_t>& to, const void* p, size_t n) { to.insert(to.end(), static_cast<const uint8_t*>(p), static_cast<const uint8_t*>(p) + n); }
  static void Put32(std::vector<uint8_t>& to, uint32_t v) { Put(to, &v, 4); }
  // The renderer was called for nothing but its fences (KickOff, BlockOnFence: hooks.cpp), which do nothing in the replay either.
  static bool FencesOnly(const std::vector<uint32_t>& calls) {
    for (size_t i = 0; i < calls.size();)
      if (calls[i] == 0x8235BE60u) i += 2; else if (calls[i] == 0x8235BF58u) i += 3; else return false;
    return true;
  }
  void Add(const Case& c) {
    const PPCContext& x = *reinterpret_cast<const PPCContext*>(c.ctx0.data());
    const PPCRegister* const low[4] = {&x.r0, &x.r1, &x.r2, &x.r3};
    for (const PPCRegister* r : low) Put(cases, &r->u64, 8);
    for (int i = 4; i < 32; ++i) Put(cases, &(&x.r4)[i - 4].u64, 8);
    for (int i = 0; i < 32; ++i) Put(cases, &(&x.f0)[i].u64, 8);
    for (int i = 0; i < 128; ++i) Put(cases, &(&x.v0)[i], 16);
    std::vector<uint8_t> list;
    uint32_t n = 0;
    slot.assign(c.pages.size(), -1);
    for (size_t i = 0; i < c.pages.size(); ++i) {
      if (c.pages[i].index < kCardPages || InTable(c.pages[i].index)) continue;
      const auto [it, fresh] = known.try_emplace(std::string(c.pages[i].before.begin(), c.pages[i].before.end()), uint32_t(pages.size()));
      if (fresh) pages.push_back(c.pages[i].before);
      slot[i] = int(n++);
      Put32(list, GuestOf(uint64_t(c.pages[i].index) << 12)), Put32(list, it->second);
    }
    Put32(cases, n), Put(cases, list.data(), list.size());
    of = n_cases++;
  }
  void Change(const Case& c, const std::vector<std::vector<uint8_t>>& in) {
    std::vector<uint8_t> list;
    uint32_t n = 0;
    for (size_t i = 0; i < in.size(); ++i)
      for (uint32_t k = 0; slot[i] >= 0 && k < 4096; k += 4)
        if (std::memcmp(in[i].data() + k, c.pages[i].before.data() + k, 4) != 0)
          Put32(list, uint32_t(slot[i]) << 12 | k), Put(list, in[i].data() + k, 4), ++n;
    Put32(changed, of), Put32(changed, n), Put(changed, list.data(), list.size());
    ++n_changed;
  }
  bool Write(const std::string& path, uint32_t id, uint32_t returns) const {
    FILE* f = std::fopen(path.c_str(), "wb");
    if (!f) return false;
    const uint32_t h[6] = {0x31525454u, id, returns, uint32_t(pages.size()), n_cases, n_changed};
    std::fwrite(h, 4, 6, f);
    for (const auto& p : pages) std::fwrite(p.data(), 1, 4096, f);
    std::fwrite(cases.data(), 1, cases.size(), f), std::fwrite(changed.data(), 1, changed.size(), f);
    return std::fclose(f) == 0;
  }
};

}  // namespace

int main(int argc, char** argv) {
  std::string dir;
  long long fuzz = 0;
  double seconds = 0;
  uint64_t seed = 1;
  bool time = false, stale = false, paths = false;
  std::string only, pack_to;
  uint32_t pack_id = 0, pack_cases = 1000;
  Pack pack;
  std::vector<int> packed(4096, -1);  // a case -> its number in the pack
  std::vector<std::pair<uint32_t, uint32_t>> keep;
  for (int i = 1; i < argc; ++i) {
    const std::string a = argv[i];
    if (a == "--fuzz") fuzz = std::atoll(argv[++i]);
    else if (a == "--seconds") seconds = std::atof(argv[++i]);
    else if (a == "--seed") seed = std::strtoull(argv[++i], nullptr, 10);
    else if (a == "--time") time = true;
    else if (a == "--stale") stale = true;
    else if (a == "--paths") paths = true;
    else if (a == "--verbose") g_verbose = true;
    else if (a == "--keep" && i + 1 < argc) {  // A-B: guest addresses whose words are not changed (a sorted table, say)
      char* end = nullptr;
      const uint32_t from = uint32_t(std::strtoul(argv[++i], &end, 16));
      keep.push_back({from, *end == '-' ? uint32_t(std::strtoul(end + 1, nullptr, 16)) : from + 4});
    }
    else if (a == "--only") only = argv[++i];
    else if (a == "--r3") g_r3 = true;
    else if (a == "--f1") g_f1 = true;
    else if (a == "--v1") g_v1 = true;
    else if (a == "--pack") pack_to = argv[++i];
    else if (a == "--pack-id") pack_id = uint32_t(std::strtoul(argv[++i], nullptr, 16));
    else if (a == "--pack-cases") pack_cases = uint32_t(std::atoi(argv[++i]));
    else dir = a;
  }
  std::vector<Case> cases;
  std::vector<std::filesystem::path> files;
  std::error_code ec;
  for (const auto& e : std::filesystem::directory_iterator(dir, ec))
    if (e.path().extension() == ".bin" && (only.empty() || e.path().stem().string() == only)) files.push_back(e.path());
  std::sort(files.begin(), files.end());
  for (const auto& p : files) {
    Case c;
    if (Load(p, c)) cases.push_back(std::move(c)); else std::printf("cannot read %s\n", p.string().c_str());
  }
  if (cases.empty()) return std::printf("no captures in %s\n", dir.c_str()), 2;
  g_base = static_cast<uint8_t*>(VirtualAlloc(nullptr, 0x100020000ull, MEM_RESERVE, PAGE_READWRITE));
  VirtualAlloc(g_base, size_t(kCardPages) << 12, MEM_COMMIT, PAGE_READWRITE);

  HANDLE me = nullptr;
  DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &me, 0, FALSE, DUPLICATE_SAME_ACCESS);
  CreateThread(nullptr, 0, Watch, me, 0, nullptr);
  uint32_t sane = 0, equal = 0, differ = 0, declined = 0, faulted = 0, no_original = 0, nans = 0;
  double t_game = 0, t_native = 0;
  const auto say = [&](const std::string& s) {
    if (g_said++ < 12 || g_verbose) std::printf("%s\n", s.c_str());
  };
  const auto one = [&](const Case& c, const std::vector<std::vector<uint8_t>>& in, const std::string& name, bool real) {
    const Result a = Run(c, in, false);
    if (a.status == 2) {
      ++no_original;
      if (real) {
        char t[300];
        if (a.code == 0xE0545442u)
          std::snprintf(t, sizeof t, "  %s: the ORIGINAL calls the kernel's %s, which the bench does not have (stubs.cpp)",
                        name.c_str(), tt_bench_missing);
        else
          std::snprintf(t, sizeof t, "  %s: the ORIGINAL faults in the bench (code %08X at guest %08X, rva %llX): a page the "
                        "capture has not, or a call of something the bench does not have", name.c_str(), a.code,
                        GuestOf(a.fault - uint64_t(g_base)), (unsigned long long)a.rip);
        say(t);
      }
      return;
    }
    if (real) {
      Result g;
      g.ctx = c.ctx1, g.cards = a.cards;
      for (const Page& q : c.pages) g.mem.push_back(q.after);
      const std::string d = Compare(c, g, a, false);
      if (d.empty()) ++sane; else if (g_verbose) std::printf("  %s: replayed original differs from the game's result:%s\n", name.c_str(), d.c_str());
    }
    const Result b = Run(c, in, true);
    if (b.status == 1) {
      const std::string after = Compare(c, a, b, true);
      if (after.empty())
        ++declined;
      else
        ++differ;
      say("  " + name + ": the native declined" + (b.wrote ? " AFTER WRITING" : "") + (after.empty() ? "" : ", and the copy after it DIFFERS" + after));
      return;
    }
    if (b.status == 3) {
      ++faulted;
      say("  " + name + ": the native declined, and the copy after it FAULTS (registers or memory changed)");
      return;
    }
    if (b.status == 2) {
      ++faulted;
      char t[220];
      const uint64_t rel = b.fault - uint64_t(g_base);
      std::snprintf(t, sizeof t, "  %s: the NATIVE faults: code %08X, %s %llX, rva %llX (the original never touches that page)",
                    name.c_str(), b.code, rel < 0x100020000ull ? "guest" : "host address",
                    (unsigned long long)(rel < 0x100020000ull ? GuestOf(rel) : b.fault), (unsigned long long)b.rip);
      say(t);
      return;
    }
    const std::string d = Compare(c, a, b, true);
    if (d.empty()) {
      ++equal;
    } else {
      ++differ, nans += g_only_nans;
      say("  " + name + ": DIFFERS" + d);
    }
  };
  // The recorder can miss a page (one another thread had just opened). The replay stays a fair comparison with any contents,
  // since both versions see the same: the page comes from the nearest recording that has it, of this function or another.
  uint32_t borrowed = 0;
  std::vector<Case> others;
  bool others_read = false;
  const auto complete = [&](size_t k) {
    Case& c = cases[k];
    for (int round = 0; round < 64; ++round) {
      std::vector<std::vector<uint8_t>> now;
      for (const Page& q : c.pages) now.push_back(q.before);
      const Result a = Run(c, now, false);
      if (a.status != 2 || a.code != EXCEPTION_ACCESS_VIOLATION) return;
      const uint64_t rel = a.fault - uint64_t(g_base);
      if (rel >= 0x100010000ull) return;
      const uint32_t index = uint32_t(rel >> 12);
      if (index < kCardPages) return;
      const Page* donor = nullptr;
      const auto look = [&](const Case& o) {
        for (const Page& q : o.pages)
          if (q.index == index && !donor) donor = &q;
        return donor != nullptr;
      };
      for (size_t d = 1; d < cases.size() && !donor; ++d) {
        if (k >= d && look(cases[k - d])) break;
        if (k + d < cases.size() && look(cases[k + d])) break;
      }
      if (!donor && !others_read) {  // every page any recording holds (tools/native_bench/pages.py)
        others_read = true;
        if (FILE* f = std::fopen((std::filesystem::path(dir).parent_path().parent_path() / "bench/pages.bin").string().c_str(), "rb")) {
          uint32_t h[4], idx[2];
          Case o;
          for (uint32_t i = std::fread(h, 4, 4, f) == 4 ? h[1] : 0; i; --i) {
            Page q;
            q.before.resize(4096);
            if (std::fread(idx, 4, 2, f) != 2 || std::fread(q.before.data(), 1, 4096, f) != 4096) break;
            q.index = idx[0];
            o.pages.push_back(std::move(q));
          }
          others.push_back(std::move(o));
          std::fclose(f);
        }
      }
      for (size_t d = 0; d < others.size() && !donor; ++d) look(others[d]);
      if (!donor) return;
      Page q;
      q.index = index, q.before = donor->before, q.after = donor->before;
      VirtualAlloc(g_base + (uint64_t(index) << 12), 4096, MEM_COMMIT, PAGE_READWRITE);
      c.pages.push_back(std::move(q));
      ++borrowed;
    }
  };
  if (paths) {
    uint32_t n = 0, wrong = 0, cannot = 0;
    uint64_t* const at = tt_bench_blocks(&n);
    for (size_t k = 0; k < cases.size(); ++k) {
      Map(cases[k], true);
      complete(k);
      const Case& c = cases[k];
      std::vector<std::vector<uint8_t>> in;
      for (const Page& q : c.pages) in.push_back(q.before);
      Result a = Run(c, in, false);
      std::fill(at, at + n, 0);
      g_paths = true;
      Result b = Run(c, in, false);
      g_paths = false;
      b.cards = a.cards;  // the recompiler's raw text marks none: a later step adds them
      Map(c, false);
      if (a.status || b.status) {
        ++cannot;
        continue;
      }
      for (Result* r : {&a, &b})  // two builds of one x86 addition may leave a NaN with either sign
        for (auto& page : r->mem)
          for (uint32_t k = 0; k < 4096; k += 4)
            if ((Be(page.data() + k) & 0x7FFFFFFFu) > 0x7F800000u) std::memset(page.data() + k, 0x7F, 4);
      const std::string d = Compare(c, a, b, true);
      if (!d.empty() && wrong++ < 2) std::printf("  %s:%s\n", c.name.c_str(), d.c_str());
      std::printf("BLOCKS %s", c.name.c_str());
      for (uint32_t i = 0; i < n; ++i) std::printf(" %llu", (unsigned long long)at[i]);
      std::printf("\n");
    }
    std::printf("PATHS: %zu calls, %u cannot run here, %u where the counted form differs from the original\n", cases.size(), cannot, wrong);
    return wrong ? 1 : 0;
  }
  for (size_t k = 0; k < cases.size(); ++k) {
    Map(cases[k], true);
    complete(k);
    const Case& c = cases[k];
    std::vector<std::vector<uint8_t>> in;
    for (const Page& q : c.pages) in.push_back(q.before);
    const uint32_t cannot = no_original;
    one(c, in, c.name, true);
    if (!pack_to.empty() && cannot == no_original && Pack::FencesOnly(g_bench_calls) && pack.n_cases < pack_cases && k < packed.size())
      packed[k] = int(pack.n_cases), pack.Add(c);
    if (time && !no_original && !faulted) t_game += Time(c, in, false), t_native += Time(c, in, true);
    Map(c, false);
  }
  const PPCContext& first = *reinterpret_cast<const PPCContext*>(cases[0].ctx0.data());
  std::printf("%zu captured calls (first: r3 %08X r4 %08X r5 %08X, %zu pages): the replayed original equals the game's own "
              "result in %u\n", cases.size(), first.r3.u32, first.r4.u32, first.r5.u32, cases[0].pages.size(), sane);
  if (borrowed) std::printf("(%u pages the recorder missed were borrowed from other recordings)\n", borrowed);
  std::printf("REAL CALLS: %u equal, %u differ, %u declined, %u native faults, %u the original cannot run here\n", equal, differ,
              declined, faulted, no_original);
  if (time && t_native > 0)
    std::printf("PC time over all captures (best of 200, x86, a rough guide only): game's code %.0f ns, native %.0f ns: x%.2f\n",
                t_game, t_native, t_game / t_native);
  int bad = differ + faulted;
  if (stale) {
    equal = differ = declined = faulted = no_original = 0;
    uint32_t own = 0;
    std::mt19937_64 rng(seed);
    for (const Case& c : cases) {
      Map(c, true);
      const uint32_t r1 = reinterpret_cast<const PPCContext*>(c.ctx0.data())->r1.u32;
      std::vector<std::vector<uint8_t>> in;
      for (const Page& q : c.pages) in.push_back(q.before);
      const Result game = Run(c, in, false);
      for (int form = 0; form < 3 && game.status == 0; ++form) {
        auto other = in;
        for (size_t i = 0; i < c.pages.size(); ++i)
          for (uint32_t k = 0; k < 4096; k += 4) {
            const uint32_t ga = GuestOf(uint64_t(c.pages[i].index) << 12) + k;
            if (ga >= r1 || ga + kDeadFrame < r1) continue;
            const uint32_t any = uint32_t(rng());
            const uint32_t w = form == 0 ? 0 : form == 1 ? any : std::bit_cast<uint32_t>(float(int32_t(any)) * 0x1p-24f);
            uint8_t* p = other[i].data() + k;
            p[0] = uint8_t(w >> 24), p[1] = uint8_t(w >> 16), p[2] = uint8_t(w >> 8), p[3] = uint8_t(w);
          }
        // The original's own result may hold such a word (a local it never set). A native that gives another one there is not wrong.
        const Result b = Run(c, other, false);
        if (b.status) {
          ++own;
          continue;
        }
        if (!Compare(c, game, b, true).empty()) {
          const Result n = Run(c, other, true);
          if (n.status == 0 && !Compare(c, b, n, true).empty()) {
            ++own;
            continue;
          }
        }
        one(c, other, c.name + (form == 0 ? " zeros" : form == 1 ? " any bits" : " floats") + " below r1", false);
      }
      Map(c, false);
    }
    std::printf("OTHER WORDS BELOW r1: %u equal, %u differ, %u declined, %u native faults (%u left out: the original's own result depends on them)\n",
                equal, differ, declined, faulted, own);
    bad += differ + faulted + declined;
  }
  if (fuzz > 0) {
    equal = differ = declined = faulted = no_original = nans = 0;
    const auto begun = std::chrono::steady_clock::now();
    std::mt19937_64 rng(seed);
    const long long per = std::max<long long>(1, fuzz / (long long)cases.size());
    for (const Case& c : cases) {
      const int in_pack = packed[size_t(&c - cases.data()) % packed.size()];
      if (in_pack >= 0) {  // (which page is which, again)
        pack.of = uint32_t(in_pack), pack.slot.assign(c.pages.size(), -1);
        int n = 0;
        for (size_t i = 0; i < c.pages.size(); ++i)
          if (c.pages[i].index >= kCardPages && !InTable(c.pages[i].index)) pack.slot[i] = n++;
      }
      Map(c, true);
      const uint32_t r1 = reinterpret_cast<const PPCContext*>(c.ctx0.data())->r1.u32;
      // Words that read as ordinary floats and did not come from the stack or the image.
      std::vector<std::pair<size_t, uint32_t>> at;
      // Not an address that a recorded page holds: a heap at 3Exxxxxx or BExxxxxx reads as floats of about 0.3, and a list whose
      // pointers are changed is no case of the game's (the Switch crashes on some that go through here by luck).
      std::vector<uint32_t> known;
      for (const Page& q : c.pages) known.push_back(GuestOf(uint64_t(q.index) << 12) >> 12);
      std::sort(known.begin(), known.end());
      const auto address = [&](uint32_t w) { return (w & 3) == 0 && std::binary_search(known.begin(), known.end(), w >> 12); };
      for (size_t i = 0; i < c.pages.size(); ++i) {
        const uint32_t ga = GuestOf(uint64_t(c.pages[i].index) << 12);
        if (ga >= 0x82000000u && ga < 0x83000000u) continue;
        if (ga < r1 + 0x1000u && ga + kDeadFrame > r1) continue;
        for (uint32_t k = 0; k < 4096; k += 4) {
          const uint32_t w = Be(c.pages[i].before.data() + k);
          const float f = std::fabs(std::bit_cast<float>(w));
          if (address(w)) continue;
          if (std::any_of(keep.begin(), keep.end(), [&](const auto& r) { return ga + k >= r.first && ga + k < r.second; })) continue;
          if (f > 1e-5f && f < 3e4f && (w & 0x7FFFFFFFu) < 0x46F00000u && (w & 0x007FFFFFu) != 0) at.push_back({i, k});
          else if (w == 0x3F800000u || w == 0xBF800000u) at.push_back({i, k});
        }
      }
      for (long long n = 0; n < per && !at.empty(); ++n) {
        // --seconds: every recorded call gets its share of the time, so that a slow function is not only tried on the first few.
        if (seconds > 0 && std::chrono::duration<double>(std::chrono::steady_clock::now() - begun).count() >
                               seconds * double(&c - cases.data() + 1) / double(cases.size()))
          break;
        std::vector<std::vector<uint8_t>> in;
        for (const Page& q : c.pages) in.push_back(q.before);
        const uint32_t changes = 1u + uint32_t(rng() % std::min<uint64_t>(at.size(), 1ull << (rng() % 9)));
        for (uint32_t m = 0; m < changes; ++m) {
          const auto [i, k] = at[rng() % at.size()];
          uint8_t* p = in[i].data() + k;
          float f = std::bit_cast<float>(Be(p));
          switch (rng() % 8) {
            case 0: f = -f; break;
            case 1: f = 0.0f; break;
            case 2: f *= 1.0f + float(int64_t(rng() % 2001) - 1000) * 1e-3f; break;
            case 3: f += float(int64_t(rng() % 2001) - 1000) * 1e-3f; break;
            default: f *= 1.0f + float(int64_t(rng() % 2001) - 1000) * 1e-6f; break;
          }
          const uint32_t w = std::bit_cast<uint32_t>(f);
          p[0] = uint8_t(w >> 24), p[1] = uint8_t(w >> 16), p[2] = uint8_t(w >> 8), p[3] = uint8_t(w);
        }
        const uint32_t cannot = no_original, wrong = differ + faulted;
        one(c, in, c.name + " fuzz " + std::to_string(n), false);
        if (differ + faulted != wrong && g_said <= 12) {  // what was changed: is it a call the game could make?
          std::string t = "    changed:";
          int shown = 0;
          for (const auto& [i, k] : at) {
            const uint32_t was = Be(c.pages[i].before.data() + k), is = Be(in[i].data() + k);
            if (was == is) continue;
            char b[80];
            std::snprintf(b, sizeof b, " %08X %08X -> %08X,", GuestOf(uint64_t(c.pages[i].index) << 12) + k, was, is);
            if (shown++ < 6) t += b;
          }
          std::printf("%s %d words in all\n", t.c_str(), shown);
        }
        if (in_pack >= 0 && cannot == no_original && Pack::FencesOnly(g_bench_calls)) pack.Change(c, in);
      }
      Map(c, false);
    }
    std::printf("FUZZED CALLS: %u equal, %u differ, %u declined, %u native faults (%u skipped: the original itself faults)\n",
                equal, differ, declined, faulted, no_original);
    if (nans) std::printf("ONLY NANS: in %u of the calls that differ, each differing word is one NaN for another\n", nans);
    bad += differ + faulted;
  }
  if (!pack_to.empty())
    std::printf("%s: %u calls, %u changed ones, %zu pages%s\n", pack_to.c_str(), pack.n_cases, pack.n_changed, pack.pages.size(),
                pack.Write(pack_to, pack_id, uint32_t(g_r3) | uint32_t(g_f1) << 1 | uint32_t(g_v1) << 2) ? "" : ": CANNOT BE WRITTEN");
  return bad ? 1 : 0;
}
