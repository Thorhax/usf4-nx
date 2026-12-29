// tabletennis-nx (2026-12-27): recorded calls of the hand-written natives (cpu/hot/natives), replayed inside the game's own program
// before the game starts. The PC bench (tools/native_bench) runs the same calls, but only through the x86 build: a native's
// AArch64 branches (its inline assembly, its fused operations, card()) run here for the first time, beside the Switch's own
// machine copy of the function, and both are timed on the real processor.
//
// tabletennis_replay = a folder with *.ttr files (native_bench/nb.py pack <ID>: the format is described at Pack in
// native_bench/replay.cpp). They hold game memory: never leave them on a card, never commit or send them. For each file:
//   - every recorded call and every changed one: the copy from the recorded memory, the native from the same memory, then every
//     word of the pages and every register a caller may read, compared bit for bit (NaN against NaN is counted apart);
//   - the time of each recorded call, both ways: right after its pages were written (warm), and with the caches full of
//     something else (cold: nearer to the game, where three threads share the 2 MB).
// The results go to the log and to result.txt in the folder, function by function. The game does not start afterwards.
//
// A host file (no renut_pch.h): the game's code is entered through rex::ppc::CallGuest, which puts the registers' address in x27.
#include "cpu/tabletennis_replay.h"

#include <rex/cvar.h>
#include <rex/logging.h>
#include <rex/memory/utils.h>
#include <rex/ppc/context.h>
#include <rex/ppc/func.h>
#include <rex/system/kernel_state.h>
#include <rex/system/thread_state.h>
#include <rex/system/xmemory.h>
#include <rex/system/xthread.h>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <string>
#include <thread>
#include <vector>

REXCVAR_DEFINE_STRING(tabletennis_replay, "", "TableTennis",
                      "Diagnostic: a folder of recorded calls (*.ttr, tools/native_bench/nb.py pack): each hand-written native is "
                      "compared with its machine copy on them, both are timed, result.txt is written there, and the game does not start")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(tabletennis_replay_timing, true, "TableTennis",
                    "tabletennis_replay: also time each native against its copy (off: only compare them)")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);

namespace banjo::hand::tt {

namespace {

constexpr uint32_t kPage = 4096;

inline uint64_t Ticks() noexcept {
#if defined(__aarch64__)
  uint64_t t;
  __asm__ volatile("isb\n\tmrs %0, cntpct_el0" : "=r"(t));
  return t;
#else
  return uint64_t(std::chrono::steady_clock::now().time_since_epoch().count());
#endif
}
constexpr double TicksPerUs() {
#if defined(__aarch64__)
  return 19.2;
#else
  return double(std::chrono::steady_clock::period::den) / std::chrono::steady_clock::period::num / 1e6;
#endif
}

struct Reader {
  const uint8_t* p;
  const uint8_t* end;
  bool ok = true;
  const uint8_t* Take(size_t n) {
    if (size_t(end - p) < n) return ok = false, nullptr;
    const uint8_t* at = p;
    p += n;
    return at;
  }
  uint32_t U32() {
    uint32_t v = 0;
    if (const uint8_t* at = Take(4)) std::memcpy(&v, at, 4);
    return v;
  }
};

struct Pair {
  uint32_t guest, page;
};
struct Case {
  const uint8_t* registers;  // r0-r31, f0-f31: u64 each; v0-v127: 16 bytes each
  std::vector<Pair> pages;
};
struct Change {
  uint32_t of, n;
  const uint8_t* words;  // n x {page of the case << 12 | byte, the word as memory holds it}
};
struct File {
  std::vector<uint8_t> bytes;
  uint32_t id = 0, flags = 0;
  const uint8_t* pages = nullptr;
  std::vector<Case> cases;
  std::vector<Change> changes;
};
constexpr size_t kRegisters = 64 * 8 + 128 * 16;

bool Load(const std::filesystem::path& path, File& f) {
  FILE* h = std::fopen(path.string().c_str(), "rb");
  if (!h) return false;
  std::fseek(h, 0, SEEK_END);
  const long size = std::ftell(h);
  std::fseek(h, 0, SEEK_SET);
  f.bytes.resize(size > 0 ? size_t(size) : 0);
  const bool all = std::fread(f.bytes.data(), 1, f.bytes.size(), h) == f.bytes.size();
  std::fclose(h);
  if (!all) return false;
  Reader r{f.bytes.data(), f.bytes.data() + f.bytes.size()};
  if (r.U32() != 0x31525454u) return false;  // "TTR1"
  f.id = r.U32(), f.flags = r.U32();
  const uint32_t pages = r.U32(), cases = r.U32(), changes = r.U32();
  f.pages = r.Take(size_t(pages) * kPage);
  for (uint32_t i = 0; i < cases && r.ok; ++i) {
    Case c{r.Take(kRegisters), {}};
    const uint32_t n = r.U32();
    for (uint32_t k = 0; k < n && r.ok; ++k) {
      Pair q{};
      q.guest = r.U32(), q.page = r.U32();
      if (q.page >= pages) return false;
      c.pages.push_back(q);
    }
    f.cases.push_back(std::move(c));
  }
  for (uint32_t i = 0; i < changes && r.ok; ++i) {
    Change c{};
    c.of = r.U32(), c.n = r.U32(), c.words = r.Take(size_t(c.n) * 8);
    if (c.of >= f.cases.size()) return false;
    f.changes.push_back(c);
  }
  return r.ok;
}

inline uint8_t* Host(uint8_t*, uint32_t guest) { return rex::system::kernel_state()->memory()->TranslateVirtual<uint8_t*>(guest); }

// The game's memory is not laid out yet: the pages the recording had are made here, below the kernel's own heaps (which are
// never used again: the program ends after this).
bool Commit(uint8_t* base, uint32_t guest) {
  return rex::memory::AllocFixed(Host(base, guest), kPage, rex::memory::AllocationType::kCommit,
                                 rex::memory::PageAccess::kReadWrite) != nullptr;
}

struct Replay {
  uint8_t* base;
  const File& f;
  std::vector<uint8_t> copy_memory;
  std::string first;  // what the first differing call looks like
  uint32_t equal = 0, nan_only = 0, differ = 0, declined = 0;

