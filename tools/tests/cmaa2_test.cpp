// Ports 2060 to 2069 (CMAA2): cmaa2_test.py puts the shaders' text before this. The four passes on made pictures, against Intel's algorithm written out pixel by
// pixel: the edges bit for bit, the shapes one for one, the colours within a rounding.
#include <map>
#include <tuple>

#include "../../app/src/renut_engine/gpu/render/cmaa2_rules.h"

namespace {
using renut::gpu::cmaa2::Constants;
using renut::gpu::cmaa2::Sizes;

uint32_t g_seed = 1;
uint32_t Random() { return g_seed = g_seed * 1664525u + 1013904223u, g_seed >> 8; }
float Unit() { return float(Random() % 65536) / 65535.0f; }

struct Picture {
  int w, h;
  std::vector<vec4> texels;
  vec4 &At(int x, int y) { return texels[size_t(y * w + x)]; }
};
// Polygons' sides, thin lines, letters' noise and slow changes: all that makes corners, arms of every length and both kinds of Z.
Picture Made(int w, int h) {
  Picture p{w, h, std::vector<vec4>(size_t(w * h))};
  const vec4 low{Unit() * 0.5f, Unit() * 0.5f, Unit(), 1}, tilt{Unit() * 0.004f, Unit() * 0.004f, 0, 0};
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x)
      p.At(x, y) = low + tilt * float(x + y);
  for (int n = 3 + int(Random() % 6); n > 0; --n) {
    const float px = Unit() * float(w), py = Unit() * float(h), slope = (Unit() - 0.5f) * (Random() % 2 ? 0.3f : 3.0f), thick = Random() % 3 ? 1e9f : 1.0f + Unit() * 4.0f;
    const bool stands = Random() % 2;
    const vec4 colour{Unit(), Unit(), Unit(), 1};
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) {
        const float d = stands ? float(x) - px - slope * (float(y) - py) : float(y) - py - slope * (float(x) - px);
        if (d > 0 && d < thick)
          p.At(x, y) = colour;
      }
  }
  if (Random() % 2)
    for (int n = w * h / 60; n > 0; --n)
      p.At(int(Random() % uint32_t(w)), int(Random() % uint32_t(h))) = {Unit(), Unit(), Unit(), 1};
  for (vec4 &c : p.texels)
    for (int i = 0; i < 3; ++i)
      c[i] = std::round(std::clamp(c[i], 0.0f, 1.0f) * 255.0f) / 255.0f;
  return p;
}

// Four areas that meet at a pixel, one of them a pixel ahead of its line: a lying and a standing Z have their middle there, with the same score.
Picture Crossing(int w, int h) {
  Picture p{w, h, std::vector<vec4>(size_t(w * h))};
  const int cx = 12 + int(Random() % uint32_t(w - 24)), cy = 12 + int(Random() % uint32_t(h - 24));
  const float first = 0.05f + Unit() * 0.1f, step = 0.15f + Unit() * 0.1f;
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x) {
      const int area = x < cx && y < cy ? 0 : y < cy || (y == cy && x > cx) ? 1 : x <= cx ? 2 : 3;
      const float c = first + step * float(area == 1 ? 3 : area == 3 ? 1 : area);
      p.At(x, y) = {c, c, c, 1};
    }
  return p;
}
// Long lines that rise or fall by a pixel, both ways round.
Picture Long(int w, int h) {
  Picture p{w, h, std::vector<vec4>(size_t(w * h), vec4{0.2f, 0.3f, 0.25f, 1})};
  const bool stand = Random() % 2;
  for (int k = 0; k < 3; ++k) {
    const int at = 6 + 18 * k, step = 100 + int(Random() % 60), to = Random() % 2 ? 1 : -1;
    const vec4 colour{0.5f + Unit() * 0.5f, 0.5f + Unit() * 0.5f, Unit(), 1};
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x)
        if (const int d = y - at - (x >= step ? to : 0); d >= 0 && d < 9)
          p.At(x, y) = colour;
  }
  if (!stand)
    return p;
  Picture q{h, w, std::vector<vec4>(size_t(w * h))};
  for (int y = 0; y < w; ++y)
    for (int x = 0; x < h; ++x)
      q.At(x, y) = p.At(y, x);
  return q;
}
// Stripes that rise a pixel every few: as many Zs as there can be.
Picture Stripes(int w, int h, int every, int thick, bool stand) {
  Picture p{w, h, std::vector<vec4>(size_t(w * h))};
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x) {
      const int d = stand ? x + y / every : y + x / every;
      const float c = d / thick % 2 ? 0.9f : 0.1f;
      p.At(x, y) = {c, c, c, 1};
    }
  return p;
}

