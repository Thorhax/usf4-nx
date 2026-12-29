// Port 1175 (mf2_nx): render/draw_cover_rule.h. Vertex shader containers put together here (as Direct3D lays them out), their
// position read and run, and CoverRefusal against a rasterizer: whatever it says covers the target must leave no pixel out,
// also with the GPU's roundings at their worst.
//   clang++ -std=c++20 -O2 -I app/src/renut_engine/gpu tools/tests/draw_cover_rule_test.cpp
#include <array>
#include <cstdio>
#include <functional>
#include <random>

#include "../../app/thirdparty/plume/plume_deko3d_alpha_const.h"
#include "render/draw_cover_rule.h"
#include "xenos_words.h"

using namespace renut::gpu;

static int fails = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAILED line %d: %s\n", __LINE__, #c); ++fails; } } while (0)

using Constants = std::function<bool(uint32_t, float *)>;
static bool NoConstant(uint32_t, float *) { return false; }
static bool Run(const PositionProgram &p, std::array<float, 4> in, const Constants &constant, CoverVertex &v) {
  return EvalPosition(p, [&](uint32_t usage, uint32_t index, float *f) {
    if (usage != 0 || index != 0)
      return false;
    std::copy(in.begin(), in.end(), f);
    return true;
  }, constant, v.p, v.inputs);
}
static bool Is(const CoverVertex &v, float x, float y, float z, float w, float slack = 0.0f) {
  const float want[4] = {x, y, z, w};
  for (int i = 0; i < 4; ++i)
    if (!(std::fabs(v.p[i].v - want[i]) <= v.p[i].err) || !(v.p[i].err <= slack))
      return false;
  return true;
}

static void Shaders() {
  const Src r0{0}, r1{1};
  const auto mov = [](uint32_t dst, uint32_t mask, Src s, bool e) { return Alu(cover::kMax, dst, mask, s, s, {0}, e); };
  CoverVertex v;
  {  // the position passed through, beside an interpolator whose fetch it does not need
    const auto c = Container({{Fetch(1, kFetchXyzw), true, 0, 0}, {Fetch(0, kFetchXyzw), true, 5, 0},
                              {mov(62, 15, r1, true), false}, {mov(0, 15, r0, true), false}});
    const auto p = ScanPositionProgram(c.data());
    CHECK(p && p->code.size() == 2);
    CHECK(p && Run(*p, {-1, 1, 0.25f, 1}, NoConstant, v) && Is(v, -1, 1, 0.25f, 1));
  }
  {  // x, y with z and w from the export's constants: vector .xy, z 0 (the relative bit), w 1 (both masks)
    Words w = mov(62, 0xB, r1, true);
    w[0] |= 1u << 14 | 8u << 20;
    const auto c = Container({{Fetch(1, kFetchXyzw), true, 0, 0}, {w, false}});
    const auto p = ScanPositionProgram(c.data());
    CHECK(p && Run(*p, {-1, 1, 7, 7}, NoConstant, v) && Is(v, -1, 1, 0, 1));
  }
  {  // the matrix in c4..c7: columns by mad, and by dp4
    const float m[4][4] = {{2.0f / 1280, 0, 0, 0}, {0, -2.0f / 720, 0, 0}, {0, 0, 1, 0}, {-1, 1, 0, 1}};
    const auto columns = Container({{Fetch(0, kFetchXyzw), true, 0, 0},
                                    {Alu(cover::kMul, 1, 15, {0, true, Swz(0, 0, 0, 0)}, {4, false}), false},
                                    {Alu(cover::kMad, 1, 15, {0, true, Swz(1, 1, 1, 1)}, {5, false}, r1), false},
                                    {Alu(cover::kMad, 1, 15, {0, true, Swz(2, 2, 2, 2)}, {6, false}, r1), false},
                                    {Alu(cover::kMad, 62, 15, {0, true, Swz(3, 3, 3, 3)}, {7, false}, r1, true), false}});
    const auto p = ScanPositionProgram(columns.data());
    const auto by_column = [&](uint32_t r, float *f) {
      if (r < 4 || r > 7)
        return false;
      std::copy(m[r - 4], m[r - 4] + 4, f);
      return true;
    };
    CHECK(p && p->code.size() == 5);
    CHECK(p && Run(*p, {1280, 0, 0.5f, 1}, by_column, v) && Is(v, 1, 1, 0.5f, 1, 1e-6f));
    CHECK(v.p[3].err == 0.0f && v.p[2].err == 0.0f);  // w and z have no rounding in them
    std::vector<Code> rows{{Fetch(0, kFetchXyzw), true, 0, 0}};
    for (uint32_t i = 0; i < 4; ++i)
      rows.push_back({Alu(cover::kDp4, 62, 1u << i, r0, {4 + i, false}, {0}, true), false});
    const auto q = ScanPositionProgram(Container(rows).data());
    const auto by_row = [&](uint32_t r, float *f) {
      if (r < 4 || r > 7)
        return false;
      for (int k = 0; k < 4; ++k)
        f[k] = m[k][r - 4];
      return true;
    };
    CHECK(q && Run(*q, {0, 720, 0.5f, 1}, by_row, v) && Is(v, -1, -1, 0.5f, 1, 3e-6f));
    CHECK(v.p[3].err == 0.0f);
    CHECK(q && Run(*q, {0, 720, 0.5f, 1}, NoConstant, v) && !std::isfinite(v.p[0].err));  // a constant nobody knows
  }
  {  // a literal, the scalar unit and its previous result: x = p.x * 2 - 1, y = -(p.y * 2 - 1)
    const auto c = Container({{Fetch(2, kFetchXy01), true, 0, 0},
                              // vector: r1.zw = r2.zw; scalar: ps = r2.x * c9.y? no: r2.w * ... kept simple: ps = r2.x + r2.x
                              {Alu(cover::kMax, 1, 0xC, {2}, {2}, {2, true, Swz(0, 0, 0, 0)}, false, cover::kAdds, 1, 0), false},
                              {Alu(cover::kMax, 1, 0, {2}, {2}, {9, false, Swz(0, 0, 0, 1)}, false, cover::kAddsPrev, 1, 1), false},
                              {Alu(cover::kMad, 1, 2, {2, true, kXyzw, true}, {9, false, Swz(0, 0, 0, 0)}, {9, false, Swz(2, 2, 2, 2)}), false},
                              {mov(62, 15, {1}, true), false}},
                             {{9, {2, -1, 1, 0}}});
    const auto p = ScanPositionProgram(c.data());
    CHECK(p && p->literals.size() == 1 && p->code.size() == 5);
    CHECK(p && Run(*p, {1, 0, 9, 9}, NoConstant, v) && Is(v, 1, 1, 0, 1));
    CHECK(p && Run(*p, {0, 1, 9, 9}, NoConstant, v) && Is(v, -1, -1, 0, 1));
  }
  // What must be refused.
  const Code fetch{Fetch(1, kFetchXyzw), true, 0, 0}, out{mov(62, 15, r1, true), false};
  CHECK(ScanPositionProgram(Container({fetch, out}).data()));
  CHECK(!ScanPositionProgram(nullptr));
  CHECK(!ScanPositionProgram(Container({fetch, out}, {}, 1, 0x102A1100u).data()));       // a pixel shader
  CHECK(!ScanPositionProgram(Container({fetch, out}, {}, 1, 0x102A0E01u).data()));       // an old container
  CHECK(!ScanPositionProgram(Container({fetch, out}, {}, 1, 0x102A1101u, 0).data()));    // linked by register
  const std::vector<Code> longer{fetch, fetch, fetch, fetch, fetch, fetch, out};
  CHECK(ScanPositionProgram(Container(longer).data()));
  for (uint32_t op : {3u, 5u, 7u, 9u, 11u, 13u})
    CHECK(!ScanPositionProgram(Container(longer, {}, op).data()));                      // branches, loops, calls
  CHECK(!ScanPositionProgram(Container({{Fetch(1, kFetchXyzw), true}, out}).data()));    // an element not declared
  CHECK(!ScanPositionProgram(Container({{mov(0, 1, r1, false), false}, fetch, out}).data()));  // the index computed
  CHECK(!ScanPositionProgram(Container({fetch, out, {mov(63, 4, r1, true), false}}).data()));  // may kill the vertex
  CHECK(!ScanPositionProgram(Container({fetch}).data()));                                // no position
  {
    Words w = mov(62, 15, r1, true);
    w[1] |= 1u << 28;
    CHECK(!ScanPositionProgram(Container({fetch, {w, false}}).data()));  // predicated
    w = Alu(cover::kMul, 62, 15, r1, {4, false}, {0}, true);
    w[1] |= 1u << 30;
    CHECK(!ScanPositionProgram(Container({fetch, {w, false}}).data()));  // c[a0 + 4]
    CHECK(!ScanPositionProgram(Container({fetch, {Alu(8, 62, 15, r1, r1, {0}, true), false}}).data()));  // frc
    CHECK(!ScanPositionProgram(Container({fetch, {Alu(cover::kMax, 62, 7, r1, r1, r1, true, 19, 0, 8), false}}).data()));  // rcp
    // the same beside the position: not its business
    CHECK(ScanPositionProgram(Container({fetch, {Alu(cover::kMax, 2, 15, r1, r1, r1, false, 19, 3, 8), false}, out}).data()));
  }
  // Any damaged container: refused or read, never past its end (run under a sanitizer to see).
  std::mt19937 rng(7);
  const auto good = Container(longer, {{9, {2, -1, 1, 0}}});
  for (int i = 0; i < 20000; ++i) {
    auto bad = good;
    for (int k = 0; k < 1 + int(rng() % 4); ++k) {
      const size_t at = rng() % bad.size();
      if (at >= 4 && at < 12)
        continue;  // (the sizes are the container's own: the caller made the copy by them)
      bad[at] = uint8_t(rng());
    }
    if (const auto p = ScanPositionProgram(bad.data()))
      Run(*p, {1, 2, 3, 4}, NoConstant, v);
  }
}

