// Port 1732 (renut_alpha_proof_kept): render/draw.cpp's own functions of the alpha test's proof (alpha_kept_test.py puts them into
// kept.inc), over a small world that changes as a game's does: constants, textures and their alpha, vertex buffers written again whose
// copies' records lie where another's lay, declarations with the same elements elsewhere, buffers with a stride of 0, exports held, other
// targets, tests and shaders. Every kept answer against one worked out from the state, both against what this file reads out of its own
// world (World::Truth), and what a scene that stands costs.
#include <array>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <random>
#include <string>
#include <unordered_map>

#include "render/alpha_rule.h"
#include "xenos_words.h"

static std::mt19937 rng(1732);
static int Rnd(int n) { return int(rng() % uint32_t(n)); }
static int fails = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAILED line %d: %s\n", __LINE__, #c); if (++fails > 8) std::exit(1); } } while (0)

using u8 = uint8_t;
using u32 = uint32_t;
namespace plume {
enum class RenderSampleCount { COUNT_1 = 1, COUNT_4 = 4 };
}
namespace banjo::renut_gpu {
int g_ab_off_plain = 0;
uint64_t ContentHash64(const void *data, size_t size) {
  uint64_t h = size;
  for (size_t i = 0; i < size; ++i)
    h = (h ^ static_cast<const uint8_t *>(data)[i]) * 0x100000001B3ull;
  return h;
}
}  // namespace banjo::renut_gpu
#define RGPU_ERROR(...) ((void)0)

namespace renut::gpu {
constexpr u32 kMaxVertexStreams = 16, kShaderFlagPixelKill = 1, kShaderFlagPixelDepth = 2;
enum class TextureDimension { Tex2D, Cube };
struct TextureFetch {
  u32 address[2] = {}, swizzle = 0x688;  // (xyzw)
  TextureDimension dimension = TextureDimension::Tex2D;
  u32 Address(int i) const { return address[i]; }
  u32 Swizzle() const { return swizzle; }
  TextureDimension Dimension() const { return dimension; }
};
struct Device {
  TextureFetch fetch[32];
};
struct GuestDevice {
  Device device;
  const Device &dev() const { return device; }
};
TextureFetch DeviceTextureFetch(const Device &d, u32 slot) { return d.fetch[slot]; }
struct ShaderCacheEntry {
  u32 shaderFlags = 0;
};
struct ShaderRecord {
  uint64_t hash = 0;
  const ShaderCacheEntry *entry = nullptr;
  std::shared_ptr<const StraightShader> straight;
};
struct DeclType {
  u32 format = 6;
  bool is_signed = false, is_integer = false;
  u8 swizzle[4] = {0, 1, 2, 3};
};
struct HostVertexElement {
  u32 guest_offset = 0;
  DeclType type;
  u8 usage = 0, usage_index = 0;
};
struct HostVertexStream {
  bool used = false;
  u32 host_stride = 16;
  std::vector<HostVertexElement> elements;
};
struct VertexDeclarationRecord {
  u32 elements_id = 0;
  struct {
    HostVertexStream streams[kMaxVertexStreams];
  } layout;
};
struct Buffer {  // of the game
  std::vector<u8> bytes;
  u32 stride = 16, count = 0, endian = 2;
};
struct DrawCall {
  const u8 *up_vertices = nullptr;
  const Buffer *stream[kMaxVertexStreams] = {};  // (the mock's: what the fetch constants say)
};
struct CachedStream {
  bool copy = false, whole = false;
  u32 bytes = 0;
  uint64_t hash = 0;
};
struct StreamSource {
  const u8 *data = nullptr;
  u32 stride = 0, endian = 0, vertex_count = 0;
  bool held = false;
};
std::map<u32, int> g_held_exports;
StreamSource GetStreamSource(const GuestDevice &, const DrawCall &call, const ShaderRecord &, const u32 *, u32 s) {
  const Buffer *const b = call.stream[s];
  return b ? StreamSource{b->bytes.data(), b->stride, b->endian, b->count, !g_held_exports.empty()} : StreamSource{};
}
struct HostTexture {
  static constexpr uint8_t kAlphaHoles = 1, kAlphaSolid = 2, kAlphaRange = 3;
  bool gpu_written = false, uploaded = true, stacked = false;
  uint8_t alpha_known = 0, alpha_lo = 0, alpha_hi = 255;
  TextureDimension dimension = TextureDimension::Tex2D;
};
struct BindEffects {
  HostTexture *transition[2] = {};
  const void *handover_image = nullptr;
  bool float_sampled = false, words_viewed = false, slot_texture = true;
};
struct SharedConstants {
  u32 sampler_indices[32] = {}, texture_indices[3][32] = {};
};
struct HostSurface {
  plume::RenderSampleCount samples = plume::RenderSampleCount::COUNT_4;
};
struct ReplayConstants {};
struct FloatConstants {
  const u8 *at;
  const u8 *Register(u32 r) const { return at + 16 * r; }
};
FloatConstants DrawFloatConstants(const u8 *state, const ReplayConstants *, bool pixel) { return {state + (pixel ? 4096 : 0)}; }
uint64_t g_frame = 1, g_mesh_gen = 1;
uint64_t TextureFrameLocked() { return g_frame; }
bool g_kept = true, g_verify = false;
bool AlphaKeptOn() { return g_kept; }
bool FastDrawVerifyOn() { return g_verify; }
bool g_alpha_proof_moves = false;
#include "kept.inc"
}  // namespace renut::gpu

