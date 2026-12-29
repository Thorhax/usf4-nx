// Port 1151 (2026-12-26): the PowerPC instruction tests' runner, shared by the Switch homebrew (nro/main.cpp, where all of
// this was, tw2de_nx 2026-11-01) and the PC program (host/main.cpp, build_ppc_tests.py --host). It reads the data
// build_ppc_tests.py makes and calls the generated functions; both programs give it the same.
//
// tests.bin: per test the function's index, then its operations (set a register / memory, check one); names.txt: the
// names; known.txt: "name<TAB>why" for the cases whose expectation is not the hardware's (build_ppc_tests.py).
#pragma once

#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <string>
#include <unordered_map>
#include <vector>

#include "ppc_config.h"
#include <rex/ppc.h>

PPCRegister* R(PPCContext& c, int n);
PPCRegister* F(PPCContext& c, int n);
PPCVRegister* V(PPCContext& c, int n);
uint32_t CR(PPCContext& c);
using Fn = void (*)(PPCContext&, uint8_t*);
extern Fn g_fns[];
extern int g_nfns;

namespace ppctests {
struct Op {
  uint8_t kind, reg, lane, pad;
  uint32_t pad2;
  uint64_t v;
};

// The guest memory the tests use: 0x10000000 .. 0x10000000 + kWindow (their MEMORY_IN / MEMORY_OUT addresses and
// the registers pointing there). base = window - 0x10000000, as the generated code adds the guest address to it.
constexpr uint32_t kWindowStart = 0x10000000u;
constexpr size_t kWindow = 0x100000;

inline bool ReadFile(const char* path, std::vector<uint8_t>& out) {
  FILE* f = fopen(path, "rb");
  if (!f)
    return false;
  fseek(f, 0, SEEK_END);
  const long n = ftell(f);
  fseek(f, 0, SEEK_SET);
  out.resize(size_t(n));
  const bool ok = fread(out.data(), 1, out.size(), f) == out.size();
  fclose(f);
  return ok;
}

inline std::vector<std::string> ReadLines(const char* path) {
  std::vector<std::string> lines;
  FILE* f = fopen(path, "r");
  if (!f)
    return lines;
  char line[1024];
  while (fgets(line, sizeof line, f)) {
    line[strcspn(line, "\r\n")] = 0;
    lines.push_back(line);
  }
  fclose(f);
  return lines;
}

inline std::unordered_map<std::string, std::string> ReadKnown(const char* path) {
  std::unordered_map<std::string, std::string> known;
  for (const std::string& l : ReadLines(path)) {
    const size_t tab = l.find('\t');
    if (tab != std::string::npos)
      known[l.substr(0, tab)] = l.substr(tab + 1);
  }
  return known;
}

// The end of the run: how many tests ran, failed, and failed with a known wrong expectation.
struct Counts {
  int run = 0, failed = 0, known = 0;
};

// Runs every test of `data`. log: every failure, one line a register (null: none); show: how many failing tests are
// also named on stdout; reset_fp puts the host's floating point back to its defaults before each test; progress is
// called every 16384 tests.
template <class ResetFp, class Progress>
Counts RunTests(const std::vector<uint8_t>& data, const std::vector<std::string>& names,
                const std::unordered_map<std::string, std::string>& known, uint8_t* window, FILE* log, int show,
                ResetFp reset_fp, Progress progress) {
  uint8_t* base = window - kWindowStart;
  auto in_window = [](uint64_t a) { return a >= kWindowStart && a < kWindowStart + kWindow; };
  size_t pos = 0;
  int idx = 0, shown = 0;
  Counts c;
  while (pos + 8 <= data.size()) {
    uint32_t fi, nops;
    memcpy(&fi, &data[pos], 4);
    memcpy(&nops, &data[pos + 4], 4);
    pos += 8;
    const Op* ops = reinterpret_cast<const Op*>(&data[pos]);
    pos += size_t(nops) * sizeof(Op);
    const std::string& name = idx < int(names.size()) ? names[idx] : std::string("?");
    ++idx;
    if (fi >= uint32_t(g_nfns))
      continue;

    reset_fp();
    ppc_global_lock_count_().store(0);
    PPCContext ctx{};
    ctx.fpscr.loadFromHost();
    bool skip = false;
    for (uint32_t i = 0; i < nops; i++) {
      const Op& o = ops[i];
      switch (o.kind) {
        case 1: R(ctx, o.reg)->u64 = o.v; break;
        case 2: case 3: F(ctx, o.reg)->u64 = o.v; break;
        case 4: V(ctx, o.reg)->u32[o.lane] = uint32_t(o.v); break;
        case 5:
          if (in_window(o.v >> 8)) base[o.v >> 8] = uint8_t(o.v);
          else skip = true;
          break;
        case 6: ctx.xer.so = (o.v >> 31) & 1; ctx.xer.ov = (o.v >> 30) & 1; ctx.xer.ca = (o.v >> 29) & 1; break;
        case 7:
          ctx.cr0.set_raw((o.v >> 28) & 0xF); ctx.cr1.set_raw((o.v >> 24) & 0xF);
          ctx.cr2.set_raw((o.v >> 20) & 0xF); ctx.cr3.set_raw((o.v >> 16) & 0xF);
          ctx.cr4.set_raw((o.v >> 12) & 0xF); ctx.cr5.set_raw((o.v >> 8) & 0xF);
          ctx.cr6.set_raw((o.v >> 4) & 0xF); ctx.cr7.set_raw(o.v & 0xF);
          break;
      }
    }
    ++c.run;
    bool bad = false;
    std::string why;
    if (skip) {
      bad = true;
      why = "memory outside the test window";
    } else {
      try {
        g_fns[fi](ctx, base);
      } catch (const std::exception& e) {
        bad = true;
        why = e.what();
      } catch (...) {
        bad = true;
        why = "exception";
      }
    }
    char line[256];
    if (!why.empty() && log)
      fprintf(log, "FAIL %s: %s\n", name.c_str(), why.c_str());
    for (uint32_t i = 0; i < nops && why.empty(); i++) {
      const Op& o = ops[i];
      uint64_t got = 0, want = o.v;
      char what[32] = {};
      switch (o.kind) {
        case 11: got = R(ctx, o.reg)->u64; snprintf(what, sizeof what, "r%d", o.reg); break;
        case 12: case 13: got = F(ctx, o.reg)->u64; snprintf(what, sizeof what, "f%d", o.reg); break;
        case 14: got = V(ctx, o.reg)->u32[o.lane]; snprintf(what, sizeof what, "v%d[%d]", o.reg, o.lane); break;
        case 15:
          got = in_window(o.v >> 8) ? base[o.v >> 8] : 0;
          want = o.v & 0xFF;
          snprintf(what, sizeof what, "mem[%llX]", (unsigned long long)(o.v >> 8));
          break;
        case 16: got = CR(ctx); snprintf(what, sizeof what, "cr"); break;
        case 17:
          got = (uint32_t(ctx.xer.so) << 31) | (uint32_t(ctx.xer.ov) << 30) | (uint32_t(ctx.xer.ca) << 29);
          snprintf(what, sizeof what, "xer");
          break;
        default: continue;
      }
      if (got != want) {
        bad = true;
        snprintf(line, sizeof line, "FAIL %s: %s = %llX, want %llX", name.c_str(), what, (unsigned long long)got,
                 (unsigned long long)want);
        if (log)
          fprintf(log, "%s\n", line);
      }
    }
    for (uint32_t i = 0; i < nops; i++)
      if ((ops[i].kind == 5 || ops[i].kind == 15) && in_window(ops[i].v >> 8))
        base[ops[i].v >> 8] = 0;
    if (bad) {
      const auto k = known.find(name);
      if (k != known.end()) {
        ++c.known;
        if (log)
          fprintf(log, "  (known: %s)\n", k->second.c_str());
      } else {
        ++c.failed;
        if (shown++ < show)
          printf("FAIL %s%s%s\n", name.c_str(), why.empty() ? "" : ": ", why.c_str());
      }
    }
    if ((c.run & 0x3FFF) == 0)
      progress(c.run);
  }
  reset_fp();
  return c;
}

// The last lines, on stdout and in the log.
inline void Report(const Counts& c, FILE* log) {
  printf("\n%d tests run: %d passed, %d failed, %d known (their expectation is not the hardware's)\n", c.run,
         c.run - c.failed - c.known, c.failed, c.known);
  if (log)
    fprintf(log, "\n%d tests run: %d passed, %d failed, %d known\n", c.run, c.run - c.failed - c.known, c.failed,
            c.known);
}
}  // namespace ppctests