// Every pixel centre the triangles hold, by the top-left rule, positions snapped to 1/256.
static int Missed(const std::vector<std::array<std::array<double, 2>, 3>> &tris, int w, int h) {
  std::vector<uint8_t> hit(size_t(w) * h, 0);
  for (const auto &t : tris) {
    int64_t x[3], y[3];
    for (int i = 0; i < 3; ++i) {
      x[i] = int64_t(std::llround(t[i][0] * 256.0));
      y[i] = int64_t(std::llround(t[i][1] * 256.0));
    }
    int64_t area = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0]);
    if (area == 0)
      continue;
    if (area < 0) {
      std::swap(x[1], x[2]);
      std::swap(y[1], y[2]);
    }
    for (int py = 0; py < h; ++py)
      for (int px = 0; px < w; ++px) {
        const int64_t cx = px * 256 + 128, cy = py * 256 + 128;
        bool in = true;
        for (int e = 0; e < 3 && in; ++e) {
          const int n = (e + 1) % 3;
          const int64_t dx = x[n] - x[e], dy = y[n] - y[e];
          const int64_t s = dx * (cy - y[e]) - dy * (cx - x[e]);
          in = s > 0 || (s == 0 && (dy < 0 || (dy == 0 && dx > 0)));
        }
        hit[size_t(py) * w + px] |= in;
      }
  }
  int missed = 0;
  for (uint8_t b : hit)
    missed += !b;
  return missed;
}

