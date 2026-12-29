"""renut_ring_narrow_lines (backend/render_thread.cpp): the lines the look-ahead asks for lie inside what a narrowed capture holds (queued.cpp CaptureNarrowed's
copies), the old ones (lines 0-5) outside it, and only a narrowed image takes the new path. The program's own text against the port's own d3d.h.
    ring_narrow_lines_test.py [ROOT of the patched app/src]     (needs a host C++ compiler; skipped without)"""
import os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); BASE = os.environ.get('RENUT_BASE') or os.path.join(HERE, '..', '..'); APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BASE, 'app', 'src')
cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe', r'C:\Program Files\LLVM\bin\clang++.exe') if os.path.exists(p)), None)
if not cxx: print('SKIP: no host C++ compiler'); sys.exit(0)
t = open(os.path.join(APP, 'renut_engine/gpu/backend/render_thread.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
i = t.index('template <size_t... I>\n[[gnu::always_inline]] inline void PrefetchAt('); part = t[i:t.index("// banjo-nx (2026-10-20, from sa2-nx, banjo_renut_prefetch_next): the next item's data into the cache", i)]
src = r'''
#include <cstdint>
#include <cstdio>
#include <iterator>
#include <vector>
#include "renut_engine/gpu/d3d/d3d.h"
std::vector<const char *> asked;
#define __builtin_prefetch(p, ...) asked.push_back(reinterpret_cast<const char *>(p))
namespace renut::gpu {
inline constexpr uint32_t kNarrowedImageLines = 255;
bool on = true;
bool RingNarrowLinesOn() { return on; }
''' + part + r'''
}
using namespace renut::gpu;
int main() {
  static char image[d3d::kDeviceSnapshotSize], capture[256];
  const uint32_t c = offsetof(d3d::Device, m_Constants), vf = c + offsetof(d3d::Constants, VertexShaderF), tail = c + offsetof(d3d::Constants, VertexShaderB);
  auto held = [&](uint32_t at) {  // CaptureNarrowed's memcpys (and the float constants, by groups)
    return (at >= c && at < tail) || (at >= tail && at < d3d::kDeviceUnreadBegin) || (at >= d3d::kDeviceUnreadEnd && at < d3d::kDeviceSnapshotSize);
  };
  int bad = 0, n = 0;
  if (!PrefetchNarrowed(capture, image, 255)) ++bad, puts("a narrowed image is not taken");
  for (const char *p : asked)
    if (p >= image && p < image + sizeof(image)) { ++n; if (!held(uint32_t(p - image))) ++bad, printf("asked for +0x%X, which a narrowed copy does not hold\n", unsigned(p - image)); }
    else if (p < capture || p >= capture + 192) ++bad, puts("asked for a line outside both");
  for (uint32_t line = 0; line < 6; ++line) if (held(line * 64)) ++bad, puts("the old look-ahead's lines are held after all");
  asked.clear();
  for (uint32_t lines : {0u, 1u, 6u, 199u, 254u, 65535u}) if (PrefetchNarrowed(capture, image, lines)) ++bad, puts("a delta's length is taken for a narrowed image");
  if (PrefetchNarrowed(capture, nullptr, 255)) ++bad, puts("no image is taken");
  on = false; if (PrefetchNarrowed(capture, image, 255)) ++bad, puts("the key off is not off");
  if (!asked.empty()) ++bad, puts("something asked for in a case that is not taken");
  printf("%d lines of the image asked for, %d faults\n%s\n", n, bad, bad ? "FAIL" : "PASS");
  return bad != 0;
}
'''
with tempfile.TemporaryDirectory() as d:
    f, e = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe'); open(f, 'w', encoding='utf-8').write(src)
    r = subprocess.run([cxx, '-std=c++23', '-O1', '-w', '-I', APP, '-I', os.path.join(BASE, 'app', 'src'), '-I', os.path.join(BASE, 'sdk', 'include'), '-o', e, f] + (['-static'] if os.name == 'nt' else []), capture_output=True, text=True)
    if r.returncode: print(r.stderr[:2500]); sys.exit(1)
    p = subprocess.run([e], capture_output=True, text=True); print(p.stdout.strip()); sys.exit(p.returncode)
