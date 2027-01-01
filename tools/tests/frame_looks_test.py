#!/usr/bin/env python3
"""Port 1699: the once-a-frame looks of the render thread and the frame limiter's numbers against the code they replace.

The functions are cut out of the sources as they are and compiled for this machine:
  - SmallNumber (render/graphics_options.cpp) against atoi, for every text of up to three characters of a set and for odd ones;
  - SameWord (banjo_renut_tuning.cpp) against the letter by letter compare with tolower, every text of four bytes near the two words;
  - LookAtHeap (backend/memory_report.cpp) with the pipelines' and the buffers' rule against the three calls a frame it replaces: the same
    looks in the same order at the same frames, with the report's interval changed on the way (seen within a second);
  - the limiter's wait (app/src/katamari_keys.cpp; a port's own *_keys.cpp): the kept frame length is the one the division gave.

    python tools/tests/frame_looks_test.py
"""
import glob, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = 'app/src/renut_engine/gpu/'


def read(p):
    return open(os.path.join(ROOT, p), encoding='utf-8').read()


def cut(text, start):
    """the function whose head contains `start`, to its closing brace at the line's start"""
    at = text.index(start)
    at = text.rindex('\n', 0, at) + 1
    return text[at:text.index('\n}\n', at) + 3]


options, tuning, report = read(GPU + 'render/graphics_options.cpp'), read(GPU + 'banjo_renut_tuning.cpp'), read(GPU + 'backend/memory_report.cpp')
pipeline, buffers, keys = read(GPU + 'render/pipeline.cpp'), read(GPU + 'guest/command_buffers.cpp'), next((t for t in (open(p, encoding='utf-8', errors='replace').read() for p in sorted(glob.glob(os.path.join(ROOT, 'app', 'src', '*_keys.cpp'))) + glob.glob(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'frameHooks.cpp'))) if 'if (fps != k.fps)' in t), '')
assert re.search(r'const int anisotropy = SmallNumber\(', options) and tuning.count('SameWord(v, "') == 2
assert 'due = now_ticks + rex::chrono::RawTicksOfMs(low ? 5000 : 20000);' in pipeline
assert 'due = now_ticks + rex::chrono::RawTicksOfMs(5000);' in buffers
assert 'if (fps != k.fps)' in keys and 'duration<double>(1.0 / fps)' in keys

