// Port 543 (wwe2k14-nx v1.0.1): rex/input/rumble_shaper.h: the 360 motor values shaped into HD rumble. Checks that a hit kicks, a held rumble fades
// out (constant rumble during play goes quiet), background values under the gate are silent, a release fades and ends
// at exact silence, a pulse shorter than a step is still felt, pitch follows
// strength, the hands are weighted, and a still output compares equal (so the driver stops sending). Prints a short
// trace of a slam for tuning by eye.
//
//   clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/rumble_shaper_test.cpp -o rst && ./rst (exit 0: all pass)
#include <cmath>
#include <cstdio>

#include <rex/input/rumble_shaper.h>

namespace rex::input {
// input_system.cpp's, not linked here.
RumbleTuning RumbleTuningFromCvars() { return {}; }
uint32_t RumbleHoldMs() { return 0; }
}  // namespace rex::input

namespace {

int failures = 0;

void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

}  // namespace

int main() {
  using namespace rex::input;
  const RumbleTuning t;  // the defaults, as in sa2_switch.toml
  constexpr float kDt = 8.0f;

  {
    RumbleShaper s;
    Check(s.Output(t).silent() && s.idle(), "starts silent");
    s.Step(65535, 0, 65535, 0, kDt, t);
    const RumbleFrame hit = s.Output(t);
    Check(hit.hand[0].amp_low > 0.49f, "a full slam hits at full strength in the left hand");
    Check(hit.hand[1].amp_low < hit.hand[0].amp_low, "the heavy motor favours the left hand");
    Check(hit.hand[0].freq_low <= t.low_hz_hit + 1.0f, "a full slam drops the low band to its hit pitch");
    Check(hit.hand[0].amp_high > 0.0f && hit.hand[0].freq_high > 200.0f, "the heavy motor adds a high-band edge");
    std::printf("slam, held (ms: left low amp/Hz, left high amp/Hz)\n");
    for (int i = 0; i < 200; ++i) {
      if (i % 8 == 0 && i < 128) {
        const RumbleValue& v = s.Output(t).hand[0];
        std::printf("  %4.0f: %.2f/%3.0f  %.2f/%3.0f\n", i * kDt, v.amp_low, v.freq_low, v.amp_high, v.freq_high);
      }
      s.Step(65535, 0, 0, 0, kDt, t);
    }
    const float held = s.Output(t).hand[0].amp_low;
    Check(held < hit.hand[0].amp_low, "a held rumble settles below the hit");
    Check(held < 0.02f, "...and a held rumble fades out (no constant buzz)");
    RumbleFrame prev = s.Output(t);
    s.Step(65535, 0, 0, 0, kDt, t);
    Check(prev == s.Output(t), "a settled rumble stops changing (no sends)");

    // A second slam while held is felt again in full.
    s.Step(0, 0, 0, 0, kDt, t);
    for (int i = 0; i < 10; ++i) s.Step(0, 0, 0, 0, kDt, t);
    s.Step(65535, 0, 65535, 0, kDt, t);
    Check(s.Output(t).hand[0].amp_low > 0.49f, "a new hit after a held one is felt in full");
    s.Step(65535, 0, 0, 0, kDt, t);
    s.Step(0, 0, 0, 0, kDt, t);
    const float falling = s.Output(t).hand[0].amp_low;
    Check(falling > 0.0f && falling < t.cap, "a release fades rather than cuts");
    for (int i = 0; i < 60; ++i) s.Step(0, 0, 0, 0, kDt, t);
    Check(s.idle() && s.Output(t) == RumbleFrame{}, "a release ends at exact silence");
  }

  {
    RumbleShaper s;
    // The game set the light motor and cleared it again between two steps.
    s.Step(0, 0, 0, 40000, kDt, t);
    const RumbleFrame f = s.Output(t);
    Check(f.hand[1].amp_high > 0.1f, "a pulse shorter than a step is still felt");
    Check(f.hand[1].amp_high > f.hand[0].amp_high, "the light motor favours the right hand");
    Check(f.single.amp_high >= f.hand[1].amp_high, "a lone Joy-Con gets the motor in full");
  }

  {
    RumbleShaper soft, hard;
    soft.Step(0, 30000, 0, 30000, kDt, t);
    hard.Step(0, 65535, 0, 65535, kDt, t);
    Check(soft.Output(t).hand[1].freq_high < hard.Output(t).hand[1].freq_high, "a stronger light motor is brighter");
    Check(soft.Output(t).hand[1].amp_high < 0.6f * hard.Output(t).hand[1].amp_high, "a light buzz stays light (curve)");
  }

  {
    // Light moments are feelable (floor), full values reach the cap but no further.
    RumbleShaper light, full;
    light.Step(6000, 0, 6000, 0, kDt, t);
    full.Step(65535, 0, 65535, 0, kDt, t);
    Check(light.Output(t).hand[0].amp_low >= 0.09f, "a light value is felt at least at the floor");
    Check(full.Output(t).hand[0].amp_low <= t.cap + 0.01f, "a full value stops at the cap");
    std::printf("onset amp_low by motor value (left hand):");
    for (int pct : {5, 10, 25, 50, 75, 100}) {
      RumbleShaper s;
      const uint16_t v = uint16_t(65535 * pct / 100);
      s.Step(v, 0, v, 0, kDt, t);
      std::printf(" %d%%=%.2f", pct, s.Output(t).hand[0].amp_low);
    }
    std::printf("\n");
  }

  {
    RumbleShaper s;
    for (int i = 0; i < 100; ++i) s.Step(2000, 2000, 2000, 2000, kDt, t);
    Check(s.Output(t).silent(), "a value under the gate is silent");
    RumbleShaper b;
    for (int i = 0; i < 200; ++i) b.Step(9000, 9000, 9000, 9000, kDt, t);
    Check(b.Output(t).hand[0].amp_low <= 0.02f, "a held background value fades out");
  }

  {
    // A zero from the game is silent promptly, kick included.
    RumbleShaper s;
    s.Step(65535, 65535, 65535, 65535, kDt, t);
    int steps = 0;
    while (!s.Output(t).silent() && steps < 100) {
      s.Step(0, 0, 0, 0, kDt, t);
      ++steps;
    }
    std::printf("full slam to silence after a zero: %d ms\n", int(steps * kDt));
    Check(steps * kDt <= 160.0f, "a zero is silent within 160 ms");
  }

  {
    RumbleTuning off = t;
    off.strength = 0.0f;
    RumbleShaper s;
    s.Step(65535, 65535, 65535, 65535, kDt, off);
    Check(s.Output(off).silent(), "strength 0 is silent");
  }

  {
    // Guards: a bad step (negative, NaN, huge) does not break the state; a stall counts as 1 s at most.
    RumbleShaper s;
    s.Step(65535, 65535, 65535, 65535, -50.0f, t);
    const RumbleFrame f = s.Output(t);
    Check(f.hand[0].amp_low > 0.0f && f.hand[0].amp_low <= 1.0f, "a negative step is no time (still a valid hit)");
    s.Step(0, 0, 0, 0, std::nanf(""), t);
    Check(s.Output(t).hand[0].amp_low >= 0.0f && s.Output(t).hand[0].amp_low <= 1.0f, "a NaN step stays in range");
    s.Step(0, 0, 0, 0, 1e9f, t);
    s.Step(0, 0, 0, 0, 1e9f, t);
    Check(s.idle() && s.Output(t).silent(), "a huge step releases to exact silence");
    // Out-of-range tuning is clamped, never over 1.
    RumbleTuning odd = t;
    odd.gate = 5.0f;
    odd.cap = 9.0f;
    odd.floor = -3.0f;
    odd.gamma = 0.0f;
    odd.strength = 7.0f;
    odd.sustain = 7.0f;
    odd.kick = 7.0f;
    RumbleShaper o;
    o.Step(65535, 65535, 65535, 65535, kDt, odd);
    const RumbleFrame of = o.Output(odd);
    Check(of.hand[0].amp_low <= 1.0f && of.hand[0].amp_high <= 1.0f && of.hand[1].amp_low <= 1.0f,
          "an out-of-range tuning stays within 0-1");
    Check(of.hand[0].freq_low >= 41.0f && of.hand[0].freq_low <= 626.0f && of.hand[0].freq_high >= 82.0f &&
              of.hand[0].freq_high <= 1252.0f,
          "...and the frequencies within the actuator's range");
  }

  {
    // The defaults are WWE 2K14's 1.0.1 values (the cvars' defaults in input_system.cpp are these in percent).
    Check(t.strength == 1.00f && t.floor == 0.10f && t.cap == 0.65f && t.gamma == 1.6f && t.gate == 0.04f,
          "defaults: strength 100, floor 10, cap 65, gamma 160, gate 4");
    Check(t.blend == 0.15f && t.other_hand == 0.70f && t.kick == 0.40f && t.kick_ms == 80.0f && t.sustain == 0.60f,
          "defaults: blend 15, other hand 70, kick 40 / 80 ms, sustain 60");
    Check(t.fade_ms == 450.0f && t.fade_floor == 0.0f && t.release_ms == 30.0f, "defaults: fade 450 ms, release 30 ms");
    Check(t.low_hz == 160.0f && t.low_hz_hit == 120.0f && t.high_hz == 260.0f && t.high_hz_hit == 320.0f,
          "defaults: low 160-120 Hz, high 260-320 Hz");
  }

  std::printf(failures ? "%d failure(s)\n" : "all passed\n", failures);
  return failures ? 1 : 0;
}