// ---- Intel's, a pixel at a time (CMAA2.hlsl: EdgesColor2x2CS, ProcessCandidatesCS, DeferredColorApply2x2CS at its "high" quality) ----
struct Shape { bool lying, turned; int doubt, left, right; bool operator==(const Shape &) const = default; };
struct Intel {
  int w, h;
  std::vector<uint8_t> edges;  // 1 right, 2 below, 4 left, 8 above
  std::map<std::pair<int, int>, Shape> shapes;
  std::vector<vec4> out;
  std::vector<bool> changed;
  int E(int x, int y, int bit) const { return x < 0 || y < 0 || x >= w || y >= h ? 0 : edges[size_t(y * w + x)] >> bit & 1; }
};
// The score of a Z whose middle is the pixel; 'e' gives an edge by its place along the line and by its kind (0 along right, 1 below, 2 left, 3 above).
template <class Edge> std::pair<float, float> Score(const Edge &e) {
  const float turned = e(0, 0) * e(0, 1) * e(1, 3) * (2.0f + (e(-1, 1) + e(2, 3)) - (e(0, 3) + e(1, 1)) - 0.7f * (e(2, 1) + e(-1, 3) + e(0, 2) + e(1, 0)));
  const float plain = e(0, 0) * e(0, 3) * e(1, 1) * (2.0f + (e(-1, 3) + e(2, 1)) - (e(0, 1) + e(1, 3)) - 0.7f * (e(2, 3) + e(-1, 1) + e(0, 2) + e(1, 0)));
  return {turned, plain};
}
Intel ByIntel(Picture &p) {
  Intel r{p.w, p.h, std::vector<uint8_t>(size_t(p.w * p.h)), {}, p.texels, std::vector<bool>(size_t(p.w * p.h))};
  const int w = p.w, h = p.h;
  const auto luma = [&](int x, int y) { const vec4 c = p.At(std::clamp(x, 0, w - 1), std::clamp(y, 0, h - 1)); return LUMA(c); };
  const auto across = [&](int x, int y) { return std::fabs(luma(x + 1, y) - luma(x, y)); };
  const auto down = [&](int x, int y) { return std::fabs(luma(x, y + 1) - luma(x, y)); };
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x) {
      const float a = across(x, y), d = down(x, y);
      if (x + 1 < w && a - 0.1f * std::max({down(x, y - 1), down(x, y), down(x + 1, y - 1), down(x + 1, y)}) > 0.07f)
        r.edges[size_t(y * w + x)] |= 1, r.edges[size_t(y * w + x + 1)] |= 4;
      if (y + 1 < h && d - 0.1f * std::max({across(x - 1, y), across(x, y), across(x - 1, y + 1), across(x, y + 1)}) > 0.07f)
        r.edges[size_t(y * w + x)] |= 2, r.edges[size_t((y + 1) * w + x)] |= 8;
    }
  std::vector<vec4> sum(size_t(w * h), vec4{0, 0, 0, 0});
  const auto at = [&](int x, int y) { return p.At(std::clamp(x, 0, w - 1), std::clamp(y, 0, h - 1)); };
  const auto add = [&](int x, int y, vec4 c, float weight) {
    if (x < 0 || y < 0 || x >= w || y >= h)
      return;
    c *= weight, c.w = weight;
    sum[size_t(y * w + x)] += c;
  };
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x) {
      const auto e = [&](int dx, int dy, int bit) { return float(r.E(x + dx, y + dy, bit)); };
      const float R = e(0, 0, 0), B = e(0, 0, 1), L = e(0, 0, 2), T = e(0, 0, 3);
      if (!((R + L) * (B + T)))
        continue;
      float fr = R, fb = B, fl = L, ft = T, blur = 0.10f;
      if (R + B + L + T == 2) {
        blur *= 0.75f;
        const float k = 0.9f;
        fr += k * (B * e(0, -1, 0) * (1 - e(-1, 0, 1)) + T * e(0, 1, 0) * (1 - e(-1, 0, 3)));
        fb += k * (L * e(1, 0, 1) * (1 - e(0, -1, 2)) + R * e(-1, 0, 1) * (1 - e(0, -1, 0)));
        fl += k * (T * e(0, 1, 2) * (1 - e(1, 0, 3)) + B * e(0, -1, 2) * (1 - e(1, 0, 1)));
        ft += k * (R * e(-1, 0, 3) * (1 - e(0, 1, 0)) + L * e(1, 0, 3) * (1 - e(0, 1, 2)));
      }
      const float around = e(-1, 0, 2) + e(-1, 0, 1) + e(-1, 0, 3) + e(1, 0, 0) + e(1, 0, 1) + e(1, 0, 3) + e(0, -1, 0) + e(0, -1, 2) + e(0, -1, 3) + e(0, 1, 0) + e(0, 1, 1) + e(0, 1, 2);
      blur *= std::clamp(1.30f - around / 10.0f, 0.0f, 1.0f);
      fr *= blur, fb *= blur, fl *= blur, ft *= blur;
      add(x, y, at(x, y) * (1 - fr - fb - fl - ft) + at(x + 1, y) * fr + at(x, y + 1) * fb + at(x - 1, y) * fl + at(x, y - 1) * ft, 0.8f);

      const auto [ht, hp] = Score([&](int a, int bit) { return e(a, 0, bit); });
      const auto [vt, vp] = Score([&](int a, int bit) { return e(0, -a, (bit + 3) & 3); });  // (a quarter turn: along is up, "below" is right)
      Shape s{true, false, 0, 1, 1};
      float best = std::max(0.0f, std::max(ht, hp));
      s.turned = best > 0 && ht > hp;
      if (std::max(vt, vp) > best)
        best = std::max(vt, vp), s.lying = false, s.turned = vt > vp;
      if (best <= 0)
        continue;
      s.doubt = int(std::floor(std::clamp(4.0f - best, 0.0f, 3.0f)));
      const int sx = s.lying ? 1 : 0, sy = s.lying ? 0 : -1;
      int left_kind = s.lying ? 3 : 2, right_kind = s.lying ? 1 : 0;
      if (s.turned)
        std::swap(left_kind, right_kind);
      for (bool on_left = true, on_right = true;;) {
        on_left = on_left && r.E(x - sx * s.left, y - sy * s.left, left_kind);
        on_right = on_right && r.E(x + sx * (s.right + 1), y + sy * (s.right + 1), right_kind);
        s.left += on_left, s.right += on_right;
        const int longer = on_left || on_right ? std::max(s.left, s.right) : 86;
        if (float(longer) >= std::min(86.0f, 1.25f * float(std::min(s.left, s.right)) - 0.25f))
          break;
      }
      s.left -= s.doubt, s.right -= s.doubt;
      if (s.left + s.right < 5)
        continue;
      r.shapes[{x, y}] = s;
      int dx = s.lying ? 0 : -1, dy = s.lying ? -1 : 0;
      if (s.turned)
        dx = -dx, dy = -dy;
      const float odd_left = 0.22f * float(s.left % 2), odd_right = 0.22f * float(s.right % 2);
      const float damp = std::clamp(float(s.left + s.right - s.doubt) * 0.15f, 0.0f, 1.0f);
      const int from = 1 - (s.left + 1) / 2, to = (s.right + 1) / 2;
      const float step = 1.0f / (float(to - from + 1) - odd_left - odd_right), k = (0.5f - odd_left - float(from)) * step;
      for (int i = from; i <= to; ++i) {
        const float second = i > 0, side = 1 - 2 * second, part = ((step * float(i) + k) * side + second) * damp;
        const int px = x + sx * i, py = y + sy * i;
        add(px, py, at(px, py) * (1 - part) + at(px + dx * int(side), py + dy * int(side)) * part, 1.8f);
      }
    }
  for (size_t i = 0; i < sum.size(); ++i)
    if (sum[i].w > 0) {
      const float a = r.out[i].w;
      r.out[i] = sum[i] / sum[i].w, r.out[i].w = a;
      r.changed[i] = true;
    }
  return r;
}