using namespace renut::gpu;

struct Mesh {
  int declaration = 0, pair = 0;
  int buffer[2] = {-1, -1}, texture[2] = {};
  bool copies = true, zero_stride = false;
  uint32_t strange = 0;  // which odd thing about its textures' binding
  std::vector<u8> constants = std::vector<u8>(8192);
  uint32_t func = 4;
  float reference = 0;
};

static void Put(std::vector<u8> &constants, bool pixel, uint32_t reg, uint32_t k, float v) {
  const uint32_t w = std::bit_cast<uint32_t>(v);
  for (int b = 0; b < 4; ++b)
    constants[(pixel ? 4096u : 0u) + 16 * reg + 4 * k + uint32_t(b)] = u8(w >> (24 - 8 * b));
}
static float Tenth(int from) { return float(from + Rnd(11 - from)) / 10.0f; }

struct World {
  std::vector<ShaderRecord> vs, ps;
  std::vector<std::array<int, 2>> pairs;
  std::vector<VertexDeclarationRecord> declarations;
  std::vector<Buffer> buffers;
  std::vector<HostTexture> textures;
  std::vector<Mesh> meshes;
  HostSurface depth;
  ShaderCacheEntry plain, killer{kShaderFlagPixelKill};
  // The copies' records: few places, so that a new one lies where another lay.
  std::map<int, int> place;  // of a buffer
  std::array<CachedStream, 6> records;

