#!/usr/bin/env python3
"""Port 1429: UploadRing's one allocation (render/upload_ring.cpp, NextChunk and AllocateWithRoom) is compiled from the source and
driven against the two loops it replaced: an empty ring, a full chunk, sizes of nothing, of a whole chunk and larger, room beyond the
size, chunks that cannot be made, chunks left from an earlier frame.
  python tools/tests/upload_ring_allocate_test.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
src = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/render/upload_ring.cpp'), encoding='utf-8').read()
hdr = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/render/upload_ring.h'), encoding='utf-8').read()
parts = [re.search(p, src, re.S) for p in (r'\n[^\n]*bool UploadRing::NextChunk\(.*?\n}\n',
                                           r'\nUploadAllocation UploadRing::AllocateWithRoom\(.*?\n}\n')]
one = re.search(r'\n  (UploadAllocation Allocate\([^\n]*\})', hdr)
if not all(parts) or not one:
    sys.exit('upload_ring_allocate_test: FAIL: the functions are not found in the source')

CPP = r'''
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <memory>
#include <random>
#include <vector>
namespace plume {
struct RenderBuffer { int id; };
struct RenderDescriptorSet { int id; };
struct RenderBufferReference {
  const RenderBuffer *ref = nullptr; uint64_t offset = 0;
  RenderBufferReference() = default;
  RenderBufferReference(const RenderBuffer *r, uint64_t o) : ref(r), offset(o) {}
  bool operator==(const RenderBufferReference &) const = default;
};
}
struct UploadAllocation {
  plume::RenderBufferReference ref;
  uint8_t *cpu = nullptr;
  uint64_t gpu_address = 0;
  uint32_t size = 0;
  uint64_t chunk_size = 0;
  plume::RenderDescriptorSet *float_constants_set = nullptr, *shared_constants_set = nullptr;
  bool operator==(const UploadAllocation &) const = default;
};
constexpr uint64_t kChunkGuard = 4096;
static uint64_t steady_off = 0;  // port 1602: a new chunk is said to the draws (render/draw_epochs.h)
static void SteadyOffLocked() { ++steady_off; }
struct UploadRing {
  struct Chunk {
    std::unique_ptr<plume::RenderBuffer> buffer;
    uint8_t *mapped = nullptr;
    uint64_t size = 0, address = 0;
    std::unique_ptr<plume::RenderDescriptorSet> float_constants_set, shared_constants_set;
    uint64_t written = 0, published = 0;
  };
  std::vector<Chunk> chunks_;
  size_t current_ = 0;
  uint64_t offset_ = 0;
  static constexpr uint64_t kChunkSize = 65536;
  int fail = 0;  // the chunks that cannot be made from now on
  bool AddChunk(uint64_t min_size) {
    if (fail > 0) { --fail; return false; }
    Chunk c;
    const uint64_t n = chunks_.size() + 1;
    c.size = std::max(kChunkSize, min_size);
    c.mapped = reinterpret_cast<uint8_t *>(n << 32);
    c.address = n == 3 ? 0 : n << 40;  // (one without an address)
    chunks_.push_back(std::move(c));
    return true;
  }
  bool NextChunk(uint64_t room);
  @ONE@
  UploadAllocation AllocateWithRoom(uint64_t size, uint64_t room, uint64_t alignment = 256);
  // As they were: two loops, the second with 'room'.
  UploadAllocation Before(uint64_t size, uint64_t room, uint64_t alignment, bool with_room) {
    UploadAllocation out;
    if (size == 0 || chunks_.empty())
      return out;
    if (with_room)
      room = std::max(room, size);
    else
      room = size;
    alignment = std::max<uint64_t>(alignment, 16);
    for (;;) {
      Chunk &chunk = chunks_[current_];
      const uint64_t aligned = (offset_ + alignment - 1) & ~(alignment - 1);
      if (aligned + room <= chunk.size) {
        out.ref = plume::RenderBufferReference(chunk.buffer.get(), aligned);
        out.cpu = chunk.mapped + aligned;
        out.gpu_address = chunk.address ? chunk.address + aligned : 0;
        out.size = static_cast<uint32_t>(size);
        out.chunk_size = chunk.size;
        out.float_constants_set = chunk.float_constants_set.get();
        out.shared_constants_set = chunk.shared_constants_set.get();
        offset_ = aligned + size;
        chunk.written = offset_;
        return out;
      }
      if (current_ + 1 >= chunks_.size() && !AddChunk(room + kChunkGuard))
        return out;
      ++current_;
      offset_ = kChunkGuard;
    }
  }
};
@CODE@
static bool Same(const UploadRing &a, const UploadRing &b) {
  if (a.current_ != b.current_ || a.offset_ != b.offset_ || a.chunks_.size() != b.chunks_.size() || a.fail != b.fail)
    return false;
  for (size_t i = 0; i < a.chunks_.size(); ++i)
    if (a.chunks_[i].written != b.chunks_[i].written || a.chunks_[i].size != b.chunks_[i].size)
      return false;
  return true;
}
int main() {
  std::mt19937 rng(1429);
  auto pick = [&](uint32_t n) { return uint32_t(rng() % n); };
  uint64_t calls = 0, moved = 0, refused = 0, exact = 0;
  for (int run = 0; run < 4000; ++run) {
    UploadRing a, b;
    const int chunks = pick(4);  // 0: a ring with nothing
    for (int i = 0; i < chunks; ++i)
      a.AddChunk(0), b.AddChunk(0);
    a.offset_ = b.offset_ = kChunkGuard;
    for (int k = 0; k < 60; ++k) {
      if (!pick(12))
        a.fail = b.fail = pick(3);
      if (!pick(25))  // the frame's end
        a.current_ = b.current_ = 0, a.offset_ = b.offset_ = kChunkGuard;
      static const uint64_t kSizes[] = {0, 1, 16, 64, 256, 4096, 20000, 61440, 65536, 65537, 200000};
      const uint64_t alignment = 1ull << pick(13);
      uint64_t size = pick(3) ? kSizes[pick(11)] : pick(30000);
      if (!pick(6) && !b.chunks_.empty()) {  // what is left, to the byte
        const uint64_t al = std::max<uint64_t>(alignment, 16), at = (b.offset_ + al - 1) & ~(al - 1);
        if (at < b.chunks_[b.current_].size)
          size = b.chunks_[b.current_].size - at + pick(2), ++exact;
      }
      const bool with_room = pick(2);
      const uint64_t room = pick(70000);
      const size_t before = b.current_;
      const uint64_t said = steady_off;
      const UploadAllocation x = with_room ? a.AllocateWithRoom(size, room, alignment) : a.Allocate(size, alignment);
      const UploadAllocation y = b.Before(size, room, alignment, with_room);
      ++calls, moved += b.current_ != before, refused += size && !y.cpu;
      if (!(x == y) || !Same(a, b)) {
        std::printf("run %d call %d: size %llu room %llu alignment %llu differ\n", run, k, (unsigned long long)size,
                    (unsigned long long)room, (unsigned long long)alignment);
        return 1;
      }
      if ((a.current_ != before) != (steady_off != said)) {
        std::printf("run %d call %d: another chunk and nothing said, or the other way round\n", run, k);
        return 1;
      }
    }
  }
  std::printf("%llu calls, %llu to another chunk, %llu refused, %llu to the last byte\n", (unsigned long long)calls,
              (unsigned long long)moved, (unsigned long long)refused, (unsigned long long)exact);
  return moved && refused && exact ? 0 : 1;
}
'''
msys = 'C:/devkitPro/msys2/clang64/bin'
if os.path.isdir(msys):
    os.environ['PATH'] = msys + os.pathsep + os.environ['PATH']
cxx = shutil.which('clang++') or shutil.which('g++')
if not cxx:
    print('upload_ring_allocate_test: no C++ compiler: not run')
    sys.exit(0)
tmp = tempfile.mkdtemp(prefix='upload_ring_')
try:
    cpp, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
    open(cpp, 'w').write(CPP.replace('@ONE@', one.group(1)).replace('@CODE@', ''.join(p.group(0) for p in parts)))
    subprocess.run([cxx, '-std=c++20', '-O1'] + (['-static'] if os.name == 'nt' else []) + [cpp, '-o', exe], check=True)
    r = subprocess.run([exe], stdout=subprocess.PIPE, text=True)
    print('upload_ring_allocate_test: %s: %s' % ('FAIL' if r.returncode else 'ok', r.stdout.strip()))
    sys.exit(1 if r.returncode else 0)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