// Port 1306: one triangle against the same rasterizer: common ones (a right angle somewhere near a corner of the target, the
// two others about twice as far) and any, moved by what the proof allows for.
static void Triangles() {
  std::mt19937 rng(1306);
  const auto real = [&](double lo, double hi) { return lo + (hi - lo) * (double(rng()) / 4294967295.0); };
  int covered = 0, refused = 0, culled = 0, tight = 0;
  for (int run = 0; run < 120000; ++run) {
    CoverView view;
    const int w = 1 + int(rng() % 24), h = 1 + int(rng() % 24);
    view.target[0] = view.scissor[2] = w;
    view.target[1] = view.scissor[3] = h;
    const double shift = rng() % 3 == 0 ? 0.5 : 0.0;
    view.x = view.y = float(shift);
    view.width = float(w);
    view.height = float(h);
    view.screen_space = rng() & 1;
    view.guest[0] = float(w);
    view.guest[1] = float(h);
    if (view.screen_space) {
      view.x = view.y = 0;
      view.offset[0] = view.offset[1] = float(shift);
    }
    double c[3][2];
    const int kind = int(rng() % 8);
    if (kind < 6) {  // the right angle at corner 'q' of the target, moved a little
      const int q = kind < 4 ? 0 : int(rng() & 3);
      const double x0 = q & 1 ? w : 0, y0 = q & 2 ? h : 0, sx = q & 1 ? -1 : 1, sy = q & 2 ? -1 : 1;
      const double far = rng() % 3 == 0 ? real(1.6, 2.4) : 2.0;
      const double mx = rng() % 3 == 0 ? real(-0.6, 0.6) : rng() % 3 == 0 ? (int(rng() % 9) - 4) / 256.0 : 0.0;
      const double my = rng() % 3 == 0 ? real(-0.6, 0.6) : rng() % 3 == 0 ? (int(rng() % 9) - 4) / 256.0 : 0.0;
      const double at[3][2] = {{x0 + mx, y0 + my}, {x0 + mx + sx * far * w, y0 + my}, {x0 + mx, y0 + my + sy * far * h}};
      std::memcpy(c, at, sizeof(c));
      if (rng() % 8 == 0)
        c[rng() % 3][rng() & 1] += real(-0.5, 0.5);
    } else {
      for (auto &p : c) {
        p[0] = real(-3.0 * w, 4.0 * w);
        p[1] = real(-3.0 * h, 4.0 * h);
      }
    }
    if (rng() & 1)
      std::swap(c[1], c[2]);
    if (rng() & 1)
      std::swap(c[0], c[2]);
    view.cull_front = rng() % 8 == 0;
    view.cull_back = rng() % 8 == 0;
    view.front_clockwise = rng() & 1;
    const float err = rng() % 3 == 0 ? float(real(0, view.screen_space ? 7e-3 : 6e-4)) : 0.0f;
    CoverVertex v[6];
    std::array<std::array<double, 2>, 3> at;
    for (int i = 0; i < 3; ++i) {
      const float px = float(c[i][0]), py = float(c[i][1]);
      const float x = view.screen_space ? px : px * 2.0f / float(w) - 1.0f, y = view.screen_space ? py : 1.0f - py * 2.0f / float(h);
      v[i].p[0] = {x, err};
      v[i].p[1] = {y, err};
      v[i].p[2] = {0.0f, 0.0f};
      v[i].p[3] = {1.0f, 0.0f};
      v[i].inputs = uint64_t(i);
      // each corner on its own: off by all the bound allows, in any direction
      const double gx = double(x) + err * real(-1, 1), gy = double(y) + err * real(-1, 1);
      at[i] = view.screen_space ? std::array<double, 2>{gx + shift, gy + shift}
                                : std::array<double, 2>{view.x + (gx + 1) * 0.5 * w, view.y + (1 - gy) * 0.5 * h};
    }
    const int why = CoverRefusal(CoverShape::Triangle, v, view);
    if (why) {
      ++refused;
      culled += why == 5;
      continue;
    }
    ++covered;
    tight += shift == 0.5 && kind < 4;
    const double area = (at[1][0] - at[0][0]) * (at[2][1] - at[0][1]) - (at[2][0] - at[0][0]) * (at[1][1] - at[0][1]);
    const bool front = (area > 0) == view.front_clockwise;
    CHECK(!(front ? view.cull_front : view.cull_back));
    CHECK(Missed({at}, w, h) == 0);
  }
  CHECK(covered > 5000 && refused > 5000 && culled > 100 && tight > 500);
  std::printf("triangles: %d proven (%d with edges on the first centres), %d refused (%d culled)\n", covered, tight, refused, culled);
  for (const auto &[w, h] : {std::pair{1280, 720}, {1920, 1080}, {640, 360}, {320, 180}, {2560, 1440}}) {
    CoverView view;
    view.width = float(w);
    view.height = float(h);
    view.target[0] = view.scissor[2] = w;
    view.target[1] = view.scissor[3] = h;
    CoverVertex v[6];
    const auto set = [&](std::initializer_list<std::array<float, 2>> list, float slack) {
      int i = 0;
      for (const auto &a : list) {
        v[i].p[0] = {a[0], slack};
        v[i].p[1] = {a[1], slack};
        v[i].p[2] = {0, 0};
        v[i++].p[3] = {1, 0};
      }
    };
    for (const float shift : {0.0f, 0.5f}) {
      view.x = view.y = shift;
      set({{-1, 1}, {3, 1}, {-1, -3}}, 1.2e-7f);
      CHECK(CoverRefusal(CoverShape::Triangle, v, view) == 0);
      set({{-1, -3}, {-1, 1}, {3, 1}}, 0);
      CHECK(CoverRefusal(CoverShape::Triangle, v, view) == 0);
      set({{-1, 1}, {1, 1}, {-1, -1}}, 0);  // half of it
      CHECK(CoverRefusal(CoverShape::Triangle, v, view) == 4);
      set({{-1, 1}, {2.9f, 1}, {-1, -2.9f}}, 0);  // the last corner left out
      CHECK(CoverRefusal(CoverShape::Triangle, v, view) == 4);
    }
    view.x = view.y = 0;
    set({{1, -1}, {-3, -1}, {1, 3}}, 0);  // the right angle at the bottom right
    CHECK(CoverRefusal(CoverShape::Triangle, v, view) == 0);
  }
}

