// Port 2060 (CMAA2): what shaders/host/cmaa2_*.glsl need to be compiled as C++ (cmaa2_test.py writes the rest around it), and the picture's passes run by hand.
#pragma once
#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>

typedef uint32_t uint;
typedef float vec2 __attribute__((ext_vector_type(2)));
typedef float vec3 __attribute__((ext_vector_type(3)));
typedef float vec4 __attribute__((ext_vector_type(4)));
typedef int ivec2 __attribute__((ext_vector_type(2)));
typedef uint uvec2 __attribute__((ext_vector_type(2)));
typedef uint uvec4 __attribute__((ext_vector_type(4)));

// The constructors: every part converted, one alone for all.
template <class T> struct Parts { static constexpr int kCount = 1; static double At(T v, int) { return double(v); } };
#define PARTS(V, N) template <> struct Parts<V> { static constexpr int kCount = N; static double At(V v, int i) { return double(v[i]); } };
PARTS(vec2, 2) PARTS(vec3, 3) PARTS(vec4, 4) PARTS(ivec2, 2) PARTS(uvec2, 2) PARTS(uvec4, 4)
template <class V, class E, int N, class... A> V Make(A... a) {
  double all[16];
  int n = 0;
  ([&] { for (int i = 0; i < Parts<A>::kCount; ++i) all[n++] = Parts<A>::At(a, i); }(), ...);
  if (n != 1 && n < N)
    std::abort();
  V v;
  for (int i = 0; i < N; ++i)
    v[i] = E(all[n == 1 ? 0 : i]);
  return v;
}
#define mk_vec2 Make<vec2, float, 2>
#define mk_vec3 Make<vec3, float, 3>
#define mk_vec4 Make<vec4, float, 4>
#define mk_ivec2 Make<ivec2, int, 2>
#define mk_uvec2 Make<uvec2, uint, 2>
#define mk_uvec4 Make<uvec4, uint, 4>

inline float max(float a, float b) { return a > b ? a : b; }
inline float min(float a, float b) { return a < b ? a : b; }
inline uint min(uint a, uint b) { return a < b ? a : b; }
inline int max(int a, int b) { return a > b ? a : b; }
inline int min(int a, int b) { return a < b ? a : b; }
inline float clamp(float v, float a, float b) { return min(max(v, a), b); }
inline int findLSB(uint v) { return v ? std::countr_zero(v) : -1; }
inline int findMSB(uint v) { return v ? 31 - std::countl_zero(v) : -1; }
inline int bitCount(uint v) { return std::popcount(v); }
inline uint atomicAdd(uint &at, uint v) { const uint old = at; at += v; return old; }
using std::abs;
inline bool all(uvec2 v) { return v[0] && v[1]; }
inline bool any(uvec2 v) { return v[0] || v[1]; }
inline uvec2 lessThan(uvec2 a, uvec2 b) { return {a[0] < b[0], a[1] < b[1]}; }
inline uvec2 greaterThanEqual(uvec2 a, uvec2 b) { return {a[0] >= b[0], a[1] >= b[1]}; }
inline uvec2 equal(uvec2 a, uvec2 b) { return {a[0] == b[0], a[1] == b[1]}; }

