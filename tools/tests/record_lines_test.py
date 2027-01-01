#!/usr/bin/env python3
"""Port 1641 (renut_records_on_lines): every record and header of the renderer's starts on a cache line.

The real heap (sdk/thirdparty/o1heap/o1heap/o1heap.c with the SDK's configuration) and the program's own arithmetic (guest/record_table_rule.h; the
lines of records::Init and AllocRaw in guest/guest_records.cpp are looked for as text) run on random allocations and frees of 1 to 5,000 bytes, in blocks
of 1 to 64 MiB: with the lead every one is on a line and on the table's granules, inside the block, and none of them overlap; without it none is.

    python tools/tests/record_lines_test.py        (needs a host C++ compiler; skipped without)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CODE = r'''
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <map>
#include <random>
#include "record_table_rule.h"
extern "C" {
#include "o1heap.h"
}
using namespace renut::gpu::records;
static uint8_t *g_block;
int main() {
  static_assert(kLeastRequest + O1HEAP_ALIGNMENT > kLineBytes / 2 && O1HEAP_ALIGNMENT == (1u << kTableGranuleShift));
  std::mt19937 rng(1641);
  int bad = 0;
  uint8_t *const memory = static_cast<uint8_t *>(::operator new((size_t(64) << 20) + 65536));
  g_block = reinterpret_cast<uint8_t *>((uintptr_t(memory) + 65535) & ~uintptr_t(65535));
  for (int lined = 0; lined < 2; ++lined)
    for (const size_t mb : {1, 4, 16, 64}) {
      const size_t size = mb << 20;
      O1HeapInstance *heap = o1heapInit(g_block, size);
      if (lined) {
        const uint32_t lead = LeadToLine(uintptr_t(o1heapAllocate(heap, kLeastRequest)));
        bad += lead >= kLineBytes || lead % O1HEAP_ALIGNMENT;
        heap = o1heapInit(g_block + lead, size - lead);
      }
      if (!heap) { std::printf("no heap\n"); return 1; }
      std::map<uint8_t *, size_t> live;
      int off = 0, on = 0;
      for (int i = 0; i < 60000; ++i) {
        if (live.empty() || rng() % 100 < 60) {
          const size_t n = rng() % 10 ? 1 + rng() % 900 : 1 + rng() % 5000;
          auto *p = static_cast<uint8_t *>(o1heapAllocate(heap, std::max(n, size_t(kLeastRequest))));
          if (!p) { if (live.empty()) ++bad; else { auto it = live.begin(); o1heapFree(heap, it->first); live.erase(it); } continue; }
          uintptr_t(p) % kLineBytes ? ++off : ++on;
          const uint32_t granule = TableGranule(uint32_t(p - g_block) + 0xA0000000u, 0xA0000000u);
          bad += granule >= kTableGranules || p + n > g_block + size;
          auto next = live.lower_bound(p);
          bad += (next != live.end() && p + n > next->first) || (next != live.begin() && std::prev(next)->first + std::prev(next)->second > p);
          std::memset(p, i, n);
          live[p] = n;
        } else {
          auto it = std::next(live.begin(), rng() % std::min<size_t>(live.size(), 50));
          o1heapFree(heap, it->first);
          live.erase(it);
        }
        if (i % 4096 == 0) bad += !o1heapDoInvariantsHold(heap);
      }
      std::printf("%s, %zu MiB: %d on a line, %d not\n", lined ? "lead" : "none", mb, on, off);
      bad += lined ? off != 0 : on != 0;
    }
  std::printf(bad ? "%d BAD\n" : "ALL OK\n", bad);
  return bad != 0;
}
'''


def main():
    t = re.sub(r'\s+', ' ', open(ROOT + '/app/src/renut_engine/gpu/guest/guest_records.cpp', encoding='utf-8').read())
    for text in ('const u32 lead = LeadToLine(uintptr_t(o1heapAllocate(g_heap, kLeastRequest))); g_heap = o1heapInit(block + lead, size - lead);',
                 'o1heapAllocate(g_heap, std::max(size, size_t(kLeastRequest)))'):
        assert t.count(text) == 1, text
    cxx = next((c for c in (os.environ.get('CXX'), shutil.which('clang++'), shutil.which('g++'), 'C:/devkitPro/msys2/clang64/bin/clang++.exe')
                if c and (os.path.exists(c) or shutil.which(c))), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ.get('PATH', ''))
    heap = ROOT + '/sdk/thirdparty/o1heap/o1heap'
    with tempfile.TemporaryDirectory() as d:
        open(d + '/test.cpp', 'w', encoding='utf-8').write(CODE)
        cc = cxx.replace('clang++', 'clang').replace('g++', 'gcc')
        config = '-DO1HEAP_CONFIG_HEADER="%s/sdk/include/rex/o1heap_config.h"' % ROOT
        r = subprocess.run([cc, '-O1', '-w', config, '-c', heap + '/o1heap.c', '-o', d + '/heap.o'], capture_output=True, text=True, env=env)
        r2 = subprocess.run([cxx, '-std=c++20', '-O1', '-w', '-static', '-I', heap, '-I', ROOT + '/app/src/renut_engine/gpu/guest', d + '/test.cpp', d + '/heap.o',
                             '-o', d + '/test.exe'], capture_output=True, text=True, env=env)
        if r.returncode or r2.returncode:
            print('does not compile:\n' + (r.stderr + r2.stderr)[:3000])
            return 1
        p = subprocess.run([d + '/test.exe'], capture_output=True, text=True, timeout=120, env=env)
        print(p.stdout.strip() or 'ended with %d' % p.returncode)
        return int(p.returncode != 0)


if __name__ == '__main__':
    sys.exit(main())