static void Covers() {
  std::mt19937 rng(1175);
  const auto real = [&](double lo, double hi) { return lo + (hi - lo) * (double(rng()) / 4294967295.0); };
  int covered = 0, refused = 0, culled = 0;
  for (int run = 0; run < 60000; ++run) {
    CoverView view;
    const int w = 1 + int(rng() % 24), h = 1 + int(rng() % 24);
    view.target[0] = w;
    view.target[1] = h;
    view.scissor[2] = w + int(rng() % 8 == 0) * (int(rng() % 3) - 1);
    view.scissor[3] = h;
    view.scissor[0] = rng() % 16 == 0;
    const double shift = rng() % 3 == 0 ? 0.5 : 0.0;
    view.x = float(shift);
    view.y = float(shift);
    view.width = float(w);
    view.height = float(h);
    view.screen_space = rng() & 1;
    view.guest[0] = float(w);
    view.guest[1] = float(h);
    if (view.screen_space) {
      view.x = view.y = 0;
      view.offset[0] = view.offset[1] = float(shift);
    }
    const CoverShape shape = CoverShape(rng() % 4);
    // the rectangle's edges in pixels: the target's, moved a little or a lot
    double e[4] = {0, 0, double(w), double(h)};
    for (double &x : e) {
      switch (rng() % 8) {
      case 0: x += real(-0.6, 0.6); break;
      case 1: x += real(-3, 3); break;
      case 2: x += (int(rng() % 9) - 4) / 256.0; break;
      case 3: x -= 0.5; break;
      default: break;
      }
    }
    int order[6] = {0, 1, 3, 2, 0, 0};  // corner ids (x bit 0, y bit 1), round the rectangle
    if (shape == CoverShape::Strip) {
      order[2] = 2;
      order[3] = 3;
    } else if (shape == CoverShape::Pair) {
      const int pair[2][6] = {{0, 1, 3, 0, 3, 2}, {0, 1, 2, 2, 1, 3}};
      const int *const from = pair[rng() & 1];
      std::copy(from, from + 6, order);
      if (rng() % 4 == 0)
        std::swap(order[4], order[5]);
    }
    if (rng() % 8 == 0)
      std::swap(order[rng() % 3], order[rng() % 3]);
    if (rng() % 16 == 0)
      order[rng() % 6] = int(rng() % 4);
    view.cull_front = rng() % 8 == 0;
    view.cull_back = rng() % 8 == 0;
    view.front_clockwise = rng() & 1;
    const int count = shape == CoverShape::Rectangle ? 3 : shape == CoverShape::Pair ? 6 : 4;
    CoverVertex v[6];
    double at[6][2];
    const float err = rng() % 3 == 0 ? float(real(0, 2e-6)) : 0.0f;
    for (int i = 0; i < count; ++i) {
      const float px = float(e[order[i] & 1 ? 2 : 0]), py = float(e[order[i] & 2 ? 3 : 1]);
      float x = px, y = py;
      if (!view.screen_space) {
        x = px * 2.0f / float(w) - 1.0f;
        y = 1.0f - py * 2.0f / float(h);
      }
      v[i].p[0] = {x, err};
      v[i].p[1] = {y, err};
      v[i].p[2] = {0.0f, 0.0f};
      v[i].p[3] = {1.0f, 0.0f};
      v[i].inputs = uint64_t(order[i]);
    }
    if (rng() % 32 == 0)
      v[rng() % count].p[rng() & 3] = {0.5f, INFINITY};
    // the GPU's own positions, off by up to what the bound says and its roundings, one result per input
    double wobble[4][2];
    for (auto &a : wobble)
      for (double &b : a)
        b = real(-1, 1);
    for (int i = 0; i < count; ++i) {
      const double x = double(v[i].p[0].v) + err * wobble[order[i]][0], y = double(v[i].p[1].v) + err * wobble[order[i]][1];
      if (view.screen_space) {
        at[i][0] = x + shift;
        at[i][1] = y + shift;
      } else {
        at[i][0] = view.x + (x + 1) * 0.5 * w;
        at[i][1] = view.y + (1 - y) * 0.5 * h;
      }

    }
    const int why = CoverRefusal(shape, v, view);
    if (why) {
      ++refused;
      culled += why == 5;
      continue;
    }
    ++covered;
    std::vector<std::array<std::array<double, 2>, 3>> tris;
    const auto add = [&](int a, int b, int c, bool can_cull) {
      const double area = (at[b][0] - at[a][0]) * (at[c][1] - at[a][1]) - (at[c][0] - at[a][0]) * (at[b][1] - at[a][1]);
      const bool front = (area > 0) == view.front_clockwise;  // y down
      if (can_cull && (front ? view.cull_front : view.cull_back))
        return;
      tris.push_back({{{at[a][0], at[a][1]}, {at[b][0], at[b][1]}, {at[c][0], at[c][1]}}});
    };
    if (shape == CoverShape::Rectangle) {
      add(0, 1, 2, false);
      // the fourth corner faces the one whose id is the other two's opposite
      int m = 0;
      for (int i = 0; i < 3; ++i)
        if ((order[(i + 1) % 3] ^ order[(i + 2) % 3]) == 3)
          m = i;
      const int a = (m + 1) % 3, b = (m + 2) % 3;
      for (int k = 0; k < 2; ++k)
        at[3][k] = at[a][k] + at[b][k] - at[m][k];
      add(a, 3, b, false);
    } else {
      add(0, 1, 2, true);
      shape == CoverShape::Fan ? add(0, 2, 3, true) : shape == CoverShape::Strip ? add(2, 1, 3, true) : add(3, 4, 5, true);
    }
    CHECK(Missed(tris, w, h) == 0);
    CHECK(view.scissor[0] <= 0 && view.scissor[2] >= w);
  }
  CHECK(covered > 5000 && refused > 5000 && culled > 100);
  std::printf("cover: %d proven, %d refused (%d culled)\n", covered, refused, culled);

  // The common passes at real sizes, none refused.
  for (const auto &[w, h] : {std::pair{1280, 720}, {1920, 1080}, {640, 360}, {320, 180}, {2560, 1440}}) {
    CoverView view;
    view.width = float(w);
    view.height = float(h);
    view.target[0] = view.scissor[2] = w;
    view.target[1] = view.scissor[3] = h;
    CoverVertex v[6];
    const auto set = [&](std::initializer_list<std::array<float, 2>> list, float slack = 0.0f) {
      int i = 0;
      for (const auto &a : list) {
        v[i].p[0] = {a[0], slack};
        v[i].p[1] = {a[1], slack};
        v[i].p[2] = {0, 0};
        v[i].p[3] = {1, 0};
        uint64_t bits;
        std::memcpy(&bits, a.data(), 8);
        v[i++].inputs = bits;
      }
    };
    set({{-1, 1}, {1, 1}, {-1, -1}});
    CHECK(CoverRefusal(CoverShape::Rectangle, v, view) == 0);
    const float hx = 1.0f / float(w), hy = 1.0f / float(h);  // Direct3D 9's half pixel, and the viewport's own
    view.x = view.y = 0.5f;
    set({{-1 - hx, 1 + hy}, {1 - hx, 1 + hy}, {1 - hx, -1 + hy}, {-1 - hx, -1 + hy}}, 1.2e-7f);
    CHECK(CoverRefusal(CoverShape::Fan, v, view) == 0);
    set({{-1, 1}, {1, 1}, {-1, -1}, {1, -1}});
    CHECK(CoverRefusal(CoverShape::Strip, v, view) == 0);
    set({{-1, 1}, {1, 1}, {1, -1}, {-1, 1}, {1, -1}, {-1, -1}});
    CHECK(CoverRefusal(CoverShape::Pair, v, view) == 0);
    v[3].inputs ^= 1;  // the diagonal from other data
    CHECK(CoverRefusal(CoverShape::Pair, v, view) == 3);
    set({{-1, 1}, {1, 1}, {1, -1}, {-1, -1}});
    v[2].p[3] = {1, 1e-7f};
    CHECK(CoverRefusal(CoverShape::Fan, v, view) == 2);
    v[2].p[3] = {1, 0};
    v[1].p[2] = {1.0f, 1e-7f};
    CHECK(CoverRefusal(CoverShape::Fan, v, view) == 2);
    view.x = 1.0f;
    v[1].p[2] = {1.0f, 0};
    CHECK(CoverRefusal(CoverShape::Fan, v, view) == 1);
  }
}