struct Texture {
  int w = 0, h = 0;
  std::vector<vec4> texels;
  std::vector<uint> bits;  // (of the edges)
  vec4 At(int x, int y) const { return texels[size_t(std::clamp(y, 0, h - 1) * w + std::clamp(x, 0, w - 1))]; }
};
typedef const Texture *sampler2D;
typedef const Texture *usampler2D;
inline int g_reads;
inline bool g_outside;  // a thread beyond the cells (a group of them reaches past the end): it reads what it likes, which the hardware clamps
// (gathers must lie well between the texels: the console's filter has 8 bits for the place)
inline void Corner(const Texture *t, vec2 p, int &x, int &y) {
  const float fx = p.x * float(t->w) - 0.5f, fy = p.y * float(t->h) - 0.5f;
  x = int(std::floor(fx)), y = int(std::floor(fy));
  const float dx = fx - float(x), dy = fy - float(y);
  if (dx < 0.2f || dx > 0.8f || dy < 0.2f || dy > 0.8f)
    std::printf("a gather on the edge between texels: %f %f\n", dx, dy), std::exit(1);
}
inline vec4 textureGatherOffset(sampler2D t, vec2 p, ivec2 o, int c) {
  int x, y;
  Corner(t, p, x, y), x += o.x, y += o.y, ++g_reads;
  return {t->At(x, y + 1)[c], t->At(x + 1, y + 1)[c], t->At(x + 1, y)[c], t->At(x, y)[c]};
}
inline uint EdgesAt(usampler2D t, int x, int y) {
  if (g_outside)
    return 0xFFFFFFFFu;
  if (x < 0 || y < 0 || x >= t->w || y >= t->h)
    std::printf("a read past the edges: %d %d\n", x, y), std::exit(1);
  return t->bits[size_t(y * t->w + x)];
}
inline uvec4 textureGather(usampler2D t, vec2 p) {
  int x, y;
  Corner(t, p, x, y), ++g_reads;
  return {EdgesAt(t, x, y + 1), EdgesAt(t, x + 1, y + 1), EdgesAt(t, x + 1, y), EdgesAt(t, x, y)};
}
struct Fetched { uint x; };
inline Fetched FetchEdges(usampler2D t, ivec2 p) { ++g_reads; return {EdgesAt(t, p.x, p.y)}; }
inline vec4 texelFetch(sampler2D t, ivec2 p, int) { return t->At(p.x, p.y); }
inline bool g_point;  // the sampler that is bound: point (the edges'), else linear
inline vec4 textureLod(sampler2D t, vec2 p, float) {  // clamped
  if (g_point) {
    ++g_reads;
    return t->At(int(std::floor(p.x * float(t->w))), int(std::floor(p.y * float(t->h))));
  }
  const float fx = p.x * float(t->w) - 0.5f, fy = p.y * float(t->h) - 0.5f;
  const int x = int(std::floor(fx)), y = int(std::floor(fy));
  const float a = fx - float(x), b = fy - float(y);
  ++g_reads;
  return (t->At(x, y) * (1 - a) + t->At(x + 1, y) * a) * (1 - b) + (t->At(x, y + 1) * (1 - a) + t->At(x + 1, y + 1) * a) * b;
}
inline vec4 textureLodOffset(sampler2D t, vec2 p, float l, ivec2 o) { return textureLod(t, p + vec2{float(o.x) / float(t->w), float(o.y) / float(t->h)}, l); }

// The buffer's words behind its head: any place outside of it ends the test.
// 16-bit floats, of numbers from 0 on (rounded to the nearest, ties to even)
inline float HalfOf(float f) {
  if (f <= 0)
    return 0;
  int e;
  std::frexp(f, &e);
  const float step = std::ldexp(1.0f, std::max(e, -13) - 11);
  return std::nearbyint(f / step) * step;
}
inline uint HalfBits(float f) {
  f = HalfOf(f);
  if (f < std::ldexp(1.0f, -14))
    return uint(f * std::ldexp(1.0f, 24));
  int e;
  const float m = std::frexp(f, &e);
  return uint(e + 14) << 10 | uint((m * 2 - 1) * 1024);
}
inline float OfHalfBits(uint h) {
  return h >> 10 ? std::ldexp(1.0f + float(h & 1023u) / 1024.0f, int(h >> 10) - 15) : std::ldexp(float(h), -24);
}
inline uint packHalf2x16(vec2 v) { return HalfBits(v[0]) | HalfBits(v[1]) << 16; }
inline vec2 unpackHalf2x16(uint w) { return {OfHalfBits(w & 0xFFFFu), OfHalfBits(w >> 16)}; }

struct Words {
  uint *words = nullptr;
  size_t count = 0;
  uint &operator[](uint i) const {
    if (i >= count)
      std::printf("a place behind the buffer: word %u of %zu\n", i, count), std::exit(1);
    return words[i];
  }
};

typedef Texture *uimage2D;
inline void imageStore(uimage2D t, ivec2 p, uvec4 v) {  // (a store outside of an image does nothing)
  if (p.x >= 0 && p.y >= 0 && p.x < t->w && p.y < t->h)
    t->bits[size_t(p.y * t->w + p.x)] = v[0];
}

inline uvec2 gl_GlobalInvocationID, gl_WorkGroupID, gl_LocalInvocationID;
inline uint gl_LocalInvocationIndex;
inline bool g_first_half;  // of a compute shader with a barrier: all of the group stop there, then each goes over it again and on
inline float gl_PointSize;
inline vec4 gl_FragCoord, gl_Position;
inline int gl_VertexID;
inline bool g_discarded;
