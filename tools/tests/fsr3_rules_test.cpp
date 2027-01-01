// Ports 1340-1343 (FSR 3.1, 2026-12-27): render/fsr3_rules.h, the temporal upscaler's rules.
//  - the jitter: AMD's Halton sequence, within half a pixel, its mean about 0 over a round, the phases by the scale;
//  - the matrix rule: a perspective view-projection with any world matrix before it is found in both layouts, reversed and
//    infinite depth too; an affine, an orthographic, a zero, a NaN and a random matrix are not;
//  - the camera's motion: the rows take a point of the world to where the frame before had it, for a window that is not the
//    whole target too; the camera is found among moving things, a rolling ball with 150 things on it against 40 pieces of
//    scenery included; nothing known: none;
//  - the depth terms: the view depth in near planes, a finite far end;
//  - the draws that move by themselves among those that only the camera moves, their keys, a skinned shader's bone;
//  - the scene's view among others, the draws of two frames matched in order;
//  - port 1976: a pass told from the next into the same target; when the marks are trusted, and when no more; a thing's row, shifted by the jitter, takes
//    a pixel to where the second draws' shader takes it, and a draw gets the number of its motion;
//  - the start anew, the jitter's rule, the description's parser.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/fsr3_rules_test.cpp -o frt && ./frt
// (as the PC's Windows headers have them)
#define near
#define far
#include "renut_engine/gpu/render/fsr3_rules.h"
#undef near
#undef far

#include <cstdio>
#include <limits>
#include <random>

using namespace renut::gpu::fsr3;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

Mat4 Identity() {
  Mat4 m{};
  for (int i = 0; i < 4; ++i)
    m[i][i] = 1.0;
  return m;
}
Mat4 Turn(double yaw, double pitch, double x, double y, double z) {
  const double cy = std::cos(yaw), sy = std::sin(yaw), cp = std::cos(pitch), sp = std::sin(pitch);
  Mat4 m = Identity();
  m[0] = {cy, sp * sy, cp * sy, x};
  m[1] = {0, cp, -sp, y};
  m[2] = {-sy, sp * cy, cp * cy, z};
  return m;
}
Mat4 Projection(double near_plane, double far_plane, double cot, double aspect) {  // left-handed, depth 0..1
  Mat4 m{};
  m[0][0] = cot / aspect;
  m[1][1] = cot;
  m[2][2] = far_plane / (far_plane - near_plane);
  m[2][3] = -near_plane * far_plane / (far_plane - near_plane);
  m[3][2] = 1.0;
  return m;
}
Mat4 View(double yaw, double pitch, double x, double y, double z) {
  Mat4 v;
  Inverse(Turn(yaw, pitch, x, y, z), v);
  return v;
}
// as the shader's constants hold it: 32 bits
Mat4 Stored(const Mat4 &m, Form form) {
  float r[16];
  for (int i = 0; i < 4; ++i)
    for (int j = 0; j < 4; ++j)
      r[form == Form::kRows ? i * 4 + j : j * 4 + i] = float(m[i][j]);
  return FromRegisters(r, form);
}

}  // namespace