  void Memory(const Case& c, const Change* change) const {
    for (const Pair& q : c.pages) std::memcpy(Host(base, q.guest), f.pages + size_t(q.page) * kPage, kPage);
    for (uint32_t i = 0; change && i < change->n; ++i) {
      uint32_t at;
      std::memcpy(&at, change->words + size_t(i) * 8, 4);
      if ((at >> 12) < c.pages.size()) std::memcpy(Host(base, c.pages[at >> 12].guest) + (at & 0xFFF), change->words + size_t(i) * 8 + 4, 4);
    }
  }
  static void Registers(const Case& c, PPCContext& ctx) {
    const uint8_t* p = c.registers;
    const auto word = [&](PPCRegister& r) { std::memcpy(&r.u64, p, 8), p += 8; };
    word(ctx.r0), word(ctx.r1), word(ctx.r2), word(ctx.r3);
    for (int i = 0; i < 28; ++i) word((&ctx.r4)[i]);
    for (int i = 0; i < 32; ++i) word((&ctx.f0)[i]);
    std::memcpy(static_cast<void*>(&ctx.v0), p, 128 * 16);
  }
  static bool Nan(uint32_t memory_word) { return (__builtin_bswap32(memory_word) & 0x7FFFFFFFu) > 0x7F800000u; }

  void Note(const char* name, uint64_t copy, uint64_t native) {
    if (first.size() > 300) return;
    char t[96];
    std::snprintf(t, sizeof t, " %s: copy %llX, native %llX;", name, (unsigned long long)copy, (unsigned long long)native);
    first += t;
  }