// ---- The Switch's ----
constexpr uint32_t kGuard = 0xDEADBEEF;
size_t cmaa2_words(const Sizes &z, const Constants &k) {
  const size_t all = z.BufferBytes() / 4;
  if (8 + k.most[3] + 1 + size_t(z.Lines()) > all || k.most[3] != k.most[2] + z.Lines() * 2)
    std::printf("the buffer's size\n"), std::exit(1);
  return all;
}
struct Ours {
  Sizes sizes;
  Constants k;
  std::vector<uint32_t> found;
  Texture edges, sum;
  std::vector<vec4> out;
  std::vector<bool> changed;
  int edge_reads = 0;
};
// A draw of what was found: its rectangles, each pixel's middle inside once. 'per' vertices each.
template <class Vertex, class Pixel> void Draw(Ours &o, const uint32_t *counts, const Vertex &vertex, const Pixel &pixel) {
  constexpr int per = CORNERS;
  if (counts[0] % per || counts[1] != 1 || counts[2] || counts[3])
    std::printf("the draw's numbers: %u %u %u %u\n", counts[0], counts[1], counts[2], counts[3]), std::exit(1);
  for (uint32_t n = 0; n < counts[0]; n += per) {
    vec2 at[per];
    for (int c = 0; c < per; ++c) {
      gl_VertexID = int(n) + c;
      vertex();
      at[c] = {(gl_Position.x + 1) * 0.5f * float(o.sizes.width), (1 - gl_Position.y) * 0.5f * float(o.sizes.height)};
    }
    vec2 low = at[0], high = at[0];
    for (vec2 p : at)
      low = {min(low.x, p.x), min(low.y, p.y)}, high = {max(high.x, p.x), max(high.y, p.y)};
    // (its corners: the four of the rectangle, each triangle with three of them, the second with the two of the first's long side)
    for (int c = 0; c < per; ++c)
      if ((at[c].x != low.x && at[c].x != high.x) || (at[c].y != low.y && at[c].y != high.y))
        std::printf("not a rectangle\n"), std::exit(1);
    const auto side = [&](int a, int b, int c) { return (at[b].x - at[a].x) * (at[c].y - at[a].y) - (at[b].y - at[a].y) * (at[c].x - at[a].x); };
    const float whole = (high.x - low.x) * (high.y - low.y);
    if (std::fabs(std::fabs(side(0, 1, 2)) - whole) > 0.01f * whole || (per == 6 && std::fabs(std::fabs(side(3, 4, 5)) - whole) > 0.01f * whole))
      std::printf("a triangle is not half of its rectangle\n"), std::exit(1);
    for (int y = std::max(0, int(std::floor(low.y))); y < std::min(int(o.sizes.height), int(std::ceil(high.y))); ++y)
      for (int x = std::max(0, int(std::floor(low.x))); x < std::min(int(o.sizes.width), int(std::ceil(high.x))); ++x)
        if (float(x) + 0.5f > low.x && float(x) + 0.5f < high.x && float(y) + 0.5f > low.y && float(y) + 0.5f < high.y) {
          gl_FragCoord = {float(x) + 0.5f, float(y) + 0.5f, 0, 1};
          g_discarded = false;
          pixel(x, y);
        }
  }
}
// A draw of points, one a pixel.
template <class Vertex, class Pixel> void DrawPoints(Ours &o, const uint32_t *counts, const Vertex &vertex, const Pixel &pixel) {
  if (counts[1] != 1 || counts[2] || counts[3])
    std::printf("the draw's numbers: %u %u %u %u\n", counts[0], counts[1], counts[2], counts[3]), std::exit(1);
  for (uint32_t n = 0; n < counts[0]; ++n) {
    gl_VertexID = int(n), gl_PointSize = 0;
    vertex();
    const float fx = (gl_Position.x + 1) * 0.5f * float(o.sizes.width), fy = (1 - gl_Position.y) * 0.5f * float(o.sizes.height);
    const int x = int(std::floor(fx)), y = int(std::floor(fy));
    if (gl_PointSize != 1)
      std::printf("the size of a point\n"), std::exit(1);
    if (n >= o.k.most[0]) {
      if (gl_Position.x <= 1)
        std::printf("a point that was not kept is drawn\n"), std::exit(1);
      continue;
    }
    if (x < 0 || y < 0 || x >= int(o.sizes.width) || y >= int(o.sizes.height) || std::fabs(fx - float(x) - 0.5f) > 0.01f || std::fabs(fy - float(y) - 0.5f) > 0.01f)
      std::printf("a point beside its pixel: %f %f\n", fx, fy), std::exit(1);
    gl_FragCoord = {float(x) + 0.5f, float(y) + 0.5f, 0, 1};
    g_discarded = false;
    pixel(x, y);
  }
}
// The threads of a compute pass over an area, whole groups of 8 x 4.
template <class Thread> void Threads(uint32_t w, uint32_t h, const Thread &thread) {
  for (uint32_t y = 0; y < (h + 3) / 4 * 4; ++y)
    for (uint32_t x = 0; x < (w + 7) / 8 * 8; ++x)
      gl_GlobalInvocationID = {x, y}, thread();
}
// 'points': by the compute passes, the corners as points (port 2065). 'corners': as if there were room for so few of them.
// 'ready': the corners' colours by a compute pass (port 2067). 'halves': the sum in 16-bit floats, as the target holds it.
struct Form {
  bool points = true, ready = true, halves = false, shared = true;  // (shared: port 2068)
  Form(bool p) : points(p), ready(p) {}
  Form(bool p, bool r, bool h, bool s = true) : points(p), ready(r), halves(h), shared(s) {}
};
Ours BySwitch(Picture &p, Form form, uint32_t room = 0, Sizes textures = {}, uint32_t few_corners = 0) {
  Ours o;
  const bool points = form.points;
  if (!SizesOf(uint32_t(p.w), uint32_t(p.h), o.sizes))
    std::printf("the size\n"), std::exit(1);
  const Sizes &z = o.sizes, &all = textures.width ? textures : z;  // (what the textures are made for)
  o.k = ConstantsOf(z, all, points);
  if (room)  // (as if there were room for so few lines)
    o.k.most[1] = room;
  if (few_corners)
    o.k.most[0] = std::min(o.k.most[0], few_corners);
  const size_t words = cmaa2_words(z, o.k);
  o.found.assign(words, kGuard);
  SetConstants(o.k, o.found.data(), words);
  Texture colour{p.w, p.h, p.texels, {}};
  o.edges = {int(all.EdgesWidth()), int(all.EdgesHeight()), {}, std::vector<uint>(size_t(all.EdgesWidth() * all.EdgesHeight()), points ? 0xFFFFFFFFu : 0u)};
  o.sum = {p.w, p.h, std::vector<vec4>(p.texels.size(), vec4{0, 0, 0, 0}), {}};
  if (points) {
    edges_cs::t_colour = &colour, edges_cs::u_edges = &o.edges;
    edges_shared_cs::t_colour = &colour, edges_shared_cs::u_edges = &o.edges;
    if (form.shared) {  // (port 2068: groups of 8 x 4, which share a pixel's brightness)
      for (uint32_t group = 0, across = (z.EdgesWidth() + 7) / 8; group < across * ((z.EdgesHeight() + 3) / 4); ++group) {
        std::fill(std::begin(edges_shared_cs::bright), std::end(edges_shared_cs::bright), NAN);
        for (int half = 0; half < 2; ++half)
          for (uint32_t i = 0; i < 32; ++i) {
            gl_WorkGroupID = {group % across, group / across}, gl_LocalInvocationID = {i % 8, i / 8}, gl_LocalInvocationIndex = i;
            gl_GlobalInvocationID = {group % across * 8 + i % 8, group / across * 4 + i / 8};
            g_first_half = !half, g_reads = 0;
            g_point = true, edges_shared_cs::main_(), g_point = false;
          }
      }
    } else
      Threads(z.EdgesWidth(), z.EdgesHeight(), [&] { g_reads = 0, edges_cs::main_(), o.edge_reads = std::max(o.edge_reads, g_reads); });
    shapes_cs::t_edges = zs_cs::t_edges = &o.edges;
    Threads(z.CellsAcross(), z.CellsDown(), [&] {
      g_outside = gl_GlobalInvocationID[0] >= z.CellsAcross() || gl_GlobalInvocationID[1] >= z.CellsDown();
      shapes_cs::main_(), g_outside = false;
    });
    for (uint32_t i = 0; i < renut::gpu::cmaa2::kZThreads; ++i)
      gl_GlobalInvocationID = {i, 0}, zs_cs::main_();
  } else {
  for (uint32_t y = 1; y <= z.blocks_down; ++y)
    for (uint32_t x = 1; x <= z.blocks_across; ++x) {
      gl_FragCoord = {float(x) + 0.5f, float(y) + 0.5f, 0, 1};
      g_reads = 0;
      edges_ps::t_colour = &colour, edges_ps::main_();
      o.edge_reads = std::max(o.edge_reads, g_reads);
      o.edges.bits[y * all.EdgesWidth() + x] = edges_ps::o_edges;
    }
  shapes_ps::t_edges = &o.edges;
  for (uint32_t y = 0; y < z.CellsDown(); ++y)
    for (uint32_t x = 0; x < z.CellsAcross(); ++x)
      gl_FragCoord = {float(x) + 0.5f, float(y) + 0.5f, 0, 1}, shapes_ps::main_();
  }
  const auto cell = [] { blocks_vs::main_(); };
  const auto line = [] { lines_vs::main_(); };
  const auto corner = [] { corner_vs::main_(); };
  const auto add = [&](int x, int y, vec4 v) {
    vec4 &sum = o.sum.texels[size_t(y * p.w + x)];
    sum += v;
    if (form.halves)
      sum = {HalfOf(sum.x), HalfOf(sum.y), HalfOf(sum.z), HalfOf(sum.w)};
  };
  if (points && form.ready) {
    colours_cs::t_colour = &colour;
    for (uint32_t i = 0; i < renut::gpu::cmaa2::kColourThreads; ++i)
      gl_GlobalInvocationID = {i, 0}, colours_cs::main_();
  } else if (points)
    DrawPoints(o, &o.found[0], corner, [&](int x, int y) {
      corner_ps::i_from = corner_vs::o_from, corner_ps::t_colour = &colour, corner_ps::main_();
      add(x, y, corner_ps::o_sum);
    });
  else
    Draw(o, &o.found[0], cell, [&](int x, int y) {
    simple_ps::i_rows = blocks_vs::o_rows, simple_ps::i_cell = blocks_vs::o_cell, simple_ps::t_colour = &colour, simple_ps::main_();
    if (!g_discarded)
      add(x, y, simple_ps::o_sum);
  });
  Draw(o, &o.found[4], line, [&](int x, int y) {
    line_ps::i_line = lines_vs::o_line, line_ps::i_from = lines_vs::o_from, line_ps::t_colour = &colour, line_ps::main_();
    if (!g_discarded)
      add(x, y, line_ps::o_sum);
  });
  o.out = p.texels, o.changed.resize(p.texels.size());
  const auto apply = [&](int x, int y) {
    apply_ps::t_sum = &o.sum, apply_ps::main_();
    if (g_discarded)
      return;
    const size_t i = size_t(y * p.w + x);
    const float a = o.out[i].w;
    o.out[i] = apply_ps::o_colour, o.out[i].w = a, o.changed[i] = true;
  };
  if (points && form.ready) {
    Draw(o, &o.found[4], line, apply);
    DrawPoints(o, &o.found[0], [] { ready_vs::main_(); }, [&](int x, int y) {
      ready_ps::t_sum = &o.sum, ready_ps::i_colour = ready_vs::o_colour, ready_ps::main_();
      const size_t i = size_t(y * p.w + x);
      const float a = o.out[i].w;
      o.out[i] = ready_ps::o_colour, o.out[i].w = a, o.changed[i] = true;
    });
    return o;
  }
  if (points)
    DrawPoints(o, &o.found[0], corner, apply);
  else
    Draw(o, &o.found[0], cell, apply);
  Draw(o, &o.found[4], line, apply);
  return o;
}
}  // namespace