  World() {
    using cover::kMax, cover::kMul;
    const std::vector<uint32_t> links = {Link(5, 0, 0), Link(10, 0, 1)};
    const auto vertex = [&](uint32_t constant, int index) {
      return Container({{Fetch(1, kFetchXyzw), true, 5, 0}, {Fetch(2, kFetchXyzw), true, 10, index}, {Alu(kMax, 0, 15, {1}, {1}, {0}, true), false},
                        {Alu(kMul, 1, 15, {2}, {constant, false}, {0}, true), false}}, {}, 1, 0x102A1101u, 1, links);
    };
    const auto both = Container({{Fetch(1, kFetchXyzw), true, 5, 0}, {Fetch(2, kFetchXyzw), true, 10, 0}, {Fetch(3, kFetchXyzw), true, 10, 1},
                                 {Alu(kMax, 0, 15, {1}, {1}, {0}, true), false}, {Alu(kMul, 1, 15, {2}, {3}, {0}, true), false}}, {}, 1, 0x102A1101u, 1, links);
    for (const auto &c : {vertex(7, 0), vertex(8, 1), both})
      vs.push_back({0, &plain, ScanStraightShader(c.data())});
    auto one = Container({{TexFetch(0, 0, 0), true}, {Alu(kMul, 0, 15, {0}, {1}), false}, {Alu(kMul, 0, 15, {0}, {9, false}, {0}, true), false}}, {}, 1,
                         0x102A1100u, 1, links);
    one[15] = 1 << 2;  // (its inputs are sampled at the centre: the target's samples count)
    const auto two = Container({{TexFetch(0, 0, 0), true}, {TexFetch(2, 0, 3), true}, {Alu(kMul, 0, 15, {0}, {1}), false},
                                {Alu(kMul, 0, 15, {0}, {2}, {0}, true), false}}, {}, 1, 0x102A1100u, 1, links);
    const auto through = Container({{Alu(kMax, 0, 15, {1}, {1}, {0}, true), false}}, {}, 1, 0x102A1100u, 1, links);
    for (const auto &c : {one, two, through, one})
      ps.push_back({0, &plain, ScanStraightShader(c.data())});
    ps[3].straight = nullptr;  // (not a straight line)
    uint64_t hash = 0x1234567;
    for (auto *list : {&vs, &ps})
      for (ShaderRecord &s : *list) {
        CHECK(s.straight || &s == &ps[3]);
        s.hash = hash = hash * 0x9E3779B97F4A7C15ull + 1;
      }
    for (int v = 0; v < 3; ++v)
      for (int p = 0; p < 4; ++p)
        pairs.push_back({v, p});
    // Declarations: a colour in one stream or the other, elsewhere in the vertex, of another type.
    for (int n = 0; n < 6; ++n) {
      VertexDeclarationRecord d;
      d.elements_id = u32(n + 1);
      for (int i = 0; i < (n == 5 ? 1 : 2); ++i) {  // (the last one without the second colour)
        HostVertexStream &s = d.layout.streams[n & 1 ? i * 2 : 0];
        s.used = true;
        HostVertexElement e;
        e.usage = 10, e.usage_index = u8(i);
        e.guest_offset = 4u * u32((n / 2 + i) % 3);
        if (n == 3)
          e.type.swizzle[3] = 0;
        if (n == 4 && i)
          e.type.format = 7;  // (one the proof does not read)
        s.elements.push_back(e);
      }
      declarations.push_back(d);
    }
    buffers.resize(5);
    for (Buffer &b : buffers)
      Write(b);
    textures.resize(6);
    for (HostTexture &t : textures)
      Upload(t);
  }
  static void Write(Buffer &b) {
    b.count = u32(4 + Rnd(6));
    b.bytes.resize(size_t(b.count) * b.stride);
    for (size_t i = 0; i < b.bytes.size(); ++i)
      b.bytes[i] = u8(Rnd(3) ? 255 : 1 + Rnd(255));
    if (!Rnd(12))
      b.bytes[size_t(Rnd(int(b.bytes.size())))] = 0;
  }
  static void Upload(HostTexture &t) {
    t.alpha_lo = u8(Rnd(12) ? Rnd(3) ? 255 : 1 + Rnd(254) : 0);
    t.alpha_hi = t.alpha_lo ? u8(t.alpha_lo + Rnd(256 - t.alpha_lo)) : u8(255);
    t.alpha_known = !Rnd(40) ? u8(0) : !t.alpha_lo ? HostTexture::kAlphaHoles : t.alpha_lo == 255 && t.alpha_hi == 255 ? HostTexture::kAlphaSolid
                                                                                                                     : HostTexture::kAlphaRange;
  }
  Mesh NewMesh() {
    Mesh m;
    m.declaration = Rnd(int(declarations.size()));
    m.pair = Rnd(int(pairs.size()));
    if (pairs[size_t(m.pair)][1] == 3 && Rnd(6))
      --m.pair;
    for (int i = 0; i < 2; ++i) {
      m.buffer[i] = Rnd(int(buffers.size()));
      m.texture[i] = Rnd(int(textures.size()));
    }
    m.copies = Rnd(16) != 0;
    m.zero_stride = !Rnd(16);
    m.strange = Rnd(8) ? 0u : u32(1 + Rnd(9));
    m.func = Rnd(3) ? 4u : u32(Rnd(7));
    m.reference = Rnd(3) ? 0.0f : Tenth(0);
    for (uint32_t reg : {7u, 8u})
      for (uint32_t k = 0; k < 4; ++k)
        Put(m.constants, false, reg, k, Tenth(1));
    for (uint32_t k = 0; k < 4; ++k)
      Put(m.constants, true, 9, k, Tenth(1));
    return m;
  }
  void Drop(int buffer) {  // its copy goes: whoever holds the record's address is told by g_mesh_gen
    const auto it = place.find(buffer);
    if (it == place.end())
      return;
    records[size_t(it->second)] = {};
    place.erase(it);
    ++g_mesh_gen;
  }
  CachedStream *CopyOf(int buffer) {
    auto it = place.find(buffer);
    if (it == place.end()) {
      int free = 0;
      while (records[size_t(free)].copy)
        ++free;
      const Buffer &b = buffers[size_t(buffer)];
      records[size_t(free)] = {true, true, b.count * 16, banjo::renut_gpu::ContentHash64(b.bytes.data(), b.bytes.size())};
      it = place.emplace(buffer, free).first;
    }
    return &records[size_t(it->second)];
  }
  // Whether the draw is proven, by the test's own reading of its world.
  bool Truth(const Mesh &m) {
    const ShaderRecord &v = vs[size_t(pairs[size_t(m.pair)][0])], &p = ps[size_t(pairs[size_t(m.pair)][1])];
    if (!p.straight || (p.entry->shaderFlags & kShaderFlagPixelKill))
      return false;
    const AlphaPlan plan = MakeAlphaPlan(v.straight, p.straight);
    CHECK(plan.why == AlphaPlan::kFine);
    const uint32_t control = 8u | m.func;
    AlphaWritten texel[2];
    for (int i = 0; i < 2; ++i) {
      if (!((plan.textures >> (3 * i)) & 1))
        continue;
      const HostTexture &t = textures[size_t(m.texture[i])];
      if (t.gpu_written || (i ? m.strange == 3 || m.strange == 8 : m.strange && m.strange != 3 && m.strange != 6 && m.strange != 8))
        return false;
      const bool one = !i && m.strange == 6;
      if (!one && !t.alpha_known)
        return false;
      texel[i] = one ? AlphaWritten{1, 1} : AlphaWritten{float(t.alpha_lo) / 255.0f, float(t.alpha_hi) / 255.0f};
      if (texel[i].lo == 0.0f && AlphaMayDrop(control, m.reference, {0, 0}))
        return false;
    }
    const auto bank = [&](uint32_t at) {
      return [&m, at](uint32_t reg, float f[4]) {
        for (uint32_t k = 0; k < 4; ++k)
          f[k] = std::bit_cast<float>(cover::Be32(m.constants.data() + at + 16 * reg + 4 * k));
        return true;
      };
    };
    bool known = true;
    const AlphaWritten w = AlphaOf(
        plan, depth.samples != plume::RenderSampleCount::COUNT_1, bank(0), bank(4096),
        [&](uint32_t usage, uint32_t index, AlphaWritten out[4]) {
          const auto &streams = declarations[size_t(m.declaration)].layout.streams;
          int n = 0;
          for (const HostVertexStream &s : streams) {
            if (!s.used)
              continue;
            const Buffer &b = buffers[size_t(m.buffer[n++ & 1])];
            for (const HostVertexElement &e : s.elements)
              if (e.usage == usage && e.usage_index == index && e.type.format == 6 && m.copies && !(m.zero_stride && &s == streams) &&
                  g_held_exports.empty()) {
                for (int k = 0; k < 4; ++k) {
                  int lo = 255, hi = 0;
                  for (size_t at = e.guest_offset + 3u - e.type.swizzle[k]; at < b.bytes.size(); at += b.stride)
                    lo = std::min<int>(lo, b.bytes[at]), hi = std::max<int>(hi, b.bytes[at]);
                  out[k] = {float(lo) / 255.0f, float(hi) / 255.0f};
                }
                return true;
              }
          }
          return known = false;
        },
        [&](uint32_t slot, AlphaWritten &out) { return out = texel[slot ? 1 : 0], true; });
    return known && !AlphaMayDrop(control, m.reference, w);
  }
  // One draw, asked twice: as the renderer does, and with nothing kept. False: it had to wait.
  bool Draw(const Mesh &m) {
    GuestDevice device;
    DrawCall call;
    CachedStream *copies[kMaxVertexStreams] = {};
    const VertexDeclarationRecord &d = declarations[size_t(m.declaration)];
    int n = 0;
    for (u32 s = 0; s < kMaxVertexStreams; ++s)
      if (d.layout.streams[s].used) {
        const int b = m.buffer[n++ & 1];
        call.stream[s] = &buffers[size_t(b)];
        copies[s] = CopyOf(b);
      }
    BindEffects fx[32];
    SharedConstants sc;
    fx[0].transition[0] = &textures[size_t(m.texture[0])];
    fx[3].transition[0] = &textures[size_t(m.texture[1])];
    switch (m.strange) {
    case 1: fx[0].transition[1] = &textures[0]; break;
    case 2: fx[0].handover_image = &fx; break;
    case 3: fx[3].float_sampled = true; break;
    case 4: fx[0].slot_texture = false; break;
    case 5: device.device.fetch[0].address[1] = 6; break;
    case 6: device.device.fetch[0].swizzle = 0x088 | 5u << 9; break;  // alpha read as 1
    case 7: sc.sampler_indices[0] = 0x2000; break;
    case 8: sc.texture_indices[1][3] = 0x100000; break;
    case 9: fx[0].words_viewed = true; break;
    default: break;
    }
    const ShaderRecord &v = vs[size_t(pairs[size_t(m.pair)][0])], &p = ps[size_t(pairs[size_t(m.pair)][1])];
    const AlphaProofDraw draw = {device, call, v, d, nullptr, m.copies ? copies : nullptr, m.zero_stride ? 1u : 0u, fx, sc, &depth};
    const uint64_t before = g_alpha_proof[kAlphaWaits];
    g_alpha_proof_moves = false;
    const bool said = AlphaProvenLocked(draw, p, m.func, m.reference, m.constants.data(), nullptr);
    const bool moves = g_alpha_proof_moves, waits = g_alpha_proof[kAlphaWaits] != before;
    g_kept = false;
    g_alpha_proof_moves = false;
    const bool now = AlphaProvenLocked(draw, p, m.func, m.reference, m.constants.data(), nullptr);
    g_kept = true;
    CHECK(moves == g_alpha_proof_moves);
    CHECK(waits ? !said : said == now);
    CHECK(now == Truth(m));
    proven += said;
    ++asked;
    return !waits;
  }
  uint64_t proven = 0, asked = 0;
};

