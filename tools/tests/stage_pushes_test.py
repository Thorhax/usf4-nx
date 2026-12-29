#!/usr/bin/env python3
"""Port 1653 (host code round 2, 2026-12-27): a draw's constants through the command stage's stream (gpu/stage_pushes.h).

The program's own functions at both ends (the two recorded commands of banjo_renut_record.h, their play in stage_pushes.h) beside the form
before: one command a run of neighbours, its words swapped in the stream. Random groups and lines, words with exponents of all ones, both signs,
zeros. Checked: the updates are the same (address, place, bytes) with a run of more than 1 KB in the pieces plume makes; the stage's copy and
the renderer's held copy of the shared constants; the command's size is what was written; the stream is not written by its reader."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, '..', '..', 'app', 'src')
HEADER = os.path.join(APP, 'renut_engine', 'gpu', 'banjo_renut_record.h')

TEST = r'''
#include <algorithm>
#include <bit>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <vector>
#include "renut_engine/gpu/stage_pushes.h"
using namespace banjo::renut_gpu;
struct Emitted { uint8_t *at; bool due; };
alignas(64) uint8_t g_stream[16384];
size_t g_size = 0;
constexpr uint16_t kEmitOpD3PushGroups = 61, kEmitOpD3PushLines = 62;
Emitted EmitBegin(uint16_t, size_t payload) { g_size = payload; std::memset(g_stream, 0xEE, sizeof(g_stream)); return {g_stream + 8, false}; }
void EmitEnd(const Emitted &) {}
template <typename... Words> void PutWords(uint8_t *p, Words... words) { ((std::memcpy(p, &words, 4), p += 4), ...); }
@EMITS@
struct Update { uint64_t address; uint32_t at; std::vector<uint8_t> bytes; bool operator==(const Update &) const = default; };
int g_bad = 0;
void Check(bool ok, const char *what, int round) { if (!ok && ++g_bad < 10) std::printf("FAIL: %s (round %d)\n", what, round); }
uint32_t Plain(uint32_t big, bool zero) { const uint32_t w = __builtin_bswap32(big); return zero && (w & 0x7F800000u) == 0x7F800000u ? 0 : w; }
// What plume's Deko3DPushUniformSwapped makes of the bytes (tools/tests/deko3d_own_words_test.py), and SwapWords, in place and beside.
std::vector<uint8_t> Turned(const uint8_t *from, uint32_t n, bool zero, int round) {
  alignas(64) uint8_t to[1024], in_place[1024];
  Check(n && n <= 1024 && n % 16 == 0, "a piece's size", round);
  std::memcpy(in_place, from, n);
  zero ? stage_pushes::SwapWords<true>(to, from, n) : stage_pushes::SwapWords<false>(to, from, n);
  zero ? stage_pushes::SwapWords<true>(in_place, in_place, n) : stage_pushes::SwapWords<false>(in_place, in_place, n);
  for (uint32_t i = 0; i < n; i += 4) { uint32_t w, g; std::memcpy(&w, from + i, 4); std::memcpy(&g, to + i, 4); Check(g == Plain(w, zero), "a swapped word", round); }
  Check(!std::memcmp(to, in_place, n), "swapped in place", round);
  return {to, to + n};
}
int main() {
  std::mt19937 r(7);
  size_t updates = 0, long_runs = 0, before = 0, now_bytes = 0;
  for (int round = 0; round < 40000; ++round) {
    // the float constants
    alignas(64) uint8_t guest[4096];
    for (uint32_t i = 0; i < 1024; ++i) {
      uint32_t w = r();
      if (r() % 6 == 0) w |= 0x7F800000u;
      if (r() % 9 == 0) w = (r() % 2 ? 0x80000000u : 0u) | (r() % 2 ? 0x7F800000u : 0x7F000000u);
      w = __builtin_bswap32(w);
      std::memcpy(guest + i * 4, &w, 4);
    }
    uint64_t groups = 0;
    switch (r() % 4) {
    case 0: groups = uint64_t(r()) << 32 | r(); break;
    case 1: groups = (uint64_t(r()) << 32 | r()) & (uint64_t(r()) << 32 | r()) & (uint64_t(r()) << 32 | r()); break;
    case 2: groups = ~uint64_t(0) << r() % 64; if (r() % 2) groups >>= r() % 20; break;
    default: groups = uint64_t(1) << r() % 64 | uint64_t(1) << 63;
    }
    if (!groups) groups = 1;
    const bool zero = r() % 4;
    std::vector<Update> want, got;
    for (uint64_t left = groups; left;) {  // the form before
      const uint32_t first = std::countl_zero(left), count = std::countl_one(left << first);
      left &= first + count >= 64 ? 0 : (~uint64_t(0) >> (first + count));
      for (uint32_t done = 0; done < count * 64; done += 1024) {
        const uint32_t n = std::min(1024u, count * 64 - done);
        Update u{0x5000, first * 64 + done, std::vector<uint8_t>(n)};
        for (uint32_t i = 0; i < n; i += 4) { uint32_t w; std::memcpy(&w, guest + u.at + i, 4); w = Plain(w, zero); std::memcpy(&u.bytes[i], &w, 4); }
        want.push_back(std::move(u));
        long_runs += done == 1024;
      }
      before += 32 + count * 64;
    }
    detail::PushGroups(0x5000, groups, std::popcount(groups), zero, [&](uint32_t g, uint8_t *to) { std::memcpy(to, guest + g * 64, 64); });
    Check(g_size == 16 + 64u * std::popcount(groups) && g_stream[8 + g_size] == 0xEE && g_stream[9 + g_size] == 0xEE, "the groups' size", round);
    now_bytes += 8 + g_size;
    std::vector<uint8_t> stream(g_stream, g_stream + 8 + g_size);
    stage_pushes::PlayGroups(*reinterpret_cast<const stage_pushes::GroupsHead *>(g_stream + 8), g_stream + 24,
                             [&](uint64_t a, uint32_t at, const uint8_t *b, uint32_t n, bool z) { got.push_back({a, at, Turned(b, n, z, round)}); });
    Check(got == want, "the groups' updates", round);
    Check(!std::memcmp(stream.data(), g_stream, stream.size()), "the stream was written by its reader", round);
    // one run's command
    const uint32_t at = r() % 64 * 64, size = std::min<uint32_t>(4096 - at, (1 + r() % 70) * 16);
    std::vector<uint8_t> bytes;
    uint32_t next = at;
    stage_pushes::InPieces(at, guest + at, size, [&](uint32_t o, const uint8_t *b, uint32_t n) { Check(o == next && n <= 1024, "a piece's place", round); next += n; bytes.insert(bytes.end(), b, b + n); });
    bool same = bytes.size() == size;
    for (uint32_t i = 0; same && i < size; i += 4) { uint32_t w, g; std::memcpy(&w, guest + at + i, 4); std::memcpy(&g, &bytes[i], 4); same = g == w; }
    Check(same, "a run's bytes", round);
    // the shared constants: a block of 25 lines, the last of 16 bytes (and of 22, and one of whole lines)
    const uint32_t block = round % 3 == 0 ? 24 * 64 + 16 : round % 3 == 1 ? 21 * 64 + 16 : 32 * 64;
    std::vector<uint8_t> own(block, 0x11), own_want(own), held(block, 0x22), held_want(held);
    uint32_t lines = r() % 5 == 0 ? ~0u : r() % 2 ? r() & r() : r() | (r() % 2 ? 1u << (block - 1) / 64 : 0u);
    want.clear(); got.clear();
    for (uint32_t left = lines & stage_pushes::LinesIn(block); left;) {
      const uint32_t first = std::countr_zero(left), run = std::countr_one(left >> first), a = first * 64, end = std::min((first + run) * 64, block);
      want.push_back({0x9000, a, {guest + a, guest + end}});
      std::copy(guest + a, guest + end, own_want.begin() + a);
      std::copy(guest + a, guest + end, held_want.begin() + a);
      left &= run >= 32 ? 0u : ~(((1u << run) - 1u) << first);
    }
    const uint32_t pushed = detail::PushLines(0x9000, block, lines, guest, held.data());
    size_t sum = 0;
    for (const auto &u : want) sum += u.bytes.size();
    Check(pushed == sum && g_size == 16 + sum && g_stream[8 + g_size] == 0xEE, "the lines' size", round);
    Check(held == held_want, "the held copy", round);
    const auto &head = *reinterpret_cast<const stage_pushes::LinesHead *>(g_stream + 8);
    Check(head.lines == lines && head.size == block && head.address == 0x9000, "the lines' head", round);
    stage_pushes::PlayLines(head, g_stream + 24, round % 7 ? own.data() : nullptr, [&](uint32_t a, const uint8_t *b, uint32_t n) { got.push_back({0x9000, a, {b, b + n}}); });
    Check(got == want, "the lines' updates", round);
    Check(own == (round % 7 ? own_want : std::vector<uint8_t>(block, 0x11)), "the stage's copy", round);
    updates += want.size();
  }
  std::printf("%s: 40000 rounds, %zu runs of over 1 KB, %zu runs of lines, the groups' stream %zu -> %zu KB\n", g_bad ? "FAIL" : "ok", long_runs, updates, before >> 10, now_bytes >> 10);
  return g_bad != 0;
}
'''


# The NEON half on this machine: the intrinsics it uses, lane by lane as the architecture says.
NEON = r'''
#pragma once
#include <cstdint>
#include <cstring>
struct uint8x16_t { uint8_t v[16]; }; struct uint32x4_t { uint32_t v[4]; };
inline uint8x16_t vld1q_u8(const uint8_t *p) { uint8x16_t r; std::memcpy(r.v, p, 16); return r; }
inline void vst1q_u8(uint8_t *p, uint8x16_t a) { std::memcpy(p, a.v, 16); }
inline uint32x4_t vdupq_n_u32(uint32_t x) { return {{x, x, x, x}}; }
inline uint8x16_t vrev32q_u8(uint8x16_t a) { uint8x16_t r; for (int i = 0; i < 16; ++i) r.v[i] = a.v[i ^ 3]; return r; }
inline uint32x4_t vreinterpretq_u32_u8(uint8x16_t a) { uint32x4_t r; std::memcpy(&r, &a, 16); return r; }
inline uint8x16_t vreinterpretq_u8_u32(uint32x4_t a) { uint8x16_t r; std::memcpy(&r, &a, 16); return r; }
inline uint32x4_t vaddq_u32(uint32x4_t a, uint32x4_t b) { for (int i = 0; i < 4; ++i) a.v[i] += b.v[i]; return a; }
inline uint32x4_t vcgeq_u32(uint32x4_t a, uint32x4_t b) { for (int i = 0; i < 4; ++i) a.v[i] = a.v[i] >= b.v[i] ? ~0u : 0u; return a; }
inline uint32x4_t vbicq_u32(uint32x4_t a, uint32x4_t b) { for (int i = 0; i < 4; ++i) a.v[i] &= ~b.v[i]; return a; }
'''


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe',) if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    text = open(HEADER, encoding='utf-8').read().replace('\r\n', '\n')
    i = text.index('template <typename Copy>\n[[gnu::always_inline]] inline void PushGroups(')
    emits = 'namespace detail {\n' + text[i:text.index("// pgr4-nx (2026-12-09, A/B 588): the recorder's drawInstanced", i)] + '}\n'
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(src, 'w', encoding='utf-8').write(TEST.replace('@EMITS@', emits))
        neon = os.path.join(d, 'neon', 'renut_engine', 'gpu')
        os.makedirs(neon)
        rules = open(os.path.join(APP, 'renut_engine', 'gpu', 'stage_pushes.h'), encoding='utf-8').read()
        assert rules.count('#if defined(__aarch64__)') == 3
        open(os.path.join(neon, 'stage_pushes.h'), 'w', encoding='utf-8').write(rules.replace('#if defined(__aarch64__)', '#if 1'))
        open(os.path.join(d, 'neon', 'arm_neon.h'), 'w', encoding='utf-8').write(NEON)
        bad = 0
        for name, include in (('plain', APP), ('NEON', os.path.join(d, 'neon'))):
            r = subprocess.run([cxx, '-std=c++20', '-O2', '-Wall', '-I', include, '-o', exe, src] + (['-static'] if os.name == 'nt' else []), capture_output=True, text=True)
            if r.returncode:
                print(r.stderr[:4000])
                return 1
            p = subprocess.run([exe], capture_output=True, text=True, timeout=100)
            print(name, p.stdout.strip() or 'FAIL: exit %d' % p.returncode)
            bad += p.returncode != 0
        return bad != 0


if __name__ == '__main__':
    sys.exit(main())