// Port 2061: when the textures are made again.
bool RoomRight() {
  using renut::gpu::cmaa2::Room;
  bool right = true;
  Room room;
  Sizes s;
  const auto at = [&](uint32_t w, uint32_t h) { right &= SizesOf(w, h, s); return room.MadeAnew(s); };
  const auto is = [&](uint32_t w, uint32_t h) { return room.sizes.width == w && room.sizes.height == h; };
  right &= at(1024, 576) && is(1024, 576) && at(1280, 720) && is(1280, 720);
  for (int n = 0; n < 3000; ++n)  // the dynamic resolution, handheld
    right &= !at(960 + 64 * uint32_t(n / 7 % 6), 540 + 36 * uint32_t(n / 7 % 6)) && is(1280, 720);
  right &= at(1920, 1080) && is(1920, 1080);
  for (int n = 0; n < 2000; ++n)
    right &= !at(n % 500 ? 1280 : 1920, n % 500 ? 720 : 1080);
  int frames = 1;
  at(1920, 1080);
  while (!at(1280, 720) && frames < 5000)
    ++frames;
  right &= frames == int(renut::gpu::cmaa2::kSmallFrames) && is(1280, 720);
  right &= at(1024, 768) && is(1280, 768) && at(4096, 16) && is(4096, 16) && at(1280, 720) && is(1280, 720);
  // (all that a picture asks for is inside what was made for a larger one)
  for (uint32_t w = 16; w < 400; w += 37)
    for (uint32_t h = 16; h < 400; h += 41) {
      Sizes a, b;
      SizesOf(w, h, a), SizesOf(w + h % 7, h + w % 5, b);
      right &= a.EdgesWidth() <= b.EdgesWidth() && a.EdgesHeight() <= b.EdgesHeight() && a.BufferBytes() <= b.BufferBytes();
    }
  Sizes none;
  return right && !SizesOf(15, 720, none) && !SizesOf(1280, 4097, none) && !SizesOf(0, 0, none);
}

