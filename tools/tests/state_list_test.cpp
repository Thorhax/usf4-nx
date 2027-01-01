// tabletennis-nx (2026-12-29): states set in one go (gpu/d3d/state_list.h) against the setters one after another: the same bytes in the
// device, and each chunk that ends up different is marked.
// Build: clang++ -std=gnu++23 -O2 -static -w -DFMT_HEADER_ONLY=1 -DSPDLOG_FMT_EXTERNAL=1 -I app/src -I app/src/renut_engine/gpu/shaders \
//   -I app/thirdparty/plume -I sdk/include -I sdk/thirdparty/fmt/include -I sdk/thirdparty/spdlog/include -I sdk/thirdparty/simde \
//   -I sdk/thirdparty/tomlplusplus/include -I sdk/thirdparty/xxHash tools/tests/state_list_test.cpp -o t.exe && ./t.exe
// (exit 0: all pass; two minutes)
#include <cstdio>
#include <random>
#include <vector>

#include "renut_engine/gpu/d3d/kept_states.h"

using namespace renut::gpu::native;
using namespace renut::gpu::native::setters;

// (What the guest's addresses are looked up with; no texture is bound here, so nobody asks.)
namespace rex::system {
KernelState *kernel_state() { std::abort(); }
}  // namespace rex::system
const rex::memory::BaseHeap *rex::memory::Memory::LookupHeap(uint32_t) const { std::abort(); }
// d3d_native_state.cpp's, in short.
namespace renut::gpu::native::setters {
void StoreBlendWords(u64 plain, u8 *, u32 raw);
void SetScissorRect(u64, u8 *, i32, i32, i32, i32) {}
}  // namespace renut::gpu::native::setters