  void One(const ReplayEntry& e, const PPCContext& thread, const Case& c, const Change* change, uint32_t number) {
    alignas(64) PPCContext a = thread, b = thread;
    Memory(c, change), Registers(c, a);
    rex::ppc::CallGuest(e.copy, a, base);
    copy_memory.resize(c.pages.size() * kPage);
    for (size_t i = 0; i < c.pages.size(); ++i) std::memcpy(copy_memory.data() + i * kPage, Host(base, c.pages[i].guest), kPage);
    Memory(c, change), Registers(c, b);
    rex::ppc::CallGuest(e.native, b, base);
    const bool left = g_replay_declined;  // declined: the copy goes on with what it left, as in the game
    if (left) rex::ppc::CallGuest(e.copy, b, base);
    uint32_t r1;
    {
      uint64_t v;
      std::memcpy(&v, c.registers + 8, 8);
      r1 = uint32_t(v);
    }
    uint32_t words = 0, nans = 0;
    const bool say = first.empty();
    char name[32];
    for (size_t i = 0; i < c.pages.size(); ++i) {
      const uint8_t* was = copy_memory.data() + i * kPage;
      const uint8_t* is = Host(base, c.pages[i].guest);
      if (std::memcmp(was, is, kPage) == 0) continue;
      for (uint32_t k = 0; k < kPage; k += 4) {
        const uint32_t guest = c.pages[i].guest + k;
        if (guest < r1 && guest >= r1 - 0x40000u) continue;  // the callee's dead frame (133 KB in 820FCE88)
        uint32_t u, v;
        std::memcpy(&u, was + k, 4), std::memcpy(&v, is + k, 4);
        if (u == v) continue;
        if (Nan(u) && Nan(v)) {
          ++nans;
          continue;
        }
        ++words;
        if (say) std::snprintf(name, sizeof name, "%08X", guest), Note(name, __builtin_bswap32(u), __builtin_bswap32(v));
      }
    }
    const auto reg = [&](const char* kind, int i, uint64_t u, uint64_t v) {
      if (u == v) return;
      ++words;
      if (say) std::snprintf(name, sizeof name, "%s%d", kind, i), Note(name, u, v);
    };
    reg("r", 1, a.r1.u32, b.r1.u32), reg("r", 2, a.r2.u32, b.r2.u32), reg("r", 13, a.r13.u32, b.r13.u32);
    for (int i = 0; i < 18; ++i) reg("r", 14 + i, (&a.r14)[i].u64, (&b.r14)[i].u64);
    for (int i = 0; i < 18; ++i) reg("f", 14 + i, (&a.f14)[i].u64, (&b.f14)[i].u64);
    if (f.flags & 1) reg("r", 3, a.r3.u64, b.r3.u64);
    if (f.flags & 2) reg("f", 1, a.f1.u64, b.f1.u64);
    for (int i = 0; i < 128; ++i) {
      if ((i < 14 && !(i == 1 && (f.flags & 4))) || (i >= 32 && i < 64)) continue;  // v0-v13 and v32-v63 are the callee's
      if (std::memcmp(&(&a.v0)[i], &(&b.v0)[i], 16) != 0) reg("v", i, (&a.v0)[i].u64[0], (&b.v0)[i].u64[0] ^ ((&a.v0)[i].u64[0] == (&b.v0)[i].u64[0]));
    }
    if (words) {
      ++differ;
      if (say) {
        char t[96];
        std::snprintf(t, sizeof t, "%s %u, %u words:", change ? "changed call" : "call", number, words);
        first = t + first;
      }
    } else if (left) {
      ++declined;
    } else if (nans) {
      ++nan_only;
    } else {
      ++equal;
    }
  }