static void Restores() {
  const auto mov = [](uint32_t dst, uint32_t mask, Src s, bool e) { return Alu(cover::kMax, dst, mask, s, s, {0}, e); };
  constexpr uint32_t kPixel = 0x102A1100u;
  const std::vector<uint32_t> two = {Link(5, 1, 0), Link(5, 0, 2)};  // TEXCOORD1 in r0, TEXCOORD0 in r2
  const auto pixel = [&](std::vector<Code> code, uint32_t outputs = 1, uint32_t exec = 1) {
    return ScanCopyShader(Container(code, {}, exec, kPixel, 1, two, outputs).data());
  };
  CHECK(pixel({{TexFetch(1, 2, 3), true}, {mov(0, 15, {1}, true), false}}) == 3);
  CHECK(pixel({{TexFetch(2, 2, 0), true}, {mov(0, 15, {2}, true), false}}) == 0);
  CHECK(TexFetch(0, 0, 0)[0] == 0x10000001u && TexFetch(0, 0, 0)[1] == 0x1f1ff688u);  // a compiled shader's words (but for the opcode's bit 19)
  CHECK(pixel({{TexFetch(1, 2, 3, 0, 0x688, 0, 7), true}, {mov(0, 15, {1}, true), false}}) == 3);  // the fetch constant's kernel
  CHECK(pixel({{TexFetch(1, 2, 3, 0, 0x688, 0, 4), true}, {mov(0, 15, {1}, true), false}}) == -1);  // a kernel of its own
  CHECK(pixel({{TexFetch(1, 0, 3), true}, {mov(0, 15, {1}, true), false}}) == -1);  // another coordinate
  CHECK(pixel({{TexFetch(1, 2, 3, 1), true}, {mov(0, 15, {1}, true), false}}) == -1);  // an offset
  CHECK(pixel({{TexFetch(1, 2, 3, 0, 0x688, 4), true}, {mov(0, 15, {1}, true), false}}) == -1);  // a level bias
  CHECK(pixel({{TexFetch(1, 2, 3, 0, 0xA88), true}, {mov(0, 15, {1}, true), false}}) == -1);  // alpha 1
  CHECK(pixel({{TexFetch(1, 2, 3), true}, {mov(0, 7, {1}, true), false}}) == -1);  // no alpha written
  CHECK(pixel({{TexFetch(1, 2, 3), true}, {mov(0, 15, {1}, true), false}}, 3) == -1);  // two outputs
  CHECK(pixel({{TexFetch(1, 2, 3), true}, {mov(0, 15, {1, false}, true), false}}) == -1);  // a constant
  CHECK(pixel({{TexFetch(1, 2, 3), true}, {mov(0, 15, {1, true, Swz(2, 1, 0, 3)}, true), false}}) == -1);
  CHECK(pixel({{TexFetch(1, 2, 3), true}, {mov(0, 15, {1, true, kXyzw, true}, true), false}}) == -1);
  CHECK(pixel({{TexFetch(1, 2, 3), true}, {Alu(cover::kMul, 0, 15, {1}, {4, false}, {0}, true), false}}) == -1);
  CHECK(pixel({{TexFetch(1, 2, 3), true}, {TexFetch(3, 2, 4), true}, {mov(0, 15, {1}, true), false}}) == -1);
  CHECK(pixel({{mov(0, 15, {1}, true), false}}) == -1);
  CHECK(pixel({{TexFetch(1, 2, 3), true}, {mov(3, 15, {1}, false), false}, {mov(0, 15, {1}, true), false}}) == -1);
  CHECK(ScanCopyShader(Container({{TexFetch(1, 2, 3), true}, {mov(0, 15, {1}, true), false}}, {}, 1, kPixel).data()) == -1);  // no TEXCOORD0

  // The coordinate of a vertex shader: its register by the usage, its export run as the position is.
  const auto vs = Container({{Fetch(1, kFetchXyzw), true, 0, 0}, {Fetch(0, kFetchXyzw), true, 5, 0}, {mov(62, 15, {1}, true), false},
                             {Alu(cover::kMad, 1, 15, {0}, {8, false}, {9, false}, true), false}},
                            {}, 1, 0x102A1101u, 1, {Link(5, 1, 0), Link(5, 0, 1)});
  CHECK(InterpolatorRegister(vs.data(), 5, 0) == 1 && InterpolatorRegister(vs.data(), 5, 1) == 0 && InterpolatorRegister(vs.data(), 0, 0) == -1);
  std::shared_ptr<const PositionProgram> uv;
  int8_t copies = -1;
  ScanRestoreShader(vs.data(), false, uv, copies);
  CHECK(uv && uv->exported == 1 && uv->code.size() == 2 && copies == -1);
  CoverValue out[4];
  uint64_t inputs;
  const auto element = [](uint32_t usage, uint32_t, float *f) { return usage == 5 ? (f[0] = 1, f[1] = 0, f[2] = f[3] = 0, true) : false; };
  const auto constants = [](uint32_t r, float *f) { return std::fill(f, f + 4, r == 8 ? 0.5f : 0.25f), true; };
  CHECK(uv && EvalPosition(*uv, element, constants, out, inputs) && out[0].v == 0.75f && out[1].v == 0.25f);

  // Which draws copy texel for texel: sampled at every pixel's centre as the GPU interpolates, the nearest texel and the
  // filter's weights are the pixel's own.
  std::mt19937 rng(1181);
  const auto real = [&](double a, double b) { return std::uniform_real_distribution<double>(a, b)(rng); };
  int yes = 0, no = 0;
  for (int n = 0; n < 40000; ++n) {
    const int w = 1 + int(rng() % 40), h = 1 + int(rng() % 40);
    CoverView view;
    view.width = view.target[0] = view.scissor[2] = w;
    view.height = view.target[1] = view.scissor[3] = h;
    const bool half = rng() & 1;  // the viewport moved by half a pixel, and the coordinates with it or not
    view.x = view.y = half ? 0.5f : 0.0f;
    static constexpr double corner[4][2] = {{0, 0}, {1, 0}, {0, 1}, {1, 1}};
    const CoverShape shape = rng() & 1 ? CoverShape::Rectangle : CoverShape::Strip;
    CoverVertex v[6];
    CoverValue uvs[6][4];
    const int kind = int(rng() % 6);
    const double grow = rng() % 3 ? 0.0 : real(0, 2);
    for (int i = 0; i < 4; ++i) {
      const double x = corner[i][0] * (w + 2 * grow) - grow, y = corner[i][1] * (h + 2 * grow) - grow;
      v[i].p[0] = cover::Exact(float((x - view.x) * 2 / w - 1));
      v[i].p[1] = cover::Exact(float(1 - (y - view.y) * 2 / h));
      double u = x / w, t = y / h;
      if (kind == 1)
        u += 0.5 / w;  // half a texel off
      if (kind == 2)
        t = 1 - t;  // upside down
      if (kind == 3)
        u *= 0.98;  // not the whole texture
      if (kind == 4)
        u += real(-1, 1) / 512 / w;  // near the limit
      uvs[i][0] = {float(u), kind == 5 ? float(real(0, 2e-4)) : 0.0f};
      uvs[i][1] = {float(t), 0.0f};
    }
    if (!CopiesTexelForTexel(shape, v, uvs, view)) {
      ++no;
      CHECK(kind != 0 || w * h == 0);
      continue;
    }
    ++yes;
    // The plane through the first three corners (the rectangle's fourth follows), its error at the worst.
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) {
        const double fx = (x + 0.5 + grow) / (w + 2 * grow), fy = (y + 0.5 + grow) / (h + 2 * grow);
        for (int sign = -1; sign <= 1; sign += 2) {
          const auto at = [&](int i, int c) { return double(uvs[i][c].v) + sign * double(uvs[i][c].err); };
          const double u = at(0, 0) + fx * (at(1, 0) - at(0, 0)) + fy * (at(2, 0) - at(0, 0));
          const double t = at(0, 1) + fx * (at(1, 1) - at(0, 1)) + fy * (at(2, 1) - at(0, 1));
          CHECK(std::floor(u * w) == x && std::floor(t * h) == y);
          CHECK(std::fabs(u * w - 0.5 - x) < 1.0 / 512 && std::fabs(t * h - 0.5 - y) < 1.0 / 512);
        }
      }
  }
  CHECK(yes > 6500 && no > 8000);
  std::printf("restore: %d copies texel for texel, %d refused\n", yes, no);
}