int main() {
  // The jitter.
  {
    Check(JitterPhases(1280, 1920) == 18 && JitterPhases(1280, 1280) == 8 && JitterPhases(640, 1280) == 32, "phases by the scale");
    Check(JitterPhases(0, 1280) == 1 && JitterPhases(1, 100000) == 128, "phases: guarded");
    double mx = 0, my = 0;
    bool in = true, differ = true;
    for (uint32_t i = 0; i < 32; ++i) {
      const auto j = Jitter(i, 32), k = Jitter(i + 32, 32);
      in &= j[0] >= -0.5f && j[0] < 0.5f && j[1] >= -0.5f && j[1] < 0.5f;
      differ &= j == k;
      mx += j[0] / 32, my += j[1] / 32;
    }
    Check(in, "jitter within half a pixel");
    Check(differ, "jitter: the round starts again");
    Check(std::fabs(mx) < 0.04 && std::fabs(my) < 0.04, "jitter: about 0 in the mean");
    Check(Jitter(0, 0) == Jitter(0, 1), "jitter: no phases");
  }
  // The sharpening: the stops, the bound before the pole, the shares (no stronger than AMD's; less where the picture moves).
  {
    Check(std::fabs(SharpenWeight(-0.25, 0.92f) - 1.0941f) < 1e-3f && SharpenWeight(0.0, 0.8f) == 0.8f && SharpenWeight(1.0, 0.8f) == 0.4f,
          "sharpen: stops");
    for (double s : {-1.0, -4.0, -1e9, -std::numeric_limits<double>::infinity(), std::numeric_limits<double>::quiet_NaN()})
      Check(SharpenWeight(s, 0.92f) == 1.1f && 1.0f - 4.0f * 0.1875f * SharpenWeight(s, 0.92f) > 0.17f, "sharpen: ends before the pole");
    Check(SharpenWeight(1e9, 0.92f) == 0.0f, "sharpen: none");
    Check(kMovingShare > 0.5f && kMovingShare < kStillShare && kStillShare <= 1.0f, "sharpen: the shares");
  }
  // The frames of pass 1's buffer: cleared at the first, a lesser number every time, cleared again before the numbers begin anew;
  // a key of an earlier frame is above every key of a later one, and the cleared above all.
  {
    MovedFrame m;
    Check(m.Next() && m.number == MovedFrame::kTop, "moved: cleared at first");
    const auto key = [](uint32_t number, uint32_t half) { return number << 15 | half; };
    bool falls = true, quiet = true;
    for (uint32_t before = m.number; before; before = m.number) {
      quiet = quiet && !m.Next();
      falls = falls && m.number == before - 1 && key(m.number, 0x7BFF) < key(before, 0) && float(m.number) == double(m.number);
    }
    Check(falls && quiet && m.number == 0, "moved: down to 0 without a clear");
    Check(m.Next() && m.number == MovedFrame::kTop && key(m.number, 0x7FFF) < ~0u, "moved: cleared again");
  }
  // Port 1990: the logarithms of the frame before are read only where that frame wrote them, whatever turns them off and on.
  {
    ToneHalves t;
    Check(!t.Frame(0, true, false) && t.Frame(1, true, false) && t.Frame(0, true, false), "tones: from the second frame on");
    Check(!t.Frame(1, false, false) && !t.Frame(0, true, false) && t.Frame(1, true, false), "tones: a frame without them, and the one behind it");
    Check(!t.Frame(0, false, true) && t.Frame(1, true, true), "tones: a cut takes nothing of the frame before");
    std::mt19937 rng(1990);
    ToneHalves r;
    bool held[2] = {}, right = true;
    for (uint32_t i = 0, w = 0; i < 4000; ++i) {
      const bool on = rng() % 4 != 0, fresh = rng() % 9 == 0;
      w ^= rng() % 7 != 0;  // (now and then one half twice: after the original's passes or a frame that failed)
      held[w] = on;
      right = right && r.Frame(w, on, fresh) == (on && (fresh || held[1 - w]));
    }
    Check(right, "tones: any order");
  }
  const double kAspect = 16.0 / 9.0;
  const Mat4 projection = Projection(0.5, 2000.0, 1.7, kAspect);
  // The matrix rule.
  {
    std::mt19937 rng(7);
    std::uniform_real_distribution<double> u(-1.0, 1.0);
    int found = 0, wrong = 0;
    for (int i = 0; i < 2000; ++i) {
      const Mat4 world = Turn(u(rng) * 3, u(rng) * 3, u(rng) * 300, u(rng) * 30, u(rng) * 300);
      const Mat4 view = View(u(rng) * 3, u(rng) * 1.2, u(rng) * 300, u(rng) * 30, u(rng) * 300);
      Mat4 scaled = world;
      const double s = 0.05 + std::fabs(u(rng)) * 4;
      for (int r = 0; r < 3; ++r)
        for (int c = 0; c < 3; ++c)
          scaled[r][c] *= s;
      const Form form = i & 1 ? Form::kRows : Form::kColumns;
      const Mat4 m = Stored(Mul(projection, Mul(view, scaled)), form);
      const Perspective p = PerspectiveOf(m);
      found += p.ok && std::fabs(p.a - 1.00025) < 1e-3 && std::fabs(p.b + 0.500125) < 0.01;
      // its transpose is another matrix: not taken (or the layout could not be told)
      Mat4 t;
      for (int r = 0; r < 4; ++r)
        for (int c = 0; c < 4; ++c)
          t[r][c] = m[c][r];
      wrong += PerspectiveOf(t).ok;
      // a random matrix, an affine one, an orthographic one
      Mat4 any;
      for (auto &row : any)
        for (double &v : row)
          v = u(rng);
      wrong += PerspectiveOf(any).ok;
      wrong += PerspectiveOf(scaled).ok;
      Mat4 ortho = Identity();
      ortho[0][0] = 0.01, ortho[1][1] = 0.02, ortho[2][2] = 0.001;
      wrong += PerspectiveOf(Mul(ortho, Mul(view, world))).ok;
    }
    Check(found == 2000, "matrix: every view-projection found, in both layouts");
    Check(wrong == 0, "matrix: nothing else taken for one");
    Mat4 reversed = projection;
    reversed[2][2] = -0.5 / (2000.0 - 0.5), reversed[2][3] = 0.5 * 2000.0 / (2000.0 - 0.5);
    Check(PerspectiveOf(reversed).ok, "matrix: a reversed depth");
    Mat4 infinite = projection;
    infinite[2][2] = 1.0, infinite[2][3] = -0.5;
    Check(PerspectiveOf(infinite).ok, "matrix: an infinite far plane");
    Mat4 zero{}, nan = projection;
    nan[1][2] = std::numeric_limits<double>::quiet_NaN();
    Check(!PerspectiveOf(zero).ok && !PerspectiveOf(nan).ok && !PerspectiveOf(Identity()).ok, "matrix: zero, NaN, identity");
    Check(!SameProjection(PerspectiveOf(projection), PerspectiveOf(reversed)), "projection: another one");
    Check(SameProjection(PerspectiveOf(projection), PerspectiveOf(Mul(projection, View(1, 0.3, 4, 5, 6)))), "projection: the same");
  }
  // The depth terms.
  const Window whole;
  const Perspective persp = PerspectiveOf(projection);
  const DepthTerms terms = DepthTermsOf(persp, whole, 1.0);
  {
    const auto view_depth = [](const DepthTerms &t, double d) { return t.y / (d - t.x); };
    Check(terms.ok && std::fabs(view_depth(terms, 0.0) - 1.0) < 1e-3, "depth: the near plane is 1");
    Check(std::fabs(view_depth(terms, persp.a + persp.b / 50.0) - 100.0) < 0.5, "depth: in near planes");
    Check(std::fabs(terms.z - 0.025) < 1e-6, "depth: metres");
    Check(DepthTermsOf(persp, whole, 0.0).z > 1e5f, "depth: no unit known");
    Mat4 infinite = projection;
    infinite[2][2] = 1.0, infinite[2][3] = -0.5;
    const DepthTerms i = DepthTermsOf(PerspectiveOf(infinite), whole, 1.0);
    Check(i.ok && view_depth(i, 1.0) > 1e4 && std::isfinite(view_depth(i, 1.0)), "depth: a finite far end");
    Window half;
    half.z0 = 0.5, half.z1 = 1.0;
    const DepthTerms h = DepthTermsOf(persp, half, 1.0);
    Check(h.ok && std::fabs(view_depth(h, 0.5) - 1.0) < 1e-3, "depth: the viewport's depth range");
    Mat4 reversed = projection;
    reversed[2][2] = -0.5 / (2000.0 - 0.5), reversed[2][3] = 0.5 * 2000.0 / (2000.0 - 0.5);
    const DepthTerms r = DepthTermsOf(PerspectiveOf(reversed), whole, 1.0);
    Check(r.ok && r.y > 0.0f && std::fabs(view_depth(r, 1.0) - 1.0) < 1e-3 && view_depth(r, 0.0) > 100.0, "depth: reversed");
    Check(!DepthTermsOf(Perspective{}, whole, 1.0).ok, "depth: no projection");
  }
  // The camera's motion.
  {
    const Mat4 now = Mul(projection, View(0.31, -0.1, 12.2, 3.0, -7.0)), before = Mul(projection, View(0.3, -0.11, 12.0, 3.0, -7.4));
    Window part;
    part.x = 0.25, part.y = 0.1, part.w = 0.5, part.h = 0.8, part.z0 = 0.1, part.z1 = 0.9;
    for (const Window &v : {whole, part}) {
      float rows[12];
      Check(MotionRows(before, now, v, rows), "motion: rows");
      double worst = 0.0;
      std::mt19937 rng(3);
      std::uniform_real_distribution<double> u(-1.0, 1.0);
      for (int i = 0; i < 500; ++i) {
        const double p[4] = {12.0 + u(rng) * 20, 3.0 + u(rng) * 8, 10.0 + (u(rng) + 1) * 60, 1.0};
        const auto at = [&](const Mat4 &m, double out[3]) {
          double c[4] = {};
          for (int r = 0; r < 4; ++r)
            for (int k = 0; k < 4; ++k)
              c[r] += m[r][k] * p[k];
          out[0] = v.x + v.w * (0.5 * c[0] / c[3] + 0.5);
          out[1] = v.y + v.h * (0.5 - 0.5 * c[1] / c[3]);
          out[2] = v.z0 + (v.z1 - v.z0) * c[2] / c[3];
        };
        double a[3], b[3];
        at(now, a), at(before, b);
        const auto m = MotionAt(rows, a[0], a[1], float(a[2]));
        worst = std::max(worst, std::max(std::fabs(a[0] + m[0] - b[0]) * 1280, std::fabs(a[1] + m[1] - b[1]) * 720));
      }
      Check(worst < 0.02, "motion: a point of the world to a fiftieth of a pixel");
    }
    // Scenery, a ball that rolls with a hundred and fifty things stuck to it, people who walk.
    std::mt19937 rng(11);
    std::uniform_real_distribution<double> u(-1.0, 1.0);
    std::vector<Pair> pairs;
    uint64_t mesh = 1;
    const auto add = [&](const Mat4 &world_now, const Mat4 &world_before, bool world = false) {
      Pair p;
      p.now = Stored(Mul(now, world_now), Form::kColumns);
      p.before = Stored(Mul(before, world_before), Form::kColumns);
      p.mesh = mesh++;
      p.world = world;
      pairs.push_back(p);
    };
    const Mat4 ball_now = Turn(0.2, 0.9, 13.0, 1.0, 0.0), ball_before = Turn(0.18, 0.7, 12.8, 1.0, -0.4);
    for (int i = 0; i < 150; ++i) {
      const Mat4 on = Turn(u(rng) * 3, u(rng) * 3, u(rng), u(rng), u(rng));
      add(Mul(ball_now, on), Mul(ball_before, on));
    }
    for (int i = 0; i < 40; ++i) {
      const Mat4 w = Turn(u(rng) * 3, 0, 12 + u(rng) * 80, 0, 30 + u(rng) * 60);
      add(w, w);
    }
    for (int i = 0; i < 12; ++i) {
      const double x = 12 + u(rng) * 40, z = 20 + u(rng) * 30;
      add(Turn(1, 0, x, 0, z), Turn(1.02, 0, x - 0.1 * i, 0, z + 0.05));
    }
    float truth[12];
    MotionRows(before, now, whole, truth);
    Camera c = CameraMotion(pairs, whole, terms, 1280, 720);
    Check(c.ok && c.agree >= 40 && SameMotion(PlacesOf(c.rows, terms, 1280, 720), PlacesOf(truth, terms, 1280, 720), 0.2), "camera: the scenery's motion, not the ball's");
    Check(c.score > c.second, "camera: scores");
    // Scenery in one piece of the world's coordinates: many meshes with the camera's own matrix.
    std::vector<Pair> level(pairs.begin(), pairs.begin() + 150);
    std::swap(level, pairs);
    for (int i = 0; i < 60; ++i)
      add(Identity(), Identity());
    c = CameraMotion(pairs, whole, terms, 1280, 720);
    Check(c.ok && SameMotion(PlacesOf(c.rows, terms, 1280, 720), PlacesOf(truth, terms, 1280, 720), 0.2), "camera: scenery without world matrices");
    // The description's word.
    pairs.resize(150);
    add(Turn(0, 0, 1, 0, 40), Turn(0, 0, 1, 0, 40), true);
    c = CameraMotion(pairs, whole, terms, 1280, 720);
    Check(c.ok && c.agree == 1 && SameMotion(PlacesOf(c.rows, terms, 1280, 720), PlacesOf(truth, terms, 1280, 720), 0.2), "camera: one draw known to stand still");
    Check(!CameraMotion({}, whole, terms, 1280, 720).ok && !CameraMotion(pairs, whole, DepthTerms{}, 1280, 720).ok, "camera: nothing");
    std::vector<Pair> strange(2, pairs[0]);
    strange[1].before = Mat4{};
    strange[0].now = Mat4{};
    Check(!CameraMotion(strange, whole, terms, 1280, 720).ok, "camera: singular matrices");
    float still[12];
    StillRows(still);
    const auto m = MotionAt(still, 0.3, 0.8, 0.5);
    Check(m[0] == 0.0 && m[1] == 0.0, "still: no motion");
  }
  // Two scenes in a frame: the first, until another has half as many draws again for eight frames.
  {
    SceneTurn t;
    int turned = 0;
    for (int i = 0; i < 100; ++i)
      turned += t.Next({300, 5, 0, 0}, 2);
    Check(turned == 0 && t.turn == 0, "turn: the stage, not the Earth of the HUD after it");
    for (int i = 0; i < 100; ++i)
      turned += t.Next({300, 440, 0, 0}, 2) + t.Next({300, 5, 0, 0}, 2) + t.Next({}, 0);
    for (int i = 0; i < 7; ++i)
      turned += t.Next({10, 300, 0, 0}, 2);
    turned += t.Next({300, 5, 0, 0}, 2);
    for (int i = 0; i < 7; ++i)
      turned += t.Next({10, 300, 0, 0}, 2);
    Check(turned == 0 && t.turn == 0, "turn: not for some frames of it");
    Check(t.Next({10, 300, 0, 0}, 2) && t.turn == 1, "turn: the second where the first is the small one");
    for (int i = 0; i < 7; ++i)
      turned += t.Next({300, 0, 0, 0}, 1);
    Check(turned == 0 && t.Next({300, 0, 0, 0}, 1) && t.turn == 0, "turn: back, when a frame has one scene");
    for (int i = 0; i < 8; ++i)
      turned += t.Next({1, 1, 1, 90}, 9);
    Check(turned == 1 && t.turn == 3, "turn: more scenes than are told apart");
    StateLine s;
    int lines = 0;
    Check(!s.Tell(nullptr, 0.0) && s.Tell("a", 0.0) && !s.Tell("a", 5.0) && s.Tell(nullptr, 6.0), "state: said once a change");
    for (int i = 0; i < 36000; ++i)
      lines += s.Tell(i % 2 ? "b" : nullptr, 7.0 + i / 60.0);
    Check(lines >= 8 && lines <= 18, "state: ten minutes of it, a line a minute");
    const std::string b = "b";
    Check((s.Tell("b", 2000.0), !s.Tell(b.c_str(), 3000.0)), "state: the same words are the same reason");
    Check(s.Tell("c", 3000.0) && s.Tell("d", 3001.5), "state: quick again after a rest");
  }
  // A sky that turns slowly around the camera and comes first (it is a third of a pixel from the scenery's motion at every
  // distance: one group) does not lend the scenery its motion.
  {
    const Window window;
    const DepthTerms terms = DepthTermsOf(PerspectiveOf(projection), window, 1.0);
    const Mat4 now = Mul(projection, View(0.2, -0.1, 3.0, 3.0, 1.0)), before = Mul(projection, View(0.19, -0.1, 2.9, 3.0, 1.0));
    Mat4 to_eye;
    Inverse(Turn(0.0, 0.0, 3.0, 3.0, 1.0), to_eye);
    const Mat4 turned = Mul(Turn(0.0005, 0.0, 3.0, 3.0, 1.0), to_eye);
    std::vector<Pair> pairs;
    for (int i = 0; i < 14; ++i) {
      const Mat4 w = Turn(0.3 * i, 0.1, -20.0 + 4.0 * i, 1.0, 40.0 + i);
      Pair p;
      p.now = Stored(Mul(now, w), Form::kColumns), p.before = Stored(Mul(before, i < 5 ? Mul(turned, w) : w), Form::kColumns), p.mesh = uint64_t(i);
      pairs.push_back(p);
    }
    float truth[12];
    MotionRows(before, now, window, truth);
    const Camera c = CameraMotion(pairs, window, terms, 848, 477);
    Check(c.ok && c.groups == 1 && SameMotion(c.places, PlacesOf(truth, terms, 848, 477), 0.02), "camera: the scenery's, not the sky's before it");
    int moving = 0;
    for (const Pair &p : pairs)
      moving += MovesByItself(p.now, p.before, c, window, terms, 848, 477);
    Check(moving == 5, "camera: the sky moves by itself, the scenery does not");
  }
  // The draws that move by themselves (port 1344).
  {
    std::mt19937 rng(11);
    std::uniform_real_distribution<double> u(-1.0, 1.0);
    const Window window;
    const DepthTerms terms = DepthTermsOf(PerspectiveOf(projection), window, 1.0);
    int still_wrong = 0, moved_missed = 0, turned_missed = 0, near_wrong = 0, slow_missed = 0;
    for (int round = 0; round < 40; ++round) {
      const double yaw = u(rng), x = u(rng) * 200, z = u(rng) * 200;
      const Mat4 now = Mul(projection, View(yaw, -0.1, x, 3.0, z)),
                 before = Mul(projection, View(yaw + 0.03 * u(rng), -0.1, x + 0.3 * u(rng), 3.0, z + 0.3 * u(rng)));
      const auto place = [&](double turn, double side, double ahead) {  // an object in front of the camera
        return Turn(turn, 0.2, x + std::sin(yaw) * ahead + std::cos(yaw) * side, 2.0, z + std::cos(yaw) * ahead - std::sin(yaw) * side);
      };
      std::vector<Pair> pairs;
      for (int i = 0; i < 24; ++i) {
        const Mat4 w = place(u(rng) * 3, u(rng) * 10, 12 + 60 * std::fabs(u(rng)));
        Pair p;
        p.now = Stored(Mul(now, w), Form::kColumns), p.before = Stored(Mul(before, w), Form::kColumns), p.mesh = i;
        pairs.push_back(p);
      }
      const Camera c = CameraMotion(pairs, window, terms, 1280, 720);
      Check(c.ok, "moving: the camera is found");
      for (const Pair &p : pairs)
        still_wrong += MovesByItself(p.now, p.before, c, window, terms, 1280, 720);
      // the world's own coordinates, the origin anywhere
      near_wrong += MovesByItself(Stored(now, Form::kColumns), Stored(before, Form::kColumns), c, window, terms, 1280, 720);
      const double ahead = 15 + 20 * std::fabs(u(rng));
      moved_missed += !MovesByItself(Stored(Mul(now, place(0.4, 1.0, ahead)), Form::kColumns),
                                     Stored(Mul(before, place(0.4, 1.05, ahead)), Form::kColumns), c, window, terms, 1280, 720);
      // slow ones: a twentieth of a pixel a frame, sideways
      const double slow = 0.05 * ahead / (640.0 * projection[0][0]);
      slow_missed += !MovesByItself(Stored(Mul(now, place(0.4, 1.0, ahead)), Form::kColumns),
                                    Stored(Mul(before, place(0.4, 1.0 + slow, ahead)), Form::kColumns), c, window, terms, 1280, 720);
      turned_missed += !MovesByItself(Stored(Mul(now, place(0.40, 1.0, ahead)), Form::kColumns),
                                      Stored(Mul(before, place(0.45, 1.0, ahead)), Form::kColumns), c, window, terms, 1280, 720);
    }
    Check(still_wrong == 0, "moving: what stands still does not");
    Check(near_wrong == 0, "moving: scenery in the world's own coordinates does not");
    Check(moved_missed == 0, "moving: what is pushed does");
    Check(turned_missed == 0, "moving: what turns does");
    Check(slow_missed == 0, "moving: what drifts by a twentieth of a pixel does");

    MovingKeys k;
    Check(k.Next(5) == MovingKeys::kNone, "keys: none");
    k.Add(5, 0)->draws = {3, 9};
    k.Add(1ull << 40, 2)->draws = {4};
    Check(k.Add(5, 1) == k.Find(5) && k.Find(5)->age == 0 && k.count == 2, "keys: added once");
    Check(k.Next(5) == 3 && k.Next(1ull << 40) == 4 && k.Next(5) == 9 && k.Next(5) == MovingKeys::kNone, "keys: the n-th for the n-th");
    k.Rewind();
    Check(k.Next(5) == 3, "keys: another frame");
    k.Clear();
    Check(!k.Find(5) && k.Next(5) == MovingKeys::kNone, "keys: cleared");
    uint32_t taken = 0;
    for (uint64_t i = 0; i < 400; ++i)
      taken += k.Add(i * 0x10001, 0) != nullptr;
    bool all = true;
    for (uint64_t i = 0; i < 400; ++i)
      all &= (k.Find(i * 0x10001) != nullptr) == (i < MovingKeys::kMost);
    Check(taken == MovingKeys::kMost && all, "keys: full");
    Check(k.Add(0, 0) && k.Find(0)->draws.empty(), "keys: a kept one's draws are its own");

    Mat4 bone;
    const float good[12] = {0, 2, 0, 5, -2, 0, 0, 6, 0, 0, 2, 7}, skewed[12] = {1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0},
                zero[12] = {}, light[12] = {0.5f, 0.5f, 0.4f, 1, 100, 20, 3, 1, 0, 0, 0, 0};
    Check(BoneOf(good, bone) && bone[0][3] == 5 && bone[3][3] == 1, "bone: a rotation with a scale");
    Check(!BoneOf(skewed, bone) && !BoneOf(zero, bone) && !BoneOf(light, bone), "bone: nothing else");
  }
  // The views and the matching.
  // Where the pass's depth is at the upscale, against a model that keeps what is in every image: 60,000 random frames of draws,
  // clears, resolves taken over at a clear and images handed about.
  {
    std::mt19937 rng(31);
    struct Image {
      uint64_t number = 0;
      int pass = -1;  // whose depth is in it; -1: a clear's
    };
    int places[4] = {}, wrong = 0;
    for (int n = 0; n < 60000; ++n) {
      uint64_t next = 100;
      Image target{next++, -1}, held{next++, -1};
      DepthPass p;
      int pass = -1;  // the last pass drawn
      const int events = 2 + int(rng() % 12);
      for (int e = 0; e < events; ++e) {
        switch (rng() % 7) {
          case 0:
          case 1:  // a draw of the scene: the same pass, or the first of another
            if (pass < 0 || !p.Goes(target.number)) {
              ++pass;
              p = DepthPass{};
              p.image = target.number;
            }
            target.pass = pass;
            break;
          case 2:  // a clear in place
          case 3:
            p.Cleared(target.number);
            target.pass = -1;
            break;
          case 4:  // of a part: the rest is still the pass's
            break;
          case 5:  // a whole clear after a resolve left in the image: the texture takes it, the target gets the texture's old one
            p.Taken(target.number);
            std::swap(target, held);
            p.Cleared(target.number);
            target.pass = -1;
            break;
          case 6:  // the held image retired for a new one (its texture gone, or of another size)
            if (rng() % 3 == 0)
              held = {next++, -1};
            break;
        }
      }
      if (pass < 0)
        continue;
      const DepthPlace place = DepthPlaceOf(p, target.number, held.number);
      ++places[int(place)];
      wrong += place == DepthPlace::kTarget ? target.pass != pass
               : place == DepthPlace::kTaken ? held.pass != pass
                                             : target.pass == pass || held.pass == pass;
    }
    Check(wrong == 0, "depth's place: never another pass's, never missed");
    Check(places[0] > 1000 && places[1] > 1000 && places[2] > 1000 && places[3] > 1000, "depth's place: every answer met");
    DepthPass none;
    none.image = 7;
    Check(DepthPlaceOf(none, 5, 0) == DepthPlace::kGone, "depth's place: no image is no texture's");
  }
  {
    Views v;
    const std::array<float, 6> whole_rect{0, 0, 1280, 720, 0, 1}, corner{900, 500, 300, 200, 0, 1};
    const Perspective sky = PerspectiveOf(Projection(1.0, 90000.0, 1.7, kAspect)), main = PerspectiveOf(projection);
    Check(v.Main() == Views::kNone && !v.Split(), "views: none");
    Check(v.Add(whole_rect, sky) == 0, "views: the sky first");
    for (int i = 0; i < 20; ++i)
      v.Add(whole_rect, main);
    for (int i = 0; i < 5; ++i)
      v.Add(corner, main);
    Check(v.Main() == 1 && !v.Split() && v.total == 26, "views: the scene's, with a portrait in a corner");
    for (int i = 0; i < 6; ++i)
      v.Add(corner, main);
    Check(v.Split(), "views: two pictures");
    for (float x = 1; x < 10; ++x)
      v.Add({x, 0, 1280, 720, 0, 1}, main);
    Check(v.count == Views::kMost && v.Add({99, 0, 1280, 720, 0, 1}, main) == Views::kNone && v.Main() == 1, "views: no room");
    // port 1867: which of them are pictures of their own
    std::array<uint8_t, kMostParts> parts{};
    Check(PartsOf(Views{}, parts) == 0 && PartsOf(v, parts) == 1 && parts[0] == 1, "parts: one picture, the rest lies over it");
    const auto of = [&](std::initializer_list<std::pair<std::array<float, 6>, int>> list) {
      Views w;
      for (const auto &[rect, n] : list)
        for (int i = 0; i < n; ++i)
          w.Add(rect, main);
      return PartsOf(w, parts);
    };
    Check(of({{{0, 360, 1280, 360, 0, 1}, 30}, {{0, 0, 1280, 360, 0, 1}, 20}, {{20, 20, 90, 90, 0, 1}, 9}}) == 2 && parts[0] == 1 && parts[1] == 0,
          "parts: two players, the upper one first; a model over them is none");
    Check(of({{{640, 360, 640, 360, 0, 1}, 9}, {{0, 0, 640, 360, 0, 1}, 9}, {{640, 0, 640, 360, 0, 1}, 9}, {{0, 360, 640, 360, 0, 1}, 9}}) == 4 && parts[0] == 1 && parts[1] == 2 &&
              parts[2] == 3 && parts[3] == 0, "parts: four players");
    Check(of({{{0, 0, 640, 720, 0, 1}, 30}, {{640, 0, 640, 720, 0, 1}, 7}}) == 1 && parts[0] == 0, "parts: a few draws are no picture");
    Check(SamePlace(WindowOf({0, 360, 1280, 360, 0, 1}, 1280, 720), WindowOf({0, 270, 960, 270, 0, 1}, 960, 540)) &&
              !SamePlace(WindowOf({0, 360, 1280, 360, 0, 1}, 1280, 720), WindowOf({0, 0, 1280, 360, 0, 1}, 1280, 720)), "parts: the same place at another size");

    std::vector<uint32_t> table;
    std::vector<std::pair<uint32_t, uint32_t>> met;
    MatchKeys({5, 7, 5, 5, 9}, {5, 5, 8, 7}, table, met);
    Check(met == std::vector<std::pair<uint32_t, uint32_t>>{{0, 0}, {1, 3}, {2, 1}}, "matching: the n-th with the n-th");
    MatchKeys({}, {1}, table, met);
    Check(met.empty(), "matching: nothing now");
    MatchKeys({1}, {}, table, met);
    Check(met.empty(), "matching: nothing before");
    std::vector<uint64_t> many(4096), turned;
    for (size_t i = 0; i < many.size(); ++i)
      many[i] = i / 3 * 0x100000000ull;
    turned.assign(many.rbegin(), many.rend());
    MatchKeys(many, turned, table, met);
    bool right = met.size() == many.size();
    for (const auto &[a, b] : met)
      right &= many[a] == turned[b];
    Check(right, "matching: many");
  }
  // The start anew.
  {
    FrameFacts f;
    Check(StartAnew(f), "anew: the first frame");
    f.ran_before = f.same_sizes = f.camera = true;
    f.draws = 100, f.matched = 80;
    Check(!StartAnew(f), "anew: not a frame that goes on");
    f.matched = 30;
    Check(StartAnew(f), "anew: a cut");
    f.draws = 10, f.matched = 2;
    Check(!StartAnew(f), "anew: too few draws to tell");
    f.camera = false;
    Check(StartAnew(f), "anew: no camera");
    f.camera = true, f.same_sizes = false;
    Check(StartAnew(f), "anew: another size");
  }
  // Port 1345: dynamic resolution.
  {
    const uint32_t a[4] = {1536, 864, 1920, 1080}, b[4] = {1728, 972, 1920, 1080}, small[4] = {1536, 864, 1280, 720},
                   wide[4] = {1728, 864, 1920, 1080}, none[4] = {};
    Check(SizesGoOn(a, a, false, true), "sizes: the same go on, always");
    Check(SizesGoOn(b, a, true, false) && SizesGoOn(a, b, true, false), "sizes: a step up and down");
    Check(!SizesGoOn(b, a, false, false), "sizes: a step without dynamic resolution");
    Check(!SizesGoOn(b, a, true, true), "sizes: a step right after a history that began anew");
    Check(!SizesGoOn(small, a, true, false), "sizes: another output");
    Check(!SizesGoOn(wide, a, true, false), "sizes: another shape");
    Check(!SizesGoOn(a, none, true, false) && !SizesGoOn(none, a, true, false), "sizes: none before");
    // Every pair of heights of a range (multiples of 9, the widths rounded as the renderer does) is one shape, and fits.
    bool shape = true, fits = true;
    for (uint32_t h = 360; h <= 1080; h += 9)
      for (uint32_t k = 360; k <= 1080; k += 9) {
        const uint32_t now[4] = {(1280 * h + 360) / 720, h, 1920, 1080}, was[4] = {(1280 * k + 360) / 720, k, 1920, 1080};
        shape = shape && SizesGoOn(now, was, true, false);
        const Extent most = MostSize(now[0], now[1], int32_t(h), 1080);
        fits = fits && most.width >= 1920 && most.height >= 1080 && most.width <= 1930 && most.height <= 1090;
      }
    Check(shape, "sizes: the heights of a range are one shape");
    Check(fits, "most: every height of a range gives its largest size");
    Check(!MostSize(1280, 720, 720, 0).width && !MostSize(1280, 720, 0, 1080).width, "most: no range");
    Check(MostSize(1920, 1080, 1080, 720).width >= 1920, "most: never under the size in use");
  }
  // The jitter's rule.
  {
    DrawFacts d;
    d.scene_target = d.whole_viewport = d.perspective = true;
    Check(TakesJitter(d), "jitter: a scene draw");
    for (bool DrawFacts::*off : {&DrawFacts::screen_space, &DrawFacts::rectangles, &DrawFacts::flat}) {
      DrawFacts e = d;
      e.*off = true;
      Check(!TakesJitter(e), "jitter: not what lies flat");
    }
    DrawFacts e = d;
    e.scene_target = false;
    Check(!TakesJitter(e), "jitter: not another target's");
    e = d, e.whole_viewport = false;
    Check(!TakesJitter(e), "jitter: not another viewport's");
    e = d, e.perspective = false;
    Check(!TakesJitter(e), "jitter: no matrix, no depth test");
    e.depth_test = true;
    Check(TakesJitter(e), "jitter: no matrix, tested against the scene");
    // port 1867: a scene laid over another: only what is surely its own, with a matrix, tested and written
    e = d, e.over = true;
    Check(!TakesJitter(e), "jitter: over another, not tested");
    e.depth_test = true;
    Check(!TakesJitter(e), "jitter: over another, no depth written");
    e.depth_write = true;
    Check(TakesJitter(e), "jitter: over another, its own draw");
    e.perspective = false;
    Check(!TakesJitter(e), "jitter: over another, no matrix (the interface)");
  }
  // What was cleared to what, and whose draws are in it (port 1867).
  {
    int a, b;
    WholeClears w;
    Check(w.DepthOf(&a, 1, 0) < 0.0f, "clears: none");
    w.Add(&a, 1, 1.0f);
    Check(w.DepthOf(&a, 1, 0) == 1.0f && w.DepthOf(&a, 2, 0) < 0.0f && w.DepthOf(&b, 1, 0) < 0.0f, "clears: this target, this image");
    w.Use(&a, 0);
    w.Use(&a, 1);
    Check(w.DepthOf(&a, 1, 0) == 1.0f && w.DepthOf(&a, 1, 1) < 0.0f, "clears: the first scene's that drew into it alone");
    w.Add(&a, 1, 0.0f);
    w.Use(&a, 1);
    Check(w.DepthOf(&a, 1, 1) == 0.0f && w.DepthOf(&a, 1, 0) < 0.0f, "clears: cleared again, it is the next one's");
    std::array<int, 20> many;
    for (int &x : many)
      w.Add(&x, 1, 0.5f);
    Check(w.DepthOf(&many[19], 1, 3) == 0.5f || w.DepthOf(&many[19], 1, 3) < 0.0f, "clears: more than the list holds");
    w.Forget();
    Check(w.DepthOf(&a, 1, 1) < 0.0f && w.DepthOf(&many[0], 1, 3) < 0.0f, "clears: forgotten");
    Check(ClearedFar(1.0f, false) && !ClearedFar(0.0f, false) && ClearedFar(0.0f, true) && !ClearedFar(1.0f, true) && !ClearedFar(-1.0f, false) && !ClearedFar(-1.0f, true) &&
              !ClearedFar(0.5f, false), "clears: the far end");
  }
  // Port 1973: a target of 24 x 16 with another scene in all of it (1); draws ask for their places, some parts are cleared (0), they draw (2). Nothing of
  // the other scene where a draw is or where the end asks for; and no clear where this scene has drawn.
  {
    std::mt19937 r(1973);
    const auto rect = [&] {
      Bounds::Rect a{int32_t(r() % 24), int32_t(r() % 16), 0, 0};
      a.right = a.left + 1 + int32_t(r() % (24 - a.left)), a.bottom = a.top + 1 + int32_t(r() % (16 - a.top));
      return a;
    };
    bool clean = true, kept = true, few = true;
    for (int turn = 0; turn < 4000; ++turn) {
      uint8_t image[16][24];
      std::memset(image, 1, sizeof(image));
      Emptied e;
      for (int draws = 1 + int(r() % 5); draws-- > 0;) {
        const Bounds::Rect want = rect(), before = e.in;
        Bounds::Rect parts[4];
        const uint32_t n = e.Also(want, parts);
        few = few && n <= 4 && (n != 0) == !Holds(before, want);
        for (uint32_t i = 0; i < n; ++i)
          for (int y = parts[i].top; y < parts[i].bottom; ++y)
            for (int x = parts[i].left; x < parts[i].right; ++x)
              kept = kept && image[y][x] == 1, image[y][x] = 0;  // (each pixel once, and never a draw's)
        for (int y = 0; y < 16; ++y)
          for (int x = 0; x < 24; ++x) {
            clean = clean && (image[y][x] != 1) == (x >= e.in.left && x < e.in.right && y >= e.in.top && y < e.in.bottom);
            if (x >= want.left && x < want.right && y >= want.top && y < want.bottom)
              image[y][x] = 2;
          }
        clean = clean && Holds(e.in, want) && Holds(e.in, before);
      }
    }
    Check(clean, "a part of the target: nothing of the scene before in it");
    Check(kept, "a part of the target: what was drawn stays");
    Check(few, "a part of the target: cleared when it is not yet");
    Bounds::Rect none[4];
    Check(Emptied{}.Also({}, none) == 0 && Beside({}, {}, none) == 0 && Holds({}, {}) && !Holds({}, {0, 0, 1, 1}), "a part of the target: none");
  }
  // Port 1976: the passes into one target.
  {
    PassCount c;
    Check(c.Of(5) == 1 && c.Of(5) == 1, "passes: the first");
    c.Cleared(4);
    Check(c.Of(5) == 1, "passes: another image's clear");
    c.Cleared(5);
    Check(c.Of(5) == 2 && c.Of(5) == 2, "passes: behind a clear");
    Check(c.Of(6) == 3 && c.Of(5) == 4, "passes: another image");
    c.Cleared(5), c.Cleared(5);
    Check(c.Of(6) == 5, "passes: two clears and another image are one");
  }
  // When the marks are trusted.
  {
    using Way = MarksTrial::Way;
    MarksTrial m;
    uint64_t f = 1000;
    Check(m.At(f) == Way::kBoth, "marks: beside the second draws first");
    for (uint32_t i = 0; i < MarksTrial::kProof; ++i)
      Check(m.At(f) == Way::kBoth, "marks: until so many scenes kept them"), m.Kept(f++, 1);
    Check(m.At(f) == Way::kMarks, "marks: then alone");
    m.Kept(f, 4000000000u);
    Check(m.At(f) == Way::kMarks, "marks: no count that runs over");
    uint64_t waited = 0;
    for (uint32_t i = 0; i < MarksTrial::kMostLost; ++i) {
      m.Lost(f);
      m.Lost(f + 1), m.Kept(f + 2, 100);  // (frames that were under way)
      uint64_t g = f;
      while (g < f + 100000 && m.At(g) == Way::kDraws)
        ++g;
      Check(g - f == uint64_t(MarksTrial::kWait) << i && g - f > waited, "marks: lost, and tried again later each time");
      waited = g - f;
      f = g;
      Check(m.At(f) == Way::kBoth, "marks: beside the second draws again");
      m.Kept(f, MarksTrial::kProof);
      Check(m.At(f) == Way::kMarks, "marks: and alone again");
    }
    for (int i = 0; i < 3; ++i) {
      m.Lost(f);
      Check(m.again == f + (uint64_t(MarksTrial::kWait) << MarksTrial::kMostLost) && m.lost == MarksTrial::kMostLost, "marks: no longer than so");
      f = m.again, m.Kept(f, MarksTrial::kProof);
    }
    m.Kept(f, MarksTrial::kSettled - MarksTrial::kProof - 1), m.Lost(f);
    Check(m.lost == MarksTrial::kMostLost && m.again == f + (uint64_t(MarksTrial::kWait) << MarksTrial::kMostLost), "marks: not settled yet");
    f = m.again, m.Kept(f, MarksTrial::kSettled);
    Check(m.lost == 0 && m.At(f) == Way::kMarks, "marks: a long time without a loss");
    m.Lost(f);
    Check(m.again == f + MarksTrial::kWait, "marks: and the next wait is short");
    // More things than numbers: a short wait each time, and no loss.
    MarksTrial u;
    u.Kept(10, MarksTrial::kProof);
    Check(u.Full(20) && u.again == 20 + MarksTrial::kWait && u.lost == 0 && u.At(21) == Way::kDraws, "marks: too many things");
    Check(!u.Full(21) && u.again == 20 + MarksTrial::kWait, "marks: a frame that was under way");
    f = u.again;
    Check(u.At(f) == Way::kBoth && !u.Full(f) && u.again == f + MarksTrial::kWait && u.lost == 0, "marks: still too many: as long again, and not said again");
    f = u.again, u.Kept(f, MarksTrial::kProof);
    Check(u.At(f) == Way::kMarks && u.Full(f), "marks: they had fitted, and that they do not is said again");
    // Port 1978: lost in a scene that looks at its stencil itself: tried again beside its counts, once, and that is no loss.
    MarksTrial n;
    n.Lost(50, false);
    Check(!n.shared && n.lost == 1 && n.again == 50 + MarksTrial::kWait, "marks: lost for another reason");
    n.Kept(1000, MarksTrial::kProof);
    n.Lost(1000, true);
    Check(n.shared && n.lost == 1 && n.kept == 0 && n.again == 1000 + MarksTrial::kUnderWay, "marks: beside the game's counts from here on");
    for (uint64_t g = 1001; g < n.again; ++g)
      n.Lost(g, true), n.Kept(g, 100), Check(n.At(g) == Way::kDraws && n.lost == 1, "marks: what was under way says nothing");
    Check(n.At(n.again) == Way::kBoth, "marks: tried again soon");
    n.Lost(n.again, true);
    Check(n.lost == 2 && n.again == 1000 + MarksTrial::kUnderWay + (uint64_t(MarksTrial::kWait) << 1) && n.shared, "marks: lost beside them too");
  }
  // Port 1978: things that move together have one number.
  {
    std::mt19937 r(1978);
    std::uniform_real_distribution<double> any(-1.0, 1.0);
    const auto rounded = [](Mat4 m) {  // as the game hands it over
      for (auto &row : m)
        for (double &v : row)
          v = double(float(v));
      return m;
    };
    const double w = 1280, h = 720;
    uint32_t apart = 0, wrong = 0, missed = 0, balls = 0, stuck = 0, slow = 0, slow_apart = 0;
    for (int n = 0; n < 400; ++n) {
      const Mat4 proj = Projection(0.1, 5000.0, 1.6, 16.0 / 9.0);
      const Mat4 view0 = View(0.1 * n, 0.05 * any(r), 300 * any(r), 2, 300 * any(r)), view1 = Mul(Turn(0.01 * any(r), 0.003 * any(r), 0.05 * any(r), 0, 0.05 * any(r)), view0);
      Mat4 in0;
      Check(Inverse(view0, in0), "together: the view");
      SameMotions s;
      s.Begin();
      uint32_t numbers = 0;
      // a ball that rolls, with things stuck to it, and between them others that go their own way
      const Mat4 place = Mul(in0, Turn(0, 0, 0, 0, 8)), ball0 = Mul(place, Turn(any(r), any(r), 0, 0, 0)), ball1 = Mul(ball0, Turn(0.08 + 0.05 * any(r), 0.03, 0.05, 0, 0.02));
      uint32_t of_ball = 0;
      for (int i = 0; i < 60; ++i) {
        const bool own = i % 7 == 3;
        const Mat4 at = Turn(3 * any(r), 3 * any(r), 1.2 * any(r), 1.2 * any(r), 1.2 * any(r));
        const Mat4 there = own ? Mul(place, Mul(Turn(0, 0, 3 * any(r), any(r), 3 * any(r)), at)) : Mat4{};
        const Mat4 world0 = own ? there : Mul(ball0, at), world1 = own ? Mul(there, Turn(0.02 + 0.1 * std::fabs(any(r)), 0, 0.1, 0, 0)) : Mul(ball1, at);
        const Mat4 before = rounded(Mul(proj, Mul(view0, rounded(world0)))), now = rounded(Mul(proj, Mul(view1, rounded(world1))));
        const uint32_t as = s.Find(now, before, 0.1, w, h);
        float rows[12];
        Mat4 clip;
        const Window window{0, 0, 1, 1, 0, 1};
        Check(MotionRows(before, now, window, rows, &clip), "together: a motion");
        if (!as)
          s.Add(clip, ++numbers);
        const uint32_t has = as ? as : numbers;
        if (own)
          ++apart, wrong += as != 0;
        else if (!of_ball)
          of_ball = has;
        else
          ++stuck, missed += as != of_ball;
      }
      balls += of_ball != 0;
      // one that drifts by two tenths of a pixel more than another is of its own; by a hundredth it is not
      const Mat4 still = Mul(place, Turn(0.3, 0.2, 0, 0, 0)), before = Mul(proj, Mul(view0, still)), now = Mul(proj, Mul(view1, still));
      SameMotions q;
      q.Begin();
      float rows[12];
      Mat4 clip;
      Check(MotionRows(before, now, Window{0, 0, 1, 1, 0, 1}, rows, &clip), "together: a motion");
      q.Add(clip, 9);
      const double pixel = 8.0 / (0.5 * w * 1.6 * 9.0 / 16.0);  // a pixel's width at that distance
      const auto drifted = [&](double pixels) { return Mul(proj, Mul(view1, Mul(Mul(in0, Turn(0, 0, pixels * pixel, 0, 8)), Turn(0.3, 0.2, 0, 0, 0)))); };
      slow += q.Find(drifted(0.01), before, 0.1, w, h) == 9, slow_apart += q.Find(drifted(0.2), before, 0.1, w, h) == 0;
      // turned about its own origin by what moves a point a tenth of its distance away by three tenths of a pixel: of its own
      for (int axis = 0; axis < 2; ++axis) {
        const Mat4 turned = Mul(proj, Mul(view1, Mul(still, Turn(axis ? 0 : 0.3 * pixel / 0.8, axis ? 0.3 * pixel / 0.8 : 0, 0, 0, 0))));
        Check(q.Find(turned, before, 0.1, w, h) == 0, "together: one that turns where it is, is of its own");
      }
      Mat4 behind = before;
      behind[3][3] = -1.0;
      Check(q.Find(now, before, 0.1, w, h) == 9 && q.Find(now, behind, 0.1, w, h) == 0 && q.Find(now, before, 3.0, w, h) == 0, "together: only one whose origin tells where it is");
    }
    std::printf("together: %u of %u stuck to a ball not told, %u of %u others taken for one\n", missed, stuck, wrong, apart);
    Check(balls == 400 && missed * 50 < stuck && wrong == 0, "together: all that sticks to a ball has its number, and nothing else");
    Check(slow == 400 && slow_apart == 400, "together: to a small part of a pixel");
    // The last few that were met, the last one first; and what is met stays.
    SameMotions s;
    s.Begin();
    const Mat4 before = Mul(Projection(0.1, 5000.0, 1.6, 16.0 / 9.0), Turn(0, 0, 0, 0, 5));
    const auto moved = [&](double x) { return Mul(Projection(0.1, 5000.0, 1.6, 16.0 / 9.0), Turn(0, 0, x, 0, 5)); };
    const auto add = [&](double x, uint32_t number) {
      float rows[12];
      Mat4 clip;
      Check(MotionRows(before, moved(x), Window{0, 0, 1, 1, 0, 1}, rows, &clip), "together: a motion");
      s.Add(clip, number);
    };
    const auto find = [&](double x) { return s.Find(moved(x), before, 0.1, w, h); };
    for (uint32_t i = 1; i <= SameMotions::kMost; ++i)
      add(0.1 * i, i);
    Check(find(0.1) == 1 && s.met == 1, "together: the first of them still");
    add(0.9, 9);
    Check(find(0.1) == 1 && find(0.2) == 0 && find(0.3) == 3 && find(0.4) == 4 && find(0.9) == 9 && s.met == 5, "together: the one that was met longest ago has gone");
    s.Begin();
    Check(find(0.1) == 0 && s.met == 0, "together: begun anew");
  }
  // The things' rows against fsr3_object_ps's sum, and their numbers.
  {
    std::mt19937 r(76);
    std::uniform_real_distribution<float> any(-1.0f, 1.0f);
    double worst = 0.0, other = 0.0;
    for (int n = 0; n < 4000; ++n) {
      float m[12];
      for (int i = 0; i < 12; ++i)
        m[i] = (i % 5 == 0 && i < 8 ? 1.0f : 0.0f) + 0.05f * any(r);
      m[11] = 1.0f + 0.2f * any(r);
      const float scale = n % 2 ? -3.0f : 0.5f;
      for (float &v : m)
        v *= scale;
      const float ju = any(r) * 0.5f / 1280, jv = any(r) * 0.5f / 720, d = 0.5f + 0.5f * any(r), u = 0.5f + 0.5f * any(r), v = 0.5f + 0.5f * any(r);
      const auto t = Things::RowsOf(m, ju, jv);
      const auto dot = [](const float *a, double x, double y, double z) { return a[0] * x + a[1] * y + a[2] * z + a[3]; };
      const double w = dot(&t[8], u, v, d), pu = dot(&t[0], u, v, d) / w, pv = dot(&t[4], u, v, d) / w;  // taa_resolve.glsli: less the pixel's place
      const double x = double(u) - ju, y = double(v) - jv, k = dot(m + 8, x, y, d);                      // fsr3_object_ps: where it would be unshifted
      worst = std::max({worst, std::fabs(pu - u - (dot(m, x, y, d) / k - x)) * 1280, std::fabs(pv - v - (dot(m + 4, x, y, d) / k - y)) * 720});
      other = std::max(other, std::fabs(dot(m, u, v, d) / dot(m + 8, u, v, d) - u - (dot(m, x, y, d) / k - x)) * 1280);
    }
    Check(worst < 0.002 && other > 0.02, "things: where the second draws' shader says, the jitter in it");
    static Things t;
    std::array<float, 12> a{}, b{};
    a[0] = 1.0f, b[0] = 2.0f;
    Check(t.Of(a) == 1 && t.Of(a) == 1 && t.Of(b) == 2 && t.Of(b) == 2 && t.Of(a) == 3 && t.count == 3 && t.rows[1] == b && t.rows[2] == a, "things: a number each");
    for (uint32_t i = 4; i <= Things::kMost; ++i) {
      a[3] = float(i);
      Check(t.Of(a) == i, "things: up to the most");
    }
    Check(t.Of(a) == Things::kMost && t.Of(b) == 0 && t.count == Things::kMost && Things::kMost == 255, "things: none left");
    Check(t.full, "things: and it is known that there were more");
    t.Begin(127);
    Check(!t.full && t.count == 0 && t.most == 127, "things: begun anew");
    for (uint32_t i = 1; i <= 127; ++i)
      a[3] = float(i), Check(t.Of(a) == i && !t.full, "things: up to as many as there is room for");
    Check(t.Of(a) == 127 && !t.full && t.Of(b) == 0 && t.full && t.count == 127, "things: no more beside the game's counts");
  }
  // The description.
  {
    SceneText s = ParseScene("");
    Check(s.wvp.first < 0 && s.bad.empty() && !s.PlaceOf(1), "description: none");
    s = ParseScene(" wvp = c0 columns ; bones=27-255;vs=1A1FE07D0DD2A67A:8 rows; vs=abc:12;metre=2.5; flat=1,2 ;world=FF;");
    Check(s.bad.empty() && s.wvp.first == 0 && s.wvp.form == Form::kColumns && s.wvp.form_known, "description: wvp");
    Check(s.PlaceOf(0x1A1FE07D0DD2A67Aull)->first == 8 && s.PlaceOf(0x1A1FE07D0DD2A67Aull)->form == Form::kRows &&
              s.PlaceOf(0xABC)->first == 12 && !s.PlaceOf(0xABC)->form_known && s.PlaceOf(5)->first == 0,
          "description: vs");
    Check(s.bones_first == 27 && s.bones_last == 255 && s.metre == 2.5, "description: bones, metre");
    Check(Listed(s.flat, 1) && Listed(s.flat, 2) && !Listed(s.flat, 255) && Listed(s.world, 255), "description: lists");
    s = ParseScene("wvp=253;wvp=x;vs=1;vs=G:1;bones=9-3;bones=1;metre=0;metre=-1;metre=nan;metre=1x;flat=;flat=1,;what=1;loose;wvp=0 both");
    Check(s.bad.size() == 15 && s.wvp.first < 0 && s.vs.empty() && s.flat.empty() && s.metre == 0.0 && s.bones_first < 0,
          "description: every malformed item left out");
  }
  std::printf(failures ? "%d failures\n" : "fsr3_rules_test: all passed\n", failures);
  return failures != 0;
}
