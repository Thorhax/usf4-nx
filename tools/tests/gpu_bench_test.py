#!/usr/bin/env python3
"""Port 2012: "base" and "set:NAME=VALUE" phases of renut_diag_bench_cycle, and tools/gpu_bench.py, the table of such a run.
The phases: banjo_renut_tuning.cpp's own text compiled with a stand-in for the settings, whose change takes the lock the report holds.
    python tools/tests/gpu_bench_test.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gpu_bench as gb  # noqa: E402

CXX = os.path.join(os.environ.get('LLVM_BIN', r'C:\devkitPro\msys2\clang64\bin'), 'clang++.exe')
bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print('ok  ' if ok else 'FAIL', what)


# --- the table ---
def report(phase, ms, frames=100, **kinds):
    return [f'[12:00:00.000] [info] GPU profile: {ms:.3f} ms per frame over {frames} frames [cycle {phase}]'] + \
        [f'  {v:7.3f} ms  {k.replace("_", " ")}  (3.0 draws a frame)  [0.100 M pixels shaded; zcull 1 2]' for k, v in kinds.items()] + ['[12:00:00.001] [info] else']


def run(*phases):
    lines = []
    for phase, ms, kinds in phases:
        lines += report(phase, 99.0, **kinds) + report(phase, ms - 0.02, **kinds) + report(phase, ms + 0.02, **kinds)
    return gb.compare(gb.read(l + '\n' for l in lines))


res = run(('base', 10.0, {'the_sky': 2.0}), ('set:a=0', 9.0, {'the_sky': 1.0}), ('base', 10.1, {'the_sky': 2.1}), ('set:b=1', 10.08, {}), ('base', 10.0, {}))
base, ms, noise, words = gb.verdict(res['set:a=0'])
check(abs(base - 10.05) < 1e-6 and abs(ms - 9.0) < 1e-6 and abs(noise - 0.1) < 1e-6 and words == 'faster', "a phase against the bases on both sides, its first report dropped")
check(abs(res['set:a=0'][0][3]['the sky'] + 1.05) < 1e-6, 'the kind of work that changed')
check(gb.verdict(res['set:b=1'])[3] == 'no real difference', 'a difference within the noise')
check(gb.verdict(run(('base', 10, {}), ('set:a=0', 11, {}), ('base', 10, {}))['set:a=0'])[3] == 'SLOWER', 'slower')
check(gb.verdict(run(('base', 10, {}), ('set:a=0', 11, {}), ('base', 14, {}))['set:a=0'])[3].startswith('the scene moved'), 'a scene that moved')
check('cannot tell' in gb.verdict(run(('base', 10, {}), ('set:a=0', 9, {}))['set:a=0'])[3], 'a run that ended early')
cut = [l + '\n' for l in report('base', 9) + report('base', 10) + report('set:a=0', 5) + report('base', 9) + report('base', 10)]
check(not gb.compare(gb.read(cut)), 'a phase of one report gives nothing')

# --- the phases ---
text = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/banjo_renut_tuning.cpp'), encoding='utf-8').read()
at = text.index('constexpr std::string_view kBenchKeys[8]')
body = text[at:text.index('int32_t AaModeAsked()', at)].replace('}  // namespace\n', '', 1)
PROGRAM = r"""
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <mutex>
#include <string>
#include <string_view>
#include <thread>
#include <vector>
std::mutex renderer;                      // held while a report is written
std::map<std::string, std::string> values{{"a", "1"}, {"b", "x"}, {"start", "0"}};
std::vector<std::string> sets; std::mutex at_sets; int warned = 0;
namespace rex::cvar {
enum class Lifecycle { kInitOnly, kHotReload, kRequiresRestart };
struct FlagEntry { Lifecycle lifecycle; };
const FlagEntry* GetFlagInfo(std::string_view n) {
  static FlagEntry hot{Lifecycle::kHotReload}, start{Lifecycle::kInitOnly};
  return !values.count(std::string(n)) ? nullptr : n == "start" ? &start : &hot;
}
std::string GetFlagByName(std::string_view n) { std::lock_guard l(at_sets); return values[std::string(n)]; }
bool SetFlagByName(std::string_view n, std::string_view v) {
  std::lock_guard r(renderer);
  std::lock_guard l(at_sets); values[std::string(n)] = v; sets.push_back(std::string(n) + "=" + std::string(v)); return true;
}
}
#define REXLOG_WARN(...) (++warned)
#define REXCVAR_GET(x) x
std::string renut_diag_bench_cycle = "base,set:a=0,set:a=2,set:b=y,base,aa:taa,set:none=1,set:start=1,set:,nothing";
int renut_diag_bench_cycle_reports = 2;
enum { kAaOff, kAaSmaa, kAaFxaa, kAaTaa, kAaCmaa2 };
bool SameWord(std::string_view a, std::string_view b) { return a.size() == b.size() && std::equal(a.begin(), a.end(), b.begin(), [](char x, char y) { return (x | 32) == (y | 32); }); }
std::atomic<int32_t> g_bench_aa{-1};
@BODY@
int main() {
  int bad = 0;
  const auto check = [&](bool ok, const char* what) { std::printf("%s %s\n", ok ? "ok  " : "FAIL", what); bad += !ok; };
  const char* phases[] = {"base", "set:a=0", "set:a=2", "set:b=y", "base", "aa:taa"};
  check(BenchPhases().size() == 6 && warned == 3, "the phases; a setting read at the start only, or unknown, is said and left out");
  bool names = true, right = true;
  for (int round = 0; round < 3; ++round)
    for (int i = 0; i < 12; ++i) {  // a report belongs to the phase before it is told
      names &= BenchCyclePhase() == phases[((round * 12 + i) / 2) % 6];
      { std::lock_guard held(renderer); BenchCycleOnReport(); std::this_thread::sleep_for(std::chrono::milliseconds(1)); }
      std::this_thread::sleep_for(std::chrono::milliseconds(15));
      const int p = ((round * 12 + i + 1) / 2) % 6;
      const std::string a = p == 1 ? "0" : p == 2 ? "2" : "1", b = p == 3 ? "y" : "x";
      right &= rex::cvar::GetFlagByName("a") == a && rex::cvar::GetFlagByName("b") == b && g_bench_aa.load() == (p == 5 ? int(kAaTaa) : -1);
    }
  check(right, "each phase's setting while it holds, the setting's own value after it");
  check(names, "the phase a report names");
  sets.clear();
  {
    std::lock_guard held(renderer);  // nothing can be set meanwhile: the threads wait, and the order stays
    for (int i = 0; i < 200; ++i) { SetBenchPhase(BenchPhase{8, 0, "", "a", std::to_string(i)}); }
    SetBenchPhase(BenchPhase{9, 0, ""});
  }
  for (int i = 0; i < 400 && rex::cvar::GetFlagByName("a") != "1"; ++i) std::this_thread::sleep_for(std::chrono::milliseconds(5));
  std::this_thread::sleep_for(std::chrono::milliseconds(20));
  bool order = sets.size() == 201 && sets.back() == "a=1";
  for (size_t i = 0; i + 1 < sets.size(); ++i) order &= sets[i] == "a=" + std::to_string(i);
  check(order, "changes in order while their threads wait");
  std::fflush(stdout);
  std::_Exit(bad ? 1 : 0);
}
"""
with tempfile.TemporaryDirectory() as t:
    src, exe = os.path.join(t, 't.cpp'), os.path.join(t, 't.exe')
    open(src, 'w', encoding='utf-8').write(PROGRAM.replace('@BODY@', body))
    r = subprocess.run([CXX, '-std=c++23', '-O1', '-w', '-static', src, '-o', exe], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr[:3000])
    r = subprocess.run([exe], capture_output=True, text=True, timeout=120)
    print(r.stdout, end='')
    check(r.returncode == 0, 'the phases')
print('gpu_bench_test:', 'FAIL' if bad else 'PASS')
sys.exit(1 if bad else 0)
