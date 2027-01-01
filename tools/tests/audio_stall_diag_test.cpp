// Port 1189 (mf2_nx, MasaGratoR): audio_diag_stalls' rules (rex/audio/stall_diag.h).
//   clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/audio_stall_diag_test.cpp -o t && ./t
#include <cstdio>
#include <rex/audio/stall_diag.h>

using D = rex::audio::AudioStallDiag;
static int failed = 0;
#define CHECK(x) do { if (!(x)) { std::printf("FAILED line %d: %s\n", __LINE__, #x); ++failed; } } while (0)

int main() {
  constexpr uint64_t ms = 1'000'000;
  {  // before the first frame nothing is said, and what was missing then is not held against the game
    D d;
    CHECK(d.Tick(5 * ms, 0, 4).kind == D::Kind::kNone && d.Tick(500 * ms, 0, 40).kind == D::Kind::kNone);
    CHECK(d.Tick(501 * ms, 500 * ms, 40).kind == D::Kind::kNone);
    // the output was short of two frames while the game kept delivering
    const D::Line l = d.Tick(510 * ms, 506 * ms, 42);
    CHECK(l.kind == D::Kind::kShort && l.missing == 2 && l.ns == 4 * ms);
    CHECK(d.Tick(511 * ms, 510 * ms, 42).kind == D::Kind::kNone);
    // a gap: one line, when it ends, with its length and what was missing during it
    for (uint64_t t = 515; t < 700; t += 5) CHECK(d.Tick(t * ms, 510 * ms, uint32_t(42 + (t - 515) / 21)).kind == D::Kind::kNone || t < 540);
    const D::Line g = d.Tick(701 * ms, 700 * ms, 60);
    CHECK(g.kind == D::Kind::kGap && g.ns == 190 * ms);
    CHECK(d.Tick(706 * ms, 705 * ms, 60).kind == D::Kind::kNone);
    CHECK(d.Tick(706 * ms, 707 * ms, 60).kind == D::Kind::kNone);  // a frame that came after the clock was read
  }
  {  // silence: only after a first sound, only what the game delivered, only 100 ms or more
    D d;
    const uint64_t buffer = 1024ull * 1'000'000'000 / 48000;
    for (int i = 0; i < 20; ++i) CHECK(d.Filled(buffer, true, false).kind == D::Kind::kNone);
    CHECK(d.Filled(buffer, true, true).kind == D::Kind::kNone);
    for (int i = 0; i < 4; ++i) d.Filled(buffer, true, false);
    CHECK(d.Filled(buffer, true, true).kind == D::Kind::kNone);  // 85 ms
    for (int i = 0; i < 40; ++i) d.Filled(buffer, false, false);
    CHECK(d.Filled(buffer, true, true).kind == D::Kind::kNone);  // nothing delivered: the gap's matter
    for (int i = 0; i < 6; ++i) d.Filled(buffer, true, false);
    const D::Line l = d.Filled(buffer, true, true);
    CHECK(l.kind == D::Kind::kSilence && l.ns == 6 * buffer);
  }
  {  // the lines of a run are bounded
    D d;
    int lines = 0;
    for (uint32_t i = 1; i <= 1000; ++i) lines += d.Tick(i * 5 * ms, i * 5 * ms - 1, i).kind != D::Kind::kNone;
    CHECK(lines == int(D::kMaxLines));
  }
  std::printf(failed ? "audio_stall_diag_test: %d FAILED\n" : "audio_stall_diag_test: OK\n", failed);
  return failed != 0;
}