  // The mean microseconds of a call over all recorded ones, `rounds` times each.
  double Time(const PPCContext& thread, bool cold, int rounds, void (*run)(PPCContext&, uint8_t*)) const {
    static std::vector<uint64_t> other(4 * 1024 * 1024 / 8, 1);
    alignas(64) PPCContext ctx;
    uint64_t total = 0, nothing = 0, sink = 0;
    for (int k = 0; k < rounds; ++k)
      for (const Case& c : f.cases) {
        Memory(c, nullptr);
        ctx = thread;
        Registers(c, ctx);
        if (cold)
          for (size_t i = 0; i < other.size(); i += 8) sink += other[i], other[i] = sink;
        const uint64_t t0 = Ticks(), t1 = Ticks();
        rex::ppc::CallGuest(run, ctx, base);
        const uint64_t t2 = Ticks();
        total += t2 - t1, nothing += t1 - t0;
      }
    const double calls = double(rounds) * double(f.cases.size());
    return calls > 0 ? (double(total) - double(nothing)) / TicksPerUs() / calls : 0;
  }
};

void Say(const std::filesystem::path& folder, const std::string& line) {
  REXLOG_INFO("[replay] {}", line);
  if (FILE* h = std::fopen((folder / "result.txt").string().c_str(), "ab")) {
    std::fwrite(line.data(), 1, line.size(), h), std::fputc('\n', h);
    std::fclose(h);
  }
}

int Work(const std::filesystem::path& folder, uint8_t* base) {
  uint32_t entries = 0;
  const ReplayEntry* entry = ReplayEntries(entries);
  const PPCContext& thread = *rex::system::XThread::GetCurrentThread()->thread_state()->context();
  std::vector<std::filesystem::path> files;
  std::error_code ec;
  for (const auto& e : std::filesystem::directory_iterator(folder, ec))
    if (e.path().extension() == ".ttr") files.push_back(e.path());
  std::sort(files.begin(), files.end());
  std::remove((folder / "result.txt").string().c_str());
  Say(folder, fmt::format("{} files, {} natives in the program", files.size(), entries));
  uint32_t bad = 0;
  for (const auto& path : files) {
    File f;
    if (!Load(path, f)) {
      Say(folder, path.filename().string() + ": cannot be read"), ++bad;
      continue;
    }
    const ReplayEntry* e = std::find_if(entry, entry + entries, [&](const ReplayEntry& x) { return x.id == f.id; });
    if (e == entry + entries) {
      Say(folder, fmt::format("sub_{:08X}: not on the list of natives", f.id)), ++bad;
      continue;
    }
    bool memory = true;
    for (const Case& c : f.cases) {
      for (const Pair& q : c.pages) memory = memory && Commit(base, q.guest);
      uint64_t r1;
      std::memcpy(&r1, c.registers + 8, 8);
      for (uint32_t k = 0; k <= 64; ++k) memory = memory && Commit(base, ((uint32_t(r1) & ~(kPage - 1)) - k * kPage));  // its callees' stack
    }
    if (!memory) {
      Say(folder, fmt::format("sub_{:08X}: its memory cannot be made", f.id)), ++bad;
      continue;
    }
    Say(folder, "> " + path.filename().string());  // the last of these is the one that did not come back
    Replay r{base, f};
    for (uint32_t i = 0; i < f.cases.size(); ++i) r.One(*e, thread, f.cases[i], nullptr, i);
    std::string line = fmt::format("sub_{:08X}: calls {} equal, {} NaN only, {} DIFFER, {} declined", f.id, r.equal, r.nan_only, r.differ, r.declined);
    bad += r.differ;
    r.equal = r.nan_only = r.differ = r.declined = 0;
    for (uint32_t i = 0; i < f.changes.size(); ++i) r.One(*e, thread, f.cases[f.changes[i].of], &f.changes[i], i);
    line += fmt::format("; changed {} equal, {} NaN only, {} DIFFER, {} declined", r.equal, r.nan_only, r.differ, r.declined);
    bad += r.differ;
    if (!REXCVAR_GET(tabletennis_replay_timing)) {
      if (!r.first.empty()) line += "\n    first: " + r.first;
      Say(folder, line);
      continue;
    }
    const int rounds = std::max(1, int(1000 / std::max<size_t>(1, f.cases.size()))), cold = std::max(1, rounds / 4);
    const double nw = r.Time(thread, false, rounds, e->native), cw = r.Time(thread, false, rounds, e->copy);
    const double nc = r.Time(thread, true, cold, e->native), cc = r.Time(thread, true, cold, e->copy);
    line += fmt::format("; us a call warm: copy {:.3f}, native {:.3f}, {:.0f} %; cold: copy {:.3f}, native {:.3f}, {:.0f} %", cw, nw,
                        cw > 0 ? nw / cw * 100 : 0, cc, nc, cc > 0 ? nc / cc * 100 : 0);
    if (!r.first.empty()) line += "\n    first: " + r.first;
    Say(folder, line);
  }
  Say(folder, bad ? fmt::format("END: {} problems", bad) : std::string("END: everything equal"));
  return 0;
}

}  // namespace

void ReplayIfAsked(uint8_t* base) {
  const std::string folder = REXCVAR_GET(tabletennis_replay);
  if (folder.empty()) return;
  g_replaying = true;
  // A guest thread's surroundings (its stack, its rounding and flush mode), as the recorded calls had.
  auto thread = rex::system::object_ref<rex::system::XHostThread>(
      new rex::system::XHostThread(rex::system::kernel_state(), 512 * 1024, 0, [folder, base] { return Work(folder, base); }));
  thread->set_name("Native replay");
  thread->Create();
  thread->Wait(0, 0, 0, nullptr);
#if defined(__SWITCH__)
  for (;;) std::this_thread::sleep_for(std::chrono::seconds(1));  // closed by hand: the kernel's memory is no longer what it thinks
#else
  std::_Exit(0);
#endif
}

}  // namespace banjo::hand::tt