SRC = r'''
#include <algorithm>
#include <cctype>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <utility>
#include <vector>
#define REX_IN_PROGRAM
static double renut_memory_report = 30.0;
#define REXCVAR_GET(x) (x)
namespace rex::chrono { constexpr uint64_t RawTicksOfMs(uint64_t ms) { return ms * 19200; } }
namespace rex::syscount { static bool on = true; static bool ReportIsWritten() { return on; } }
struct Seen { uint64_t at; int what; bool operator==(const Seen&) const = default; };
static std::vector<Seen> seen, old;
static uint64_t g_now;
static bool g_low;
static void ReportMemoryNow() { seen.push_back({g_now, 0}); }
static uint64_t ReleaseIdlePrebuiltPipelines(uint64_t now) {
  static uint64_t due = 0;
  if (now < due) return due;
  seen.push_back({g_now, 1});
  return due = now + rex::chrono::RawTicksOfMs(g_low ? 5000 : 20000);
}
static uint64_t ReleaseSpareBuffersWhenHeapShort(uint64_t now) {
  static uint64_t due = 0;
  if (now < due) return due;
  seen.push_back({g_now, 2});
  return due = now + rex::chrono::RawTicksOfMs(5000);
}
@FUNCTIONS@
static bool SameText(const std::string &a, const char *b) {  // before port 1699
  size_t i = 0;
  for (; i < a.size() && b[i]; ++i)
    if (std::tolower(static_cast<unsigned char>(a[i])) != std::tolower(static_cast<unsigned char>(b[i]))) return false;
  return i == a.size() && !b[i];
}
// The three calls a frame before port 1699, in ticks.
static void OldLooks(uint64_t now) {
  static bool started = false;
  static uint64_t last = 0, pipelines = 0, buffers = 0;
  const double interval = renut_memory_report;
  if (!(started && interval <= 0.0)) {
    if (!std::exchange(started, true)) last = now;
    if (interval > 0.0 && double(now - last) / 19200000.0 >= interval) { last = now; old.push_back({now, 0}); }
  }
  if (now >= pipelines) { pipelines = now + (g_low ? 5000 : 20000) * 19200ull; old.push_back({now, 1}); }
  if (now >= buffers) { buffers = now + 5000 * 19200ull; old.push_back({now, 2}); }
}
int main() {
  int bad = 0;
  const char set[] = "0123456789 +-xX.a\t", *odd[] = {"", "16", "4", "Off", "16x", "007", "2147483647", " 8", "8 ", "\xb2", "1\xb2"};
  std::vector<std::string> texts(odd, odd + std::size(odd));
  for (char a : set) for (char b : set) { texts.push_back({a}); texts.push_back({a, b}); for (char c : set) texts.push_back({a, b, c}); }
  for (const std::string &t : texts) if (SmallNumber(t) != std::atoi(t.c_str())) { ++bad; std::printf("number '%s'\n", t.c_str()); }
  size_t words = 0;
  for (const char *w : {"SMAA", "FXAA"})
    for (int at = 0; at < 4; ++at) for (int c = 0; c < 256; ++c) for (int caps = 0; caps < 16; ++caps) {
      std::string t = w;
      for (int i = 0; i < 4; ++i) if (caps >> i & 1) t[i] = char(std::tolower(t[i]));
      t[at] = char(c);
      ++words;
      if (SameWord(t, "SMAA") != SameText(t, "SMAA") || SameWord(t, "FXAA") != SameText(t, "FXAA")) ++bad;
    }
  for (const char *t : {"", "SMA", "SMAAA", "Off", "smaa ", "fxaa"})
    if (SameWord(t, "SMAA") != SameText(t, "SMAA") || SameWord(t, "FXAA") != SameText(t, "FXAA")) ++bad;
  // 25 minutes of frames at 60, some long; memory low for a while; the report off and on again.
  uint64_t frames = 0;
  srand(5);
  for (uint64_t now = 19200000ull * 777; now < 19200000ull * (777 + 1500); now += 320000 + (rand() % 400 ? rand() % 3000 : 9000000)) {
    ++frames;
    g_now = now;
    const uint64_t s = now / 19200000ull - 777;
    g_low = s > 300 && s < 500;
    renut_memory_report = s < 600 ? 30.0 : s < 700 ? 0.0 : s < 900 ? 7.5 : 30.0;
    OldLooks(now);
    if (now >= g_heap_looks_due) LookAtHeap(now);
  }
  // The same looks at the same frames; the report's alone may come up to a second later after its interval was changed.
  size_t k = 0, late = 0;
  const auto of = [](const std::vector<Seen> &v, int what) { std::vector<uint64_t> r; for (const Seen &x : v) if (x.what == what) r.push_back(x.at); return r; };
  for (int what : {1, 2}) if (of(seen, what) != of(old, what) || of(old, what).size() < 60) { ++bad; std::printf("looks %d differ\n", what); }
  const auto a = of(seen, 0), b = of(old, 0);
  if (a.size() != b.size()) { ++bad; std::printf("%zu reports, not %zu\n", a.size(), b.size()); }
  for (; k < std::min(a.size(), b.size()); ++k) if (a[k] != b[k]) { ++late; if (a[k] < b[k] || a[k] - b[k] > 19200000ull * 3 / 2) { ++bad; std::printf("report %zu\n", k); } }
  // With no log its time passes, nothing is made.
  rex::syscount::on = false;
  const size_t before = of(seen, 0).size();
  for (uint64_t now = g_now; now < g_now + 19200000ull * 100; now += 320000) if (now >= g_heap_looks_due) LookAtHeap(now);
  if (of(seen, 0).size() != before) { ++bad; std::printf("a report with no log\n"); }
  std::printf("%zu numbers, %zu words, %llu frames: %zu looks, %zu reports (%zu a moment later)\n", texts.size(), words, (unsigned long long)frames,
              seen.size(), a.size(), late);
  std::printf("frame_looks_test: %s\n", bad ? "FAIL" : "OK");
  return bad != 0;
}
'''

functions = '\n'.join([cut(options, 'inline int SmallNumber('), cut(tuning, 'inline bool SameWord('), cut(report, 'uint64_t ReportMemoryWhenDue('),
                       cut(report, 'constinit uint64_t g_heap_looks_due') ])
cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++')
if not cxx:
    print('frame_looks_test: no C++ compiler here, skipped')
    sys.exit(0)
with tempfile.TemporaryDirectory() as tmp:
    src, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
    open(src, 'w', encoding='utf-8').write(SRC.replace('@FUNCTIONS@', functions))
    subprocess.run([cxx, '-std=c++20', '-O1', '-w', src, '-o', exe], check=True)
    sys.exit(subprocess.run([exe]).returncode)