int main() {
  World w;
  g_verify = true;
  for (int i = 0; i < 40; ++i)
    w.meshes.push_back(w.NewMesh());
  uint64_t waited = 0;
  for (int f = 0; f < 6000; ++f, ++g_frame) {
    for (Mesh &m : w.meshes) {
      if (!Rnd(200))
        m = w.NewMesh();
      if (!Rnd(100))
        Put(m.constants, Rnd(2), Rnd(2) ? 9u : 7u + u32(Rnd(2)), u32(Rnd(4)), Tenth(1));
      waited += !w.Draw(m);
      if (!Rnd(400)) {  // a buffer written again (in the middle of a frame too)
        const int b = Rnd(int(w.buffers.size()));
        w.Drop(b);
        World::Write(w.buffers[size_t(b)]);
      }
      if (!Rnd(2000))
        w.depth.samples = Rnd(2) ? plume::RenderSampleCount::COUNT_1 : plume::RenderSampleCount::COUNT_4;
      if (!Rnd(600))
        World::Upload(w.textures[size_t(Rnd(int(w.textures.size())))]);
      if (HostTexture &t = w.textures[size_t(Rnd(int(w.textures.size())))]; !Rnd(t.gpu_written ? 40 : 1500))
        t.gpu_written ^= true;
      if (!Rnd(3000))
        w.ps[1].entry = w.ps[1].entry == &w.plain ? &w.killer : &w.plain;
      if (!Rnd(g_held_exports.empty() ? 2000 : 60))
        g_held_exports.empty() ? (void)g_held_exports.emplace(1, 1) : g_held_exports.clear();
    }
  }
  CHECK(g_alpha_kept_differ == 0 && g_alpha_kept_checked > 100000);
  CHECK(w.proven > 20000 && w.asked - w.proven > 20000);
  CHECK(waited * 50 < w.asked);
  CHECK(g_alpha_proof[kAlphaVertices] && g_alpha_proof[kAlphaShader] && g_alpha_proof[kAlphaTexture] && g_alpha_proof[kAlphaTexels] &&
        g_alpha_proof[kAlphaMayFail] && !g_alpha_proof[kAlphaPair]);
  std::printf("%llu draws, %llu proven, %llu waited; %llu answers kept, %llu worked out\n", (unsigned long long)w.asked, (unsigned long long)w.proven,
              (unsigned long long)waited, (unsigned long long)g_alpha_memo->kept, (unsigned long long)g_alpha_memo->made);
  // A scene that stands: worked out in its first frame alone, whatever nobody reads moves.
  g_held_exports.clear();
  g_verify = false;
  for (int f = 0; f < 3; ++f, ++g_frame)
    for (Mesh &m : w.meshes)
      w.Draw(m);
  const uint64_t made = g_alpha_memo->made;
  for (int f = 0; f < 200; ++f, ++g_frame)
    for (Mesh &m : w.meshes) {
      Put(m.constants, false, 7, 1, Tenth(1));
      Put(m.constants, true, 30, 3, Tenth(1));
      CHECK(w.Draw(m));
    }
  CHECK(g_alpha_memo->made == made);
  std::printf("alpha_kept_test: %s\n", fails ? "FAILED" : "all passed");
  return fails != 0;
}
