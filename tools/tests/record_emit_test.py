"""The record stream's cursor (gpu/banjo_renut_record.h EmitBegin / EmitEnd, ports 1414 and 1655) against a plain one: random
commands of every size, some ended by nobody (the verify command) or by the raw push's own test, through both, with several hand-over sizes;
the chunks must hold the same bytes, each starting with the way to its first command that names an object, each of those with the way
to the next, and end behind the same commands. The recorder's Publish is the program's own text.
Needs a host C++ compiler (CXX, or clang++/g++); skipped without.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, '..', '..', 'app', 'src')
SOURCE = os.path.join(APP, 'renut_engine', 'gpu', 'banjo_renut_record.cpp')

TEST = r'''
#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>
#include <utility>
#include <vector>
#include "renut_engine/gpu/banjo_renut_record.h"
#include "renut_engine/gpu/stage_queue.h"
namespace renut::gpu::render_thread { bool RenderWakeOnce() { return true; } }
using namespace banjo::renut_gpu::record;
constexpr size_t kChunkBytes = 256u << 10, kPublishBytes = 64u << 10;
static_assert(kEmitRoom < kChunkBytes - kPublishBytes);
struct Header { uint16_t op, way; uint32_t size; };
constexpr uint32_t kPublishCommands = 384;
constexpr size_t kCommandBytes = 32;
constexpr size_t PublishBytes(uint32_t commands) { return std::min(size_t(commands) * kCommandBytes, kPublishBytes); }
constexpr size_t kChunkStart = sizeof(Header);
namespace renut::gpu::render_thread { struct WaitScope { explicit WaitScope(const char *) {} }; }
@STATE@
struct Recorder {
  plume::RenderCommandList *real = nullptr;
@PUBLISH@
} g_recorder;
@ROOM@
std::vector<std::string> g_new, g_old;  // the chunks as handed over
void Take() {
  while (const Chunk *c = g_queue.Next()) {  // (port 1650: stage_queue.h, as the stage takes them)
    g_new.emplace_back(reinterpret_cast<char *>(c->bytes), c->used);
    g_queue.NextPlayed(false);
  }
}
namespace banjo::renut_gpu::record {
EmitCursor g_emit;
}
// The plain one.
struct Old {
  std::vector<uint8_t> chunk = std::vector<uint8_t>(kChunkBytes);
  uint8_t *wp = chunk.data() + 8, *end = chunk.data() + kChunkBytes;
  uint32_t commands = 0;
  size_t publish_bytes = 0;
  bool due = false;
  uint64_t handed = 0;
  std::vector<size_t> named{0};
  void Publish(bool full) {
    const size_t used = size_t(wp - chunk.data());
    if (used > 8 && (full || used >= publish_bytes)) {
      for (size_t i = 0; i < named.size(); ++i) {
        Header h;
        std::memcpy(&h, chunk.data() + named[i], 8);
        if (!i) h = {0, 0, 8};
        h.way = i + 1 < named.size() ? uint16_t((named[i + 1] - named[i]) / 8) : 0;
        std::memcpy(chunk.data() + named[i], &h, 8);
      }
      g_old.emplace_back(reinterpret_cast<char *>(chunk.data()), used);
      handed += commands;
      commands = 0;
      named = {0};
      wp = chunk.data() + 8;
    }
    due = false;
  }
  void Named(const uint8_t *payload) { named.push_back(size_t(payload - 8 - chunk.data())); }
  uint8_t *Emit(uint16_t op, size_t payload) {
    const size_t size = 8 + ((payload + 7) & ~size_t(7));
    if (size_t(end - wp) < size)
      Publish(true);
    uint8_t *const p = wp;
    wp = p + size;
    ++commands;
    due = size_t(wp - chunk.data()) >= publish_bytes;
    const uint64_t head = uint64_t(op) | uint64_t(uint32_t(size)) << 32;
    std::memcpy(p, &head, 8);
    return p + 8;
  }
  void Done() {
    if (due)
      Publish(false);
  }
};
int main() {
  std::mt19937 r(1414);
  uint64_t total = 0;
  for (int round = 0; round < 60; ++round) {
    Old old;
    const uint32_t batch = round % 4 == 0 ? 384 : round % 4 == 1 ? 1024 : round % 4 == 2 ? 64 : 16384;
    g_emit = {};
    g_recorder.cur_ = nullptr;
    g_stream_bytes.Take();
    g_new.clear();
    g_old.clear();
    old.publish_bytes = std::min(batch * 32u, 65536u);
    g_recorder.Start(batch);
    const int commands = 20000;
    for (int i = 0; i < commands; ++i) {
      const uint32_t kind = r() % 1000;
      size_t payload = kind < 900 ? r() % 120 : kind < 990 ? r() % 1100 : kind < 998 ? r() % 40000 : r() % (kChunkBytes - 8);
      const bool unended = r() % 50 == 0, named = r() % 5 == 0;
      if (unended)
        payload %= 40;
      payload &= ~size_t(3);
      const uint8_t fill = uint8_t(r());
      const Emitted e = EmitBegin(uint16_t(i), payload);
      uint8_t *const q = old.Emit(uint16_t(i), payload);
      const size_t padded = (payload + 7) & ~size_t(7);
      std::memset(e.at, fill, padded);
      std::memset(q, fill, padded);
      if (named) {
        EmitNamed(e);
        old.Named(q);
      }
      if (unended)
        continue;  // (ended by nobody: the verify command)
      if (r() % 4 == 0)
        PushUniformRawEndForTest();
      else
        EmitEnd(e);
      old.Done();
      if (r() % 500 == 0) {
        g_recorder.HandNow();
        old.Publish(true);
      }
      Take();
    }
    g_recorder.HandNow();
    old.Publish(true);
    Take();
    const uint64_t counted = g_stream_bytes.Take();
    uint64_t bytes = 0;
    for (const std::string &c : g_old)
      bytes += c.size();
    if (g_new != g_old || counted != bytes || old.handed != uint64_t(commands)) {
      std::printf("FAIL: round %d (batch %u): %zu chunks against %zu, %llu bytes against %llu\n", round, batch, g_new.size(), g_old.size(),
                  (unsigned long long)counted, (unsigned long long)bytes);
      return 1;
    }
    total += g_new.size();
  }
  std::printf("PASS: 1200000 commands in %llu chunks, the same bytes behind the same commands\n", (unsigned long long)total);
  return 0;
}
'''


def part(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe', r'C:\Program Files\LLVM\bin\clang++.exe') if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    text = open(SOURCE, encoding='utf-8').read().replace('\r\n', '\n')
    header = open(SOURCE[:-3] + 'h', encoding='utf-8').read().replace('\r\n', '\n')
    publish = part(text, '  [[gnu::noinline]] void Publish(bool full) {', '  void Drain() {') + part(text, '  void HandNow() {', '\nprivate:') + \
        part(text, '  uint8_t *cur_ = nullptr;', '  void PutPtr(')
    state = part(text, 'struct Chunk {', '// pgr4-nx (2026-12-08, renut_proxy_op_census')
    room = 'namespace banjo::renut_gpu::record {\n' + part(text, 'void EmitRoomFor(size_t size) {', 'namespace {\n') + '}\n'
    raw_end = part(header, '[[gnu::always_inline]] inline void PushUniformRawEnd() {', '// Port 1653').replace('PushUniformRawEnd', 'PushUniformRawEndForTest')
    source = TEST.replace('@STATE@', state).replace('@PUBLISH@', publish).replace('@ROOM@', room + raw_end)
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(src, 'w', encoding='utf-8').write(source)
        extra = ['-static'] if os.name == 'nt' else ['-pthread']
        r = subprocess.run([cxx, '-std=c++20', '-O2', '-Wall', '-Wno-unused', '-I', APP,
                            '-o', exe, src, *extra], capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[:4000])
            print('FAIL: does not build')
            return 1
        p = subprocess.run([exe], capture_output=True, text=True, timeout=120)
        print(p.stdout.strip() or 'exit %d' % p.returncode)
        return p.returncode


if __name__ == '__main__':
    sys.exit(main())
