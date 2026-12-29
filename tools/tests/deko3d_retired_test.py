#!/usr/bin/env python3
"""Port 1457: plume's memory given back once the GPU has passed it (plume_deko3d.cpp: noteSubmission, collectRetired and their parts),
the functions themselves compiled against a stand-in GPU that finishes submissions in order, late by a random number of them, and now and then
one that is late by more than the ring holds. After every submission what was freed, in which order, and what the image pool holds
is what the rule says: everything retired up to the newest finished submission, nothing after it.
  python tools/tests/deko3d_retired_test.py [another tree]"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
text = open(os.path.join(ROOT, 'app', 'thirdparty', 'plume', 'plume_deko3d.cpp'), encoding='utf-8').read().replace('\r\n', '\n')


def function(name):
    m = re.search(r'\n    (?:\[\[[^\n]*?\]\] )?\w+ Deko3DDevice::%s\([^\n]*\) \{\n.*?\n    \}\n' % name, text, re.S)
    return m.group(0).replace('[[gnu::noinline, gnu::cold]] ', '').replace('[[gnu::noinline]] ', '') if m else ''


code = ''.join(function(n) for n in ('trimPoolLocked', 'noteStall', 'noteSubmission', 'freeRetired', 'passPending', 'collectRetired'))
assert 'dkQueueSignalFence' in code and 'poolPending' in code

SOURCE = r'''
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <functional>
#include <mutex>
#include <random>
#include <vector>
struct DkFence { uint64_t at = 0; };
using DkQueue = int *; using DkMemBlock = struct Block *;
enum DkResult { DkResult_Success, DkResult_Timeout };
static uint64_t g_sent = 0, g_finished = 0, g_waits = 0, g_stalls = 0;
static std::vector<uint64_t> g_freed;  // what went, in order
static std::atomic<uint32_t> g_imagePoolMb{0};
static bool g_short = false;
static bool heapRoomShort() { return g_short; }
static bool dkQueueIsInErrorState(DkQueue) { return false; }
static void dkQueueSignalFence(DkQueue, DkFence *f, bool) { f->at = ++g_sent; }
static DkResult dkFenceWait(DkFence *f, int64_t ns) {
  ++g_waits;
  if (f->at > g_finished && ns) { ++g_stalls; g_finished = f->at; return DkResult_Timeout; }  // (late: finished at the second question)
  return f->at <= g_finished ? DkResult_Success : DkResult_Timeout;
}
static void logf(const char *, ...) {}
struct Deko3DImageAlloc { int32_t chunk = -1; uint32_t offset = 0, size = 0; };
struct Deko3DDevice {
  struct Chunk { bool dedicated = false; DkMemBlock block = nullptr; uint32_t size = 0; std::vector<std::pair<uint32_t, uint32_t>> freeList; };
  struct Retired { uint64_t serial; Deko3DImageAlloc image; DkMemBlock block; };
  struct PooledImage { uint64_t key[3]; uint64_t serial; Deko3DImageAlloc alloc; int image; bool compressed; };
  DkQueue queue = nullptr;
  std::mutex retireMutex, heapMutex;
  std::vector<Chunk> chunks{1};
  std::vector<Retired> retired;
  std::vector<PooledImage> poolPending, poolReady;
  std::atomic<size_t> poolReadyCount{0};
  std::atomic<bool> anythingRetired{false};  // port 1666: set by whoever retires (retire, retirePooled), as below
  uint64_t poolReadyBytes = 0;
  std::atomic<uint64_t> submitSerial{1}, completedSerial{0};
  static constexpr uint32_t SerialFences = 16;
  DkFence serialFences[SerialFences]{};
  uint64_t serialFenceValue[SerialFences] = {};
  void freeRetired(Retired &r); void passPending(uint64_t done); void noteStall(uint32_t waits, uint64_t older, uint64_t serial);
  void trimPoolLocked(uint64_t max_bytes); void noteSubmission(const DkFence *signalled = nullptr); void collectRetired();
  void destroyBlock(DkMemBlock b) { g_freed.push_back(uint64_t(b)); }
  void cacheTargetBlockLocked(DkMemBlock, uint32_t) {}
  uint64_t releaseEmptyChunksLocked() { g_freed.push_back(~0ull); return 0; }
};
static void chunkFree(Deko3DDevice::Chunk &, uint32_t offset, uint32_t size) { g_freed.push_back(uint64_t(offset) << 32 | size); }
''' + code + r'''
struct Item { uint64_t serial, what; uint32_t bytes; };
int main() {
  uint64_t steps = 0, freed = 0;
  for (uint32_t seed = 1; seed <= 300; seed++) {
    std::mt19937 rng(seed);
    const auto r = [&](uint32_t n) { return uint32_t(rng() % n); };
    g_sent = g_finished = 0; g_freed.clear();
    Deko3DDevice d;
    std::vector<Item> gone, pending, ready;  // the rule's
    uint64_t readyBytes = 0; uint32_t id = 0;
    const uint32_t late = 1 + r(20);
    g_imagePoolMb = r(3);
    for (int step = 0; step < 400; step++, steps++) {
      for (uint32_t n = r(4) ? 0 : r(5); n; n--) {
        const uint64_t serial = d.submitSerial.load();
        ++id;
        d.anythingRetired = true;
        switch (r(3)) {
          case 0: d.retired.push_back({serial, {}, DkMemBlock(uint64_t(id))}); gone.push_back({serial, id, 0}); break;
          case 1: { const Deko3DImageAlloc a{0, id, 4096u << r(9)}; d.retired.push_back({serial, a, nullptr}); gone.push_back({serial, uint64_t(id) << 32 | a.size, 0}); break; }
          default: { const Deko3DImageAlloc a{0, id, 4096u << r(9)}; d.poolPending.push_back({{1, 2, 3}, serial, a, 0, false}); pending.push_back({serial, uint64_t(id) << 32 | a.size, a.size}); }
        }
      }
      g_short = r(40) == 0;
      const uint64_t before = g_freed.size();
      if (r(2)) { DkFence own; dkQueueSignalFence(nullptr, &own, false); d.noteSubmission(&own); }  // port 1666: the submission's own fence
      else d.noteSubmission();
      if (g_sent > late + r(3)) g_finished = std::max(g_finished, g_sent - late - (r(8) ? 0 : r(6)));
      if (!r(50)) g_finished = g_sent;  // all of it
      g_finished = std::min(g_finished, g_sent);
      d.collectRetired();
      // The rule. A fence's number is its submission's serial here.
      const uint64_t done = g_finished;
      std::vector<uint64_t> want;
      const bool any = !gone.empty() || !pending.empty() || !ready.empty();
      const bool asked = !gone.empty() || !pending.empty();  // (port 1666: no fence is asked while images only stand ready)
      for (size_t i = 0; i < pending.size();) {
        if (pending[i].serial <= done) { ready.push_back(pending[i]); readyBytes += pending[i].bytes; pending.erase(pending.begin() + i); } else i++;
      }
      const uint64_t cap = g_short ? 0 : uint64_t(g_imagePoolMb.load()) << 20;
      while (!ready.empty() && readyBytes > cap) { gone.push_back({0, ready[0].what, 0}); readyBytes -= ready[0].bytes; ready.erase(ready.begin()); }
      const size_t had = gone.size();
      for (size_t i = 0; i < gone.size();) { if (gone[i].serial <= done) { want.push_back(gone[i].what); gone.erase(gone.begin() + i); } else i++; }
      if (any && had != gone.size() && g_short) want.push_back(~0ull);
      freed += want.size();
      if (!std::equal(want.begin(), want.end(), g_freed.begin() + before, g_freed.end()) || d.retired.size() != gone.size() || d.poolPending.size() != pending.size() ||
          d.poolReady.size() != ready.size() || d.poolReadyBytes != readyBytes || d.poolReadyCount.load() != ready.size() ||
          (asked && d.completedSerial.load() != std::max<uint64_t>(done, d.completedSerial.load()))) {
        printf("deko3d_retired_test: WRONG: seed %u step %d\n", seed, step); return 1;
      }
    }
  }
  printf("deko3d_retired_test: ok (%llu submissions, %llu given back, %llu fences asked, %llu waited for)\n", (unsigned long long)steps, (unsigned long long)freed,
         (unsigned long long)g_waits, (unsigned long long)g_stalls);
}
'''
with tempfile.TemporaryDirectory() as t:
    src, exe = os.path.join(t, 'a.cpp'), os.path.join(t, 'a.exe')
    open(src, 'w', encoding='utf-8').write(SOURCE)
    env = dict(os.environ, PATH=os.path.dirname(CLANG) + os.pathsep + os.environ.get('PATH', ''))
    subprocess.run([CLANG, '-std=c++23', '-O1', '-w', '-static', src, '-o', exe], check=True, env=env)
    sys.exit(subprocess.run([exe], env=env).returncode)
