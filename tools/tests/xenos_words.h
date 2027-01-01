// Xenos shader containers put together from microcode words, as Direct3D lays them out, for the tests of the rules that read them
// (draw_cover_rule_test.cpp, unseen_rule_test.cpp).
#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <vector>

using Words = std::array<uint32_t, 3>;
constexpr uint32_t kXyzw = 0;  // a swizzle is relative: 0 is .xyzw

struct Src {
  uint32_t reg;
  bool temp = true;
  uint32_t swizzle = kXyzw;
  bool negate = false;
};
static uint32_t Swz(int x, int y, int z, int w) {
  return uint32_t((x - 0) & 3) | uint32_t((y - 1) & 3) << 2 | uint32_t((z - 2) & 3) << 4 | uint32_t((w - 3) & 3) << 6;
}
static Words Alu(uint32_t vop, uint32_t dst, uint32_t vmask, Src a, Src b, Src c = {0}, bool exports = false, uint32_t sop = 50,
                 uint32_t sdst = 0, uint32_t smask = 0) {
  Words w{};
  w[0] = dst | sdst << 8 | uint32_t(exports) << 15 | vmask << 16 | smask << 20 | sop << 26;
  w[1] = c.swizzle | b.swizzle << 8 | a.swizzle << 16 | uint32_t(c.negate) << 24 | uint32_t(b.negate) << 25 |
         uint32_t(a.negate) << 26;
  w[2] = c.reg | b.reg << 8 | a.reg << 16 | vop << 24 | uint32_t(c.temp) << 29 | uint32_t(b.temp) << 30 | uint32_t(a.temp) << 31;
  return w;
}
[[maybe_unused]] static Words Fetch(uint32_t dst, uint32_t swizzle, bool mini = false) {
  return {dst << 12 | 1u << 19, swizzle | uint32_t(mini) << 30, 0};
}
constexpr uint32_t kFetchXyzw = 0 | 1 << 3 | 2 << 6 | 3 << 9, kFetchXy01 = 0 | 1 << 3 | 4 << 6 | 5 << 9;

struct Code {
  Words w;
  bool fetch;
  int usage = -1, index = 0;
};
struct Definition { uint32_t reg; float v[4]; };

static std::vector<uint8_t> Container(const std::vector<Code> &code, const std::vector<Definition> &defs = {},
                                      uint32_t exec_opcode = 1, uint32_t flags = 0x102A1101u, uint32_t constants = 1,
                                      const std::vector<uint32_t> &interpolators = {}, uint32_t outputs = 1) {
  std::vector<uint32_t> v(9, 0), p;
  // the constant table: its size, then size, creator, version, constants, ...
  const uint32_t ctab = uint32_t(v.size()) * 4;
  for (uint32_t x : {32u, 28u, 0u, 0u, constants, 28u, 0u, 0u})
    v.push_back(x);
  uint32_t def_at = 0;
  // physical: literals first, then the microcode
  if (!defs.empty()) {
    def_at = uint32_t(v.size()) * 4;
    for (int i = 0; i < 5; ++i)
      v.push_back(0);
    for (const Definition &d : defs) {
      v.push_back(d.reg << 16 | 4);
      v.push_back(uint32_t(p.size()) * 4);
      for (float f : d.v) {
        uint32_t bits;
        std::memcpy(&bits, &f, 4);
        p.push_back(bits);
      }
    }
    v.push_back(0);
    v.push_back(0);
    v.push_back(0);
  }
  const uint32_t code_at = uint32_t(p.size()) * 4;
  // control flow: execs of up to 6, padded to a pair, then the instructions
  const uint32_t execs = uint32_t(code.size() + 5) / 6, cf = (execs + 2) / 2;  // + one alloc
  std::vector<std::array<uint32_t, 2>> flow;
  flow.push_back({0, 12u << 12});
  for (uint32_t e = 0; e < execs; ++e) {
    const uint32_t first = e * 6, n = std::min<uint32_t>(6, uint32_t(code.size()) - first);
    uint32_t seq = 0;
    for (uint32_t i = 0; i < n; ++i)
      seq |= (code[first + i].fetch ? 1u : 0u) << (2 * i);
    flow.push_back({(cf + first) | n << 12 | seq << 16, (e + 1 == execs ? 2u : exec_opcode) << 12});
  }
  while (flow.size() < cf * 2)
    flow.push_back({0, 0});
  for (uint32_t i = 0; i < cf; ++i) {
    p.push_back(flow[2 * i][0]);
    p.push_back(flow[2 * i][1] | flow[2 * i + 1][0] << 16);
    p.push_back(flow[2 * i + 1][0] >> 16 | flow[2 * i + 1][1] << 16);
  }
  for (const Code &c : code)
    p.insert(p.end(), c.w.begin(), c.w.end());
  const uint32_t shader = uint32_t(v.size()) * 4;
  uint32_t elements = 0;
  for (const Code &c : code)
    elements += c.usage >= 0 ? 1 : 0;
  const bool pixel = !(flags & 1);
  for (uint32_t x : {code_at, uint32_t(p.size()) * 4 - code_at, 0u, 0u, 0u, uint32_t(interpolators.size()) << 5, 0u,
                     pixel ? outputs : elements})
    v.push_back(x);
  if (!pixel)
    v.push_back(0);
  for (size_t i = 0; i < code.size(); ++i)
    if (code[i].usage >= 0)
      v.push_back(uint32_t(cf + i) | uint32_t(code[i].usage) << 12 | uint32_t(code[i].index) << 16);
  v.insert(v.end(), interpolators.begin(), interpolators.end());
  v[0] = flags;
  v[1] = uint32_t(v.size()) * 4;
  v[2] = uint32_t(p.size()) * 4;
  v[4] = ctab;
  v[5] = def_at;
  v[6] = shader;
  std::vector<uint8_t> out;
  for (const auto *part : {&v, &p})
    for (uint32_t x : *part)
      for (int s = 24; s >= 0; s -= 8)
        out.push_back(uint8_t(x >> s));
  return out;
}

// Port 1181: the copy shader, the coordinate's program, and which draws copy texel for texel.
// (kernel 0: as the XDK's compiler writes every fetch, 1f1ff688; port 1533)
static Words TexFetch(uint32_t dst, uint32_t src, uint32_t slot, uint32_t offset_x = 0, uint32_t swizzle = 0x688, uint32_t bias = 0,
                      uint32_t kernel = 0) {
  return {1u | src << 5 | dst << 12 | slot << 20 | 4u << 26,
          swizzle | 3u << 12 | 3u << 14 | 3u << 16 | 7u << 18 | kernel << 21 | 3u << 24 | 3u << 26 | 1u << 28,
          bias << 2 | 1u << 14 | offset_x << 16};
}
static uint32_t Link(uint32_t usage, uint32_t index, uint32_t reg) { return index | usage << 4 | reg << 8; }