// Port 1537: several quads side by side, moved as the proof allows for, by the same rasterizer: a proven draw misses no pixel; and
// a plain grid is proven. Then the rule of the rows alone against a map of the pixels.
static void Quads() {
  std::mt19937 rng(1537);
  const auto real = [&](double a, double b) { return std::uniform_real_distribution<double>(a, b)(rng); };
  CHECK(CoverCorners(CoverQuads(5)) == 20 && CoverCorners(CoverQuads(8)) == kCoverMost);
  int proven = 0, refused = 0, plain = 0, culled = 0;
  for (int run = 0; run < 40000; ++run) {
    const int w = 2 + int(rng() % 30), h = 2 + int(rng() % 30);
    CoverView view;
    view.width = view.target[0] = view.scissor[2] = w;
    view.height = view.target[1] = view.scissor[3] = h;
    view.cull_back = rng() % 4 == 0;
    view.front_clockwise = rng() & 1;
    const int columns = 1 + int(rng() % 4), rows = 1 + int(rng() % 2), n = columns * rows;
    if (n < 2)
      continue;
    const bool simple = rng() % 3 == 0;  // whole pixels, nothing moved
    double x[5], y[3];
    for (int i = 0; i <= columns; ++i)
      x[i] = simple ? std::floor(double(w) * i / columns) : i == 0 ? 0 : i == columns ? w : real(0, w);
    for (int i = 0; i <= rows; ++i)
      y[i] = simple ? std::floor(double(h) * i / rows) : i == 0 ? 0 : i == rows ? h : real(0, h);
    std::sort(x, x + columns + 1);
    std::sort(y, y + rows + 1);
    CoverVertex v[kCoverMost];
    std::vector<std::array<std::array<double, 2>, 3>> tris;
    std::vector<std::array<double, 2>> at;
    const int turn = int(rng() % 4), skip = !simple && rng() % 6 == 0 ? int(rng() % n) : -1;
    const bool other_way = rng() & 1;
    const double unsure = rng() & 1 ? 0.0 : real(0, 1.0 / 300);  // how far off, in pixels, the GPU may be
    for (int q = 0; q < n; ++q) {
      const int c = q % columns, r = q / columns;
      double e[4] = {x[c], y[r], x[c + 1], y[r + 1]};
      if (!simple && rng() % 3 == 0)
        e[rng() % 4] += rng() & 1 ? real(-0.7, 0.7) : (int(rng() % 5) - 2) / 256.0;
      if (q == skip)
        e[2] = e[0] + 0.25;
      static constexpr int kRound[4] = {0, 1, 3, 2};
      for (int k = 0; k < 4; ++k) {
        const int id = kRound[((other_way ? 3 - k : k) + turn) & 3];
        const double px = e[id & 1 ? 2 : 0], py = e[id & 2 ? 3 : 1];
        CoverVertex &to = v[4 * q + k];
        to.p[0] = {float(px * 2 / w - 1), float(unsure * 2 / w)};
        to.p[1] = {float(1 - py * 2 / h), float(unsure * 2 / h)};
        to.p[2] = cover::Exact(0.5f);
        to.p[3] = cover::Exact(1.0f);
        at.push_back({(double(to.p[0].v) + 1) * w / 2, (1 - double(to.p[1].v)) * h / 2});
      }
    }
    const auto triangles = [&] {
      tris.clear();
      for (int q = 0; q < n; ++q)
        for (const auto &t : {std::array<int, 3>{0, 1, 2}, std::array<int, 3>{0, 2, 3}})
          tris.push_back({at[4 * q + t[0]], at[4 * q + t[1]], at[4 * q + t[2]]});
    };
    triangles();
    const int why = CoverRefusal(CoverQuads(n), v, view);
    if (why == 0) {
      ++proven;
      CHECK(Missed(tris, w, h) == 0);
      for (auto &c : at)  // every corner of every quad moved by itself (a quad's two triangles have the same ones)
        for (double &d : c)
          d += (rng() & 1 ? 1 : -1) * unsure;
      triangles();
      CHECK(Missed(tris, w, h) == 0);
    } else {
      ++refused;
      culled += why == 5;
    }
    bool room = true;  // (a column of no width is no rectangle)
    for (int i = 0; i < columns; ++i)
      room &= x[i + 1] > x[i];
    for (int i = 0; i < rows; ++i)
      room &= y[i + 1] > y[i];
    if (simple && room && unsure * 1.001 < 1.0 / 257) {
      ++plain;
      const bool clockwise = !other_way;
      CHECK(why == (view.cull_back && clockwise != view.front_clockwise ? 5 : 0));
    }
  }
  CHECK(proven > 8000 && refused > 8000 && plain > 5000 && culled > 500);
  // Beautiful Katamari's kind: five strips of 256.
  CoverView view;
  view.width = view.target[0] = view.scissor[2] = 1280;
  view.height = view.target[1] = view.scissor[3] = 720;
  CoverVertex v[kCoverMost];
  CoverValue uv[kCoverMost][4];
  for (int q = 0; q < 5; ++q)
    for (int k = 0; k < 4; ++k) {
      const double px = 256 * (q + (k == 1 || k == 2)), py = k >= 2 ? 720 : 0;
      v[4 * q + k].p[0] = cover::Exact(float(px / 640 - 1));
      v[4 * q + k].p[1] = cover::Exact(float(1 - py / 360));
      v[4 * q + k].p[2] = cover::Exact(0.0f);
      v[4 * q + k].p[3] = cover::Exact(1.0f);
      uv[4 * q + k][0] = cover::Exact(float(px / 1280));
      uv[4 * q + k][1] = cover::Exact(float(py / 720));
    }
  CHECK(CoverRefusal(CoverQuads(5), v, view) == 0 && CopiesTexelForTexel(CoverQuads(5), v, uv, view));
  uv[18][0].v += 0.001f;  // the last quad's alone
  CHECK(!CopiesTexelForTexel(CoverQuads(5), v, uv, view));
  std::swap(v[17], v[18]);  // a bow tie
  CHECK(CoverRefusal(CoverQuads(5), v, view) == 3);
  std::swap(v[17], v[18]);
  for (int turned = 0; turned < 2; ++turned) {  // a corner off its side, the first side across, then down
    for (int k = 16; k < 20; ++k)
      for (int a = 0; a < 2; ++a) {
        const float was = std::exchange(v[k].p[a].v, v[k].p[a].v * 0.9f);
        CHECK(was == v[k].p[a].v || CoverRefusal(CoverQuads(5), v, view) == 3);
        v[k].p[a].v = was;
      }
    CHECK(CoverRefusal(CoverQuads(5), v, view) == 0);
    std::swap(v[17], v[19]);
  }
  // The same strips as a copy: every corner of every quad must have its own texel (port 1535 exchanges the images then).
  for (int k = 0; k < 20; ++k) {
    float px, py, sx, sy;
    CoverHostPixel(v[k].p, view, px, py, sx, sy);
    uv[k][0] = cover::Exact(px / 1280.0f);
    uv[k][1] = cover::Exact(py / 720.0f);
  }
  CHECK(CopiesTexelForTexel(CoverQuads(5), v, uv, view));
  for (int k = 0; k < 20; ++k)
    for (int a = 0; a < 2; ++a) {
      const CoverValue was = std::exchange(uv[k][a], cover::Exact(uv[k][a].v + 0.5f / 1280.0f));
      CHECK(!CopiesTexelForTexel(CoverQuads(5), v, uv, view));
      uv[k][a] = was;
    }
  v[16].p[3] = cover::Exact(2.0f);
  CHECK(CoverRefusal(CoverQuads(5), v, view) == 2);
  v[16].p[3] = cover::Exact(1.0f);
  CHECK(CoverRefusal(CoverQuads(4), v, view) == 4);  // the last one missing

  // The stencil test by its fields: function, then the operations at a stencil fail, a depth pass and a depth fail; the back's after.
  CHECK(StencilAlwaysPasses(0x00700745u) && StencilKept(0x00700745u));  // Katamari's passes
  for (int run = 0; run < 200000; ++run) {
    uint32_t f[8], dc = rng() & 0x7Eu, at = 8;
    for (uint32_t &x : f) {
      x = rng() & 1 ? 7 * (&x == f || &x == f + 4) : rng() % 8;
      dc |= x << at;
      at += 3;
    }
    const bool on = rng() & 1, back = rng() & 1;
    dc |= uint32_t(on) | uint32_t(back) << 7;
    bool passes = true, kept = true;
    for (int side = 0; side < (back ? 2 : 1) && on; ++side) {
      passes &= f[4 * side] == 7;
      kept &= !f[4 * side + 1] && !f[4 * side + 2] && !f[4 * side + 3];
    }
    CHECK(StencilAlwaysPasses(dc) == passes && StencilKept(dc) == kept);
  }

  int together = 0;
  for (int run = 0; run < 60000; ++run) {
    const int w = 1 + int(rng() % 9), h = 1 + int(rng() % 9), n = 1 + int(rng() % kCoverQuadsMost);
    CoverCells r[kCoverQuadsMost];
    uint8_t map[9][9] = {};
    for (int i = 0; i < n; ++i) {
      r[i] = {int(rng() % w), int(rng() % h), 0, 0};
      if (rng() & 1)
        r[i].x0 = 0;
      if (rng() & 1)
        r[i].y0 = 0;
      r[i].x1 = rng() & 1 ? w : std::min(w, r[i].x0 + int(rng() % 6));
      r[i].y1 = rng() & 1 ? h : std::min(h, r[i].y0 + int(rng() % 6));
      for (int y = r[i].y0; y < r[i].y1; ++y)
        for (int x = r[i].x0; x < r[i].x1; ++x)
          map[y][x] = 1;
    }
    bool all = true;
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x)
        all &= map[y][x] != 0;
    together += all;
    CHECK(CoverTogether(r, n, w, h) == all);
  }
  CHECK(together > 5000 && together < 55000);
  std::printf("quads: %d proven, %d refused (%d culled), %d plain grids; %d of 60000 sets of cells whole\n", proven, refused, culled, plain,
              together);
}