namespace {
constexpr u32 kBytes = 0x6000;
u8 *g_bytes;  // the device StoreBlendWords stores in (its own way to the device goes by the guest's memory)
std::mt19937 g_rng(5);
u32 Some(u32 n) { return u32(g_rng() % n); }
uint64_t &Marks() { return reinterpret_cast<TouchSlot *>(&g_setter_block)->chunks; }  // id 0: the first slot
PlainDevice DeviceIn(std::vector<u8> &memory) {
  PlainDevice d(0, nullptr);
  d.bytes = g_bytes = memory.data();
  return d;
}
bool Same(u32 round, const std::vector<u8> &before, const std::vector<u8> &one, const std::vector<u8> &two) {
  for (u32 at = 0; at < 0x4000; at += 4)
    if (std::memcmp(&two[at], &before[at], 4) && TouchBit(at) && !(Marks() & TouchBit(at)))
      return std::printf("round %u: +%04X changed and not marked\n", round, at), false;
  if (one == two)
    return true;
  std::printf("round %u: not the same\n", round);
  for (u32 k = 0; k < kBytes; ++k)
    if (one[k] != two[k])
      std::printf("  +%04X was %02X setters %02X list %02X\n", k, before[k], one[k], two[k]);
  return false;
}
void Shuffle(std::vector<u8> &memory) {
  for (auto &byte : memory)
    byte = u8(Some(3) ? g_rng() : 0);
}

bool RenderLists(u32 rounds) {
  std::vector<u8> before(kBytes), one, two;
  const u32 usual[] = {10, 11, 12, 14, 15, 16, 18, 19, 20, 21, 22, 23, 24, 26, 53};
  u64 gathered = 0;
  for (u32 round = 0; round < rounds; ++round) {
    if (round % 1000 == 0)
      Shuffle(before);
    if (Some(4) == 0)
      std::memset(&before[off::DepthStencil], Some(2), 4);
    if (Some(4) == 0)
      std::memset(&before[off::RenderTargets], Some(2), 4);
    one = before, two = before;
    const u32 n = 1 + Some(12);
    u32 state[12], value[12];
    for (u32 k = 0; k < n; ++k) {
      do
        state[k] = Some(12) ? usual[Some(15)] : Some(kRenderStates);
      while (state[k] >= 97);  // (97 asks for a guest address's flags; the others are not in the first 57)
      value[k] = Some(30) ? Some(8) : g_rng();
      if ((state[k] == 10 || state[k] == 15 || state[k] == 16 || state[k] == 24) && Some(30))
        value[k] &= 1;
    }
    const PlainDevice a = DeviceIn(one);
    for (u32 k = 0; k < n; ++k)
      kRenderStateFns<PlainDevice>[state[k]](a, value[k]);
    const PlainDevice b = DeviceIn(two);
    Marks() = 0;
    RenderStates list{b};
    for (u32 k = 0; k < n; ++k)
      if (state[k] == 77)
        list.Put<77>(value[k]);
      else if (state[k] == 14 && k % 2)
        list.Put<14>(value[k]), ++gathered;
      else if (state[k] == 25 && k % 2)
        list.Put<25>(value[k]);
      else if (state[k] < 57 && list.Set(4 * state[k], value[k]))
        ++gathered;
      else
        kRenderStateFns<PlainDevice>[state[k]](b, value[k]);
    list.Done();
    if (!Same(round, before, one, two)) {
      for (u32 k = 0; k < n; ++k)
        std::printf("  state %u value %08X\n", state[k], value[k]);
      return false;
    }
    if (list.Set(4 * 57, 0) || list.Set(41, 0) || list.Set(0, 0))
      return std::printf("a state that is none was taken\n"), false;
    if (round % 3 == 0)
      before = one;
  }
  std::printf("%u lists of render states, %llu of them gathered: the same as by the setters\n", rounds, (unsigned long long)gathered);
  return true;
}

bool SamplerLists(u32 rounds) {
  std::vector<u8> before(kBytes), one, two;
  const u32 usual[] = {0, 1, 2, 4, 5, 6, 7, 9, 14};
  u64 states = 0;
  for (u32 round = 0; round < rounds; ++round) {
    if (round % 1000 == 0)
      Shuffle(before);
    for (u32 s = 0; s < 26; ++s) {  // levels and Z filters as a game sets them, and other ones
      if (Some(8) == 0)
        before[kMaxAnisotropy + s] = u8(Some(4) ? Some(17) : g_rng());
      if (Some(8) == 0)
        before[kZFilter + s] = u8(Some(3) ? 0 : Some(8));
      std::memset(&before[off::Textures + 4 * s], 0, 4);  // no texture: the mip levels ask for none
    }
    one = before, two = before;
    const u32 n = 1 + Some(30);
    u32 sampler = Some(26);
    struct State {
      u32 s, state, value;
    } set[30];
    for (u32 k = 0; k < n; ++k) {
      if (Some(5) == 0)
        sampler = Some(26);
      const u32 state = Some(12) ? usual[Some(9)] : Some(20);
      u32 value = Some(6);
      if (state == 7 || state == 15)
        value = Some(4) ? std::bit_cast<u32>(float(int(Some(200)) - 100) / 16.0f) : g_rng();
      else if (Some(40) == 0)
        value = g_rng();
      if (state >= 10 && state <= 12)
        value &= 1;
      set[k] = {sampler, state, value};
    }
    const PlainDevice a = DeviceIn(one);
    for (u32 k = 0; k < n; ++k)
      kSamplerStateFns<PlainDevice>[set[k].state](a, set[k].s, set[k].value);
    Marks() = 0;
    SamplerStates list{DeviceIn(two)};
    for (u32 k = 0; k < n; ++k)
      if (!list.Set(set[k].s, 4 * set[k].state, set[k].value))
        return std::printf("refused\n"), false;
    list.Done();
    if (!Same(round, before, one, two)) {
      for (u32 k = 0; k < n; ++k)
        std::printf("  sampler %u state %u value %08X\n", set[k].s, set[k].state, set[k].value);
      return false;
    }
    if (list.Set(26, 0, 0) || list.Set(0, 80, 0) || list.Set(0, 2, 0))
      return std::printf("a state that is none was taken\n"), false;
    states += n;
    if (round % 3 == 0)
      before = one;
  }
  std::printf("%u lists of %llu sampler states: the same as by the setters\n", rounds, (unsigned long long)states);
  return true;
}
// The nine states of a way of drawing's start for the samplers 0 to 15, against the setters in the game's order.
bool SixteenSamplers(u32 rounds) {
  std::vector<u8> before(kBytes), one, two;
  u32 declined = 0, unchanged = 0;
  for (u32 round = 0; round < rounds; ++round) {
    if (round % 100 == 0)
      Shuffle(before);
    for (u32 k = Some(4); k; --k)
      before[Fetch(Some(17), 0) + Some(24)] ^= u8(1 << Some(8));
    for (u32 s = 0; s < 26; ++s) {
      if (Some(8) == 0)
        before[kMaxAnisotropy + s] = u8(Some(4) ? Some(17) : g_rng());
      before[kZFilter + s] = u8(round % 8 ? Some(4) : Some(8));
    }
    u32 value[kSamplerStates] = {Some(8), Some(8), Some(8), 0, Some(8), Some(8), Some(4), 0, 0, Some(5) ? Some(17) : Some(256), 0, 0, 0, 0, Some(4)};
    if (round % 2)
      std::ranges::copy(std::initializer_list<u32>{0, 0, 0, 0, 4, 4, 0, 0, 0, 2, 0, 0, 0, 0, 3}, value);
    const u32 bias = std::bit_cast<u32>(float(int(Some(200)) - 100) / 16.0f);
    one = before, two = before;
    const PlainDevice a = DeviceIn(one);
    for (u32 s = 0; s < 16; ++s)
      for (const u32 state : {6, 4, 5, 9, 0, 1, 2, 7, 14})
        kSamplerStateFns<PlainDevice>[state](a, s, state == 7 ? bias : value[state]);
    Marks() = 0;
    bool own = false;
    for (u32 s = 0; s < 16; ++s)
      own |= before[kZFilter + s] > 3;
    if (ApplyToSamplers0To15(DeviceIn(two), EverySamplerState(LodBiasField(bias), value)) == own)
      return std::printf("round %u: declined or not, wrongly\n", round), false;
    declined += own, unchanged += !own && !Marks();
    if (own && (two != before || Marks()))
      return std::printf("round %u: declined and changed\n", round), false;
    if (!own && !Same(round, before, one, two))
      return false;
    if (round % 3 == 0)
      before = one;
  }
  std::printf("%u times 16 samplers in one go (%u declined, %u without a change): the same as by the setters\n", rounds, declined, unchanged);
  return true;
}
// Lists worked out once and used on several devices (kept_states.h), against the setters.
bool KeptOnes(u32 rounds) {
  std::vector<u8> before(kBytes), one, two;
  const u32 renders[] = {10, 11, 12, 14, 15, 16, 18, 19, 20, 21, 22, 23, 24, 25, 26, 53}, sampler_states[] = {0, 1, 2, 4, 5, 6, 7, 9, 14};
  u32 kept = 0, declined = 0, unchanged = 0;
  u64 worked_out = 0, rests = 0, derived = 0;
  KeptList l;
  for (u32 round = 0; round < rounds; ++round) {
    struct State {
      u32 s, state, value;
    } set[46];
    const u32 first = Some(14), n = first + Some(33);
    u32 sampler = Some(8);
    ListOutcome o;
    bool all = true;
    for (u32 k = 0; k < n; ++k) {
      if (Some(5) == 0)
        sampler = Some(12) ? Some(16) : Some(26);
      const u32 state = k < first ? renders[Some(16)] : Some(40) ? sampler_states[Some(Some(6) ? 8 : 9)] : Some(20);
      u32 value = k < first ? (state == 25 ? Some(256) : Some(200) ? Some(8) : g_rng()) : state == 9 ? Some(17) : Some(6);
      if (k < first && (state == 10 || state == 15 || state == 16 || state == 24))
        value &= 1;
      if (k >= first && state == 7)
        value = std::bit_cast<u32>(float(int(Some(200)) - 100) / 16.0f);
      set[k] = {sampler, state, value};
      all = all && (k < first ? o.AddRender(4 * state, value) : o.AddSampler(sampler, 4 * state, value));
    }
    if (!all)
      continue;
    l.bytes[0] = 8 * Some(47), l.bytes[1] = 0;
    l.Keep(o);
    if (l.usual)
      continue;
    ++kept, worked_out += l.samplers, rests += l.rests;
    for (u32 k = 0; k < l.samplers; ++k)
      derived += reinterpret_cast<const SamplerWords *>(l.data + l.outcome)[k].derives != 0;
    for (u32 time = 0; time < 4; ++time) {
      if (Some(20) == 0)
        Shuffle(before);
      for (u32 s = 0; s < 26; ++s) {
        if (Some(8) == 0)
          before[kMaxAnisotropy + s] = u8(Some(4) ? Some(17) : g_rng());
        before[kZFilter + s] = u8(round % 8 ? Some(4) : Some(8));
        std::memset(&before[off::Textures + 4 * s], 0, 4);
      }
      if (Some(4) == 0)
        std::memset(&before[off::DepthStencil], Some(2), 4);
      if (Some(4) == 0)
        std::memset(&before[off::RenderTargets], Some(2), 4);
      one = before, two = before;
      const PlainDevice a = DeviceIn(one);
      for (u32 k = 0; k < n; ++k)
        if (k < first)
          kRenderStateFns<PlainDevice>[set[k].state](a, set[k].value);
        else
          kSamplerStateFns<PlainDevice>[set[k].state](a, set[k].s, set[k].value);
      Marks() = 0;
      bool own = false;
      for (u32 s = 0; s < 16 && l.samplers; ++s)
        own |= before[kZFilter + s] > 3;
      const PlainDevice b = DeviceIn(two);
      if (ApplyList(b, l) == own)
        return std::printf("round %u: declined or not, wrongly\n", round), false;
      declined += own, unchanged += !own && !Marks();
      if (own ? two != before || Marks() : !Same(round, before, one, two)) {
        for (u32 k = 0; k < n; ++k)
          std::printf("  %s %u state %u value %08X\n", k < first ? "render" : "sampler", set[k].s, set[k].state, set[k].value);
        return false;
      }
      // Once more: nothing changes and nothing is marked.
      Marks() = 0;
      if (!own && (!ApplyList(b, l) || Marks() || one != two))
        return std::printf("round %u: not the same a second time\n", round), false;
      if (time % 2)
        before = one;
    }
  }
  std::printf("%u kept lists, 4 devices each (%u times declined, %u without a change; %llu samplers worked out, %llu of them with a look at the device, "
              "%llu not): the same as by the setters\n",
              kept, declined, unchanged, (unsigned long long)worked_out, (unsigned long long)derived, (unsigned long long)rests);
  // The comparison sees each bit of a run of every length.
  for (u32 bytes = 0; bytes <= 368; bytes += 8) {
    std::vector<u8> x(376), y;
    Shuffle(x);
    y = x;
    if (!SameRows(x.data() + 1, y.data() + 1, bytes))
      return std::printf("%u bytes: not seen as the same\n", bytes), false;
    for (u32 at = 0; at < 376; ++at) {
      y[at] ^= 1u << Some(8);
      if (SameRows(x.data(), y.data(), bytes) != (at >= bytes))
        return std::printf("%u bytes, other at %u: seen wrongly\n", bytes, at), false;
      y[at] = x[at];
    }
  }
  return true;
}
}  // namespace

void renut::gpu::native::setters::StoreBlendWords(u64, u8 *, u32 raw) {
  for (const u32 at : {off::BlendControl0, off::BlendControl1, off::BlendControl2, off::BlendControl3}) {
    u32 is;
    std::memcpy(&is, g_bytes + at, 4);
    if (is != raw)
      Marks() |= TouchBit(at);
    std::memcpy(g_bytes + at, &raw, 4);
  }
}

int main() {
  const bool ok = KeptOnes(500000) && SixteenSamplers(400000) && RenderLists(2000000) && SamplerLists(1000000);
  std::printf(ok ? "ok\n" : "FAIL\n");
  return ok ? 0 : 1;
}