int main(int argc, char **argv) {
  if (!RoomRight())
    return std::printf("when the textures are made again: WRONG\n"), 1;
  const int pictures = argc > 1 ? std::atoi(argv[1]) : 40;
  long edges = 0, corners = 0, shapes = 0, wrong_edges = 0, wrong_shapes = 0, wrong_pixels = 0, forms_apart = 0, ready_apart = 0, ready_levels = 0, ready_values = 0, turned[4] = {};
  float worst = 0, ready_worst = 0, halves_worst = 0;
  int reads = 0, longest = 0;
  for (int n = 0; n < pictures; ++n) {
    // (every remainder of four in both directions)
    const int w = 40 + n % 4 + int(Random() % 30) * 4, h = 32 + n / 4 % 4 + int(Random() % 20) * 4;
    // (every eighth long enough for arms past the 86 pixels that are followed, from every place in a block)
    Picture p = n % 6 == 5 ? Crossing(w, h) : n % 8 == 2 ? Long(260 + n % 16 / 4, 60 + n % 7) : Made(w, h);
    Intel a = ByIntel(p);
    // (every other one in a part of larger textures, as while the resolution changes)
    Sizes larger;
    SizesOf(uint32_t(p.w) + n % 23, uint32_t(p.h) + n % 17, larger);
    // the compute passes and the corners as points; and pixel passes with cells, which give the same bits
    const Ours b = BySwitch(p, {true, false, false, n / 2 % 2 == 1}, 0, n % 2 ? larger : Sizes{}), c = BySwitch(p, false, 0, n % 2 ? larger : Sizes{});
    for (size_t i = 0; i < p.texels.size(); ++i)
      forms_apart += b.changed[i] != c.changed[i] || std::memcmp(&b.out[i], &c.out[i], sizeof(vec4));
    // port 2067, with the sum in 16-bit floats, against 2065 so: the picture as it is stored
    const Ours r = BySwitch(p, {true, true, true}, 0, n % 2 ? larger : Sizes{}), q = BySwitch(p, {true, false, true}, 0, n % 2 ? larger : Sizes{});
    for (size_t i = 0; i < p.texels.size(); ++i) {
      ready_apart += r.changed[i] != q.changed[i];
      for (int c1 = 0; c1 < 3; ++c1) {
        ready_worst = std::max(ready_worst, std::fabs(r.out[i][c1] - b.out[i][c1]) * 255.0f), halves_worst = std::max(halves_worst, std::fabs(q.out[i][c1] - b.out[i][c1]) * 255.0f);
        const long d = std::labs(std::lround(r.out[i][c1] * 255.0f) - std::lround(q.out[i][c1] * 255.0f));
        ready_levels += d != 0, ready_apart += d > 1, ready_values += r.changed[i];
      }
    }
    for (uint32_t y = 0; y < b.sizes.EdgesHeight(); ++y)
      for (uint32_t x = 0; x < b.sizes.EdgesWidth(); ++x)
        forms_apart += b.edges.bits[y * uint32_t(b.edges.w) + x] != c.edges.bits[y * uint32_t(c.edges.w) + x] || r.edges.bits[y * uint32_t(r.edges.w) + x] != c.edges.bits[y * uint32_t(c.edges.w) + x];
    reads = std::max(reads, b.edge_reads);
    for (int y = 0; y < p.h; ++y)
      for (int x = 0; x < p.w; ++x) {
        const uint32_t word = b.edges.bits[size_t((y / 4 + 1) * b.edges.w + x / 4 + 1)], bit = uint32_t(y % 4 * 4 + x % 4);
        const uint8_t mine = uint8_t((word >> bit & 1) | (word >> (bit + 16) & 1) << 1), his = a.edges[size_t(y * p.w + x)];
        edges += mine != 0, wrong_edges += mine != (his & 3), corners += (his & 5) && (his & 10);
      }
    std::map<std::pair<int, int>, Shape> found;
    for (uint32_t i = 0; i < std::min(b.found[4] / CORNERS, b.k.most[1]); ++i) {
      const uint32_t at = b.found[8 + b.k.most[2] + i * 2], what = b.found[8 + b.k.most[2] + i * 2 + 1];
      const Shape s{(what >> 18 & 1) != 0, (what >> 19 & 1) != 0, int(what >> 16 & 3), int(what & 255), int(what >> 8 & 255)};
      wrong_shapes += !found.emplace(std::pair{int(at & 0xFFFF), int(at >> 16)}, s).second;
    }
    for (const auto &[at, s] : a.shapes) {
      const auto it = found.find(at);
      wrong_shapes += it == found.end() || !(it->second == s);
      ++turned[s.lying * 2 + s.turned], longest = std::max(longest, std::max(s.left, s.right));
    }
    wrong_shapes += found.size() > a.shapes.size();
    shapes += long(a.shapes.size());
    for (size_t i = 0; i < p.texels.size(); ++i) {
      wrong_pixels += a.changed[i] != b.changed[i] || a.out[i].w != b.out[i].w;
      for (int c = 0; c < 3; ++c)
        worst = max(worst, std::fabs(a.out[i][c] - b.out[i][c]) * 255.0f);
    }
  }
  std::printf("%d pictures: %ld pixels with an edge, %ld with a corner, %ld Zs (%ld %ld standing, %ld %ld lying; an arm of %d at most); wrong: %ld edges, %ld Zs, %ld pixels "
              "changed or not; the colours apart by %.4f levels of 255 at most; %d gathers a block; the two forms: %ld bits of theirs differ\n",
              pictures, edges, corners, shapes, turned[0], turned[1], turned[2], turned[3], longest, wrong_edges, wrong_shapes, wrong_pixels, worst, reads, forms_apart);
  // More Zs than there is room for: those that were kept are right, the others' pixels have Intel's simple shapes alone, and nothing outside the buffer is
  // read or written (Words). Stripes: how many there can be.
  double fullest = 0;
  long left_out = 0;
  bool room_ok = true;
  for (int n = 0; n < (pictures < 16 ? 0 : 40); ++n) {
    const int every = 2 + n % 5, thick = 1 + n / 5 % 4;
    Picture p = Stripes(61 + n % 4, 46 + n % 3, every, thick, n >= 20);
    Intel a = ByIntel(p);
    const bool points = n % 3 != 0;
    Ours whole = BySwitch(p, points);
    // too many corners: those that were kept are drawn, no other pixel than those of all is changed
    if (const uint32_t all_corners = whole.found[0]; points && all_corners > 4) {
      const Ours fewer = BySwitch(p, true, 0, {}, all_corners / 2);
      room_ok &= fewer.found[0] == all_corners;
      for (size_t i = 0; i < p.texels.size(); ++i)
        room_ok &= !fewer.changed[i] || a.changed[i];
    }
    fullest = std::max(fullest, double(whole.found[4] / CORNERS) / whole.sizes.Cells());
    const uint32_t many = uint32_t(a.shapes.size());
    const bool all_looked_at = !points || whole.found[8 + whole.k.most[3]] <= whole.k.most[1];
    room_ok &= all_looked_at ? whole.found[4] / CORNERS == many : whole.found[4] / CORNERS <= many;
    if (many < 4)
      continue;
    for (const uint32_t room : {1u, std::min(many / 2, whole.sizes.Lines()), std::min(many - 1, whole.sizes.Lines())}) {
      Ours b = BySwitch(p, points, room);
      const uint32_t counted = b.found[4] / CORNERS;
      // (the compute passes have as much room for the middles of Zs: past it they are not even looked at)
      const uint32_t middles = points ? b.found[8 + b.k.most[3]] : 0, kept = std::min(counted, room);
      room_ok &= middles > room ? counted <= many && middles >= many : counted == many;
      left_out += long(many - kept);
      for (uint32_t i = 0; i < kept; ++i) {
        const uint32_t at = b.found[8 + b.k.most[2] + i * 2], what = b.found[8 + b.k.most[2] + i * 2 + 1];
        const auto it = a.shapes.find({int(at & 0xFFFF), int(at >> 16)});
        room_ok &= it != a.shapes.end() && it->second == Shape{(what >> 18 & 1) != 0, (what >> 19 & 1) != 0, int(what >> 16 & 3), int(what & 255), int(what >> 8 & 255)};
      }
      for (size_t i = 0; i < p.texels.size(); ++i)
        room_ok &= !b.changed[i] || a.changed[i];
    }
  }
  std::printf("stripes: %.2f Zs a cell at most (there is room for two); %ld left out for want of room, %s\n", fullest, left_out, room_ok ? "the rest right" : "WRONG");
  const bool enough = pictures < 16 || (turned[0] > 20 && turned[1] > 20 && turned[2] > 20 && turned[3] > 20 && longest == 86);
  if (!enough)
    std::printf("the pictures do not ask for enough\n");
  std::printf("the corners' colours ahead: %ld pixels or colours wrong, %ld of %ld stored values one level apart; from the exact sum %.3f levels at most (drawn into the sum: %.3f)\n",
              ready_apart, ready_levels, ready_values, ready_worst, halves_worst);
  if (ready_apart || ready_worst > std::max(halves_worst, 0.15f) || ready_levels * 200 > ready_values)  // (at most one level, and seldom: the last of three roundings is left out)
    return 1;
  return wrong_edges || wrong_shapes || wrong_pixels || forms_apart || worst > 0.02f || !enough || !room_ok;
}