// Port 1544: AlphaMayDrop for every compare function, enable and alpha to coverage, every reference and range of alphas of a set: true
// exactly when an alpha of the range is one the test drops; for one alpha, what the pipeline's rule (port 1212) says.
static void AlphaTests() {
  const float inf = INFINITY, nan = NAN, denormal = 1e-40f;
  std::vector<float> values = {-inf, -2.0f, -1.0f, -1.0f / 255.0f, 0.0f, -0.0f, 1.0f / 65535.0f, 1.0f / 255.0f, 0.25f, 128.0f / 255.0f, 0.5f,
                               254.0f / 255.0f, 1.0f, 1.5f, 3.0e38f, inf, nan, denormal};
  values.push_back(std::nextafter(0.5f, 0.0f));
  values.push_back(std::nextafter(1.0f, 2.0f));
  const auto plain = [](float v) { return std::isfinite(v) && (v == 0.0f || std::fabs(v) >= 1.17549435e-38f); };
  int drops = 0, keeps = 0, unknown = 0;
  for (uint32_t cc = 0; cc < 32; ++cc) {
    const bool tested = (cc & 8) != 0, coverage = (cc & 16) != 0;
    const uint32_t func = cc & 7;
    const auto passes = [&](float a, float r) {
      switch (func) {
      case 0: return false;
      case 1: return a < r;
      case 2: return a == r;
      case 3: return a <= r;
      case 4: return a > r;
      case 5: return a != r;
      case 6: return a >= r;
      default: return true;
      }
    };
    for (const uint32_t junk : {0u, 0xFFFFFFE0u})
      for (const float r : values) {
        CHECK(AlphaMayDrop(cc | junk, r, {}) == (coverage || (tested && func != 7)));  // nothing known: any test may
        for (const float lo : values)
          for (const float hi : values) {
            const bool may = AlphaMayDrop(cc | junk, r, {lo, hi});
            if (coverage || !tested || func == 7) {
              CHECK(may == coverage);
              continue;
            }
            if (!plain(r) || !plain(lo) || !plain(hi) || !(lo <= hi)) {
              CHECK(may);
              ++unknown;
              continue;
            }
            bool dropped = false;
            for (const float a : {lo, hi, r, lo + (hi - lo) * 0.5f, lo + (hi - lo) * 0.25f, std::nextafter(r, inf), std::nextafter(r, -inf)})
              dropped |= a >= lo && a <= hi && !passes(a, r);
            CHECK(may == dropped);
            ++(may ? drops : keeps);
            if (lo == hi)
              CHECK(may == !plume::Deko3DAlphaPasses(func, lo, r));
          }
      }
  }
  // The passes this is for: "greater" than a reference below 1 with an alpha of 1; a copy of a texture whose alpha is anything.
  CHECK(!AlphaMayDrop(0xC, 0.0f, {1.0f, 1.0f}) && !AlphaMayDrop(0xC, 254.0f / 255.0f, {1.0f, 1.0f}) && AlphaMayDrop(0xC, 1.0f, {1.0f, 1.0f}));
  CHECK(AlphaMayDrop(0xC, 0.0f, {0.0f, 1.0f}) && !AlphaMayDrop(0xE, 0.0f, {0.0f, 1.0f}) && !AlphaMayDrop(0xB, 1.0f, {0.0f, 1.0f}));
  CHECK(drops > 10000 && keeps > 5000);
  std::printf("alpha tests: %d may drop a pixel, %d drop none, %d with a number nobody can go by\n", drops, keeps, unknown);
}

// Port 1740: KeptCorners gives what EvalPosition gives, whatever changes between two draws, and gives a kept answer when nothing did.
static void Kept() {
  const Src r0{0}, r1{1};
  const auto mov = [](uint32_t dst, uint32_t mask, Src s, bool e) { return Alu(cover::kMax, dst, mask, s, s, {0}, e); };
  std::vector<std::shared_ptr<const PositionProgram>> programs;
  const auto add = [&](const std::vector<uint8_t> &c) {
    const auto p = ScanPositionProgram(c.data());
    CHECK(p != nullptr);
    if (p)
      programs.push_back(p);
  };
  add(Container({{Fetch(1, kFetchXyzw), true, 0, 0}, {mov(62, 15, r1, true), false}}));
  add(Container({{Fetch(1, kFetchXyzw), true, 0, 0}, {Alu(cover::kMad, 62, 15, r1, {8, false}, {9, false}, true), false}}));
  add(Container({{Fetch(1, kFetchXyzw), true, 0, 0}, {Fetch(0, kFetchXyzw), true, 5, 0},
                 {Alu(cover::kMad, 62, 15, r1, {20, false}, r0, true), false}}));
  add(Container({{Fetch(1, kFetchXyzw), true, 0, 0}, {Alu(cover::kMad, 62, 15, r1, {8, false}, {9, false}, true), false}}));  // the second's twin
  KeptCorners kept;
  std::mt19937 rng(1740);
  float at[KeptCorners::kCorners + 4][6][4] = {}, constants[32][4] = {};
  int refused = 0;
  for (int n = 0; n < 200000; ++n) {
    if (const uint32_t what = rng() % 8; what < 3)
      at[rng() % 6][rng() % 6][rng() % 4] = float(int(rng() % 9) - 4) * 0.37f;
    else if (what == 3)
      constants[rng() % 2 ? 8 + rng() % 2 : rng() % 32][rng() % 4] = float(int(rng() % 5) - 2) * 0.1f;
    else if (what == 4 && n % 64 == 4)
      constants[8][rng() % 4] = rng() & 1 ? NAN : -0.0f;
    const auto &p = programs[rng() % programs.size()];
    const uint32_t corners = rng() % 16 ? 3 + rng() % 2 : 1 + rng() % (KeptCorners::kCorners + 4);
    const uint32_t bad = rng() % 64 ? ~0u : rng() % corners;  // a corner whose vertex is past its buffer
    const auto fetch = [&](uint32_t c, uint32_t usage, uint32_t, float *f) {
      return c != bad && (std::copy(at[c][usage], at[c][usage] + 4, f), true);
    };
    const auto constant = [&](uint32_t r, float *f) { return r < 32 && (std::copy(constants[r], constants[r] + 4, f), true); };
    CoverVertex v[KeptCorners::kCorners + 4], want[KeptCorners::kCorners + 4];
    bool known = true;
    for (uint32_t c = 0; known && c < corners; ++c)
      known = EvalPosition(*p, [&](uint32_t u, uint32_t i, float *f) { return fetch(c, u, i, f); }, constant, want[c].p, want[c].inputs);
    const uint64_t kept_before = kept.kept;
    const bool on = rng() % 32 != 0, check = rng() % 16 == 0;
    CHECK(kept.Run(p, corners, fetch, constant, v, on, check) == known);
    refused += !known;
    if (known)
      for (uint32_t c = 0; c < corners; ++c)
        CHECK(std::memcmp(&v[c], &want[c], sizeof(CoverVertex)) == 0);
    CHECK(on || kept.kept == kept_before);
    if (known && corners <= KeptCorners::kCorners) {  // the same draw again: a kept answer
      kept.Run(p, corners, fetch, constant, v, true, false);
      const uint64_t before = kept.kept;
      CHECK(kept.Run(p, corners, fetch, constant, v, true, false) && kept.kept == before + 1);
      CHECK(std::memcmp(v, want, corners * sizeof(CoverVertex)) == 0);
    }
  }
  CHECK(kept.differ == 0 && refused > 1000 && kept.kept > 200000);
}

int main() {
  AlphaTests();
  Kept();
  Shaders();
  Covers();
  Quads();
  Triangles();
  Restores();
  std::printf(fails ? "%d checks failed\n" : "draw_cover_rule_test: all passed\n", fails);
  return fails ? 1 : 0;
}
