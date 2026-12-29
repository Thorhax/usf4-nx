// Port 953 (hydro-thunder-nx): rex/audio/repeat_mute.h, audio_switch_mute_repeats.
//  - a buffer whose blocks differ from the buffer before is never changed (the guest mixer running);
//  - a buffer that repeats the one before it: its first block is let through (one repeat), the second and later muted, the first
//    muted block fading its first 128 frames out (monotonic to the end of the fade) and zero after, later ones all zero;
//  - silence repeated is not a repeat (nothing to mute); a repeated buffer after a real one starts the count again;
//  - the first real block after a muted run fades its first 96 frames in (0 at the first frame, then the block's own values scaled);
//  - the previous buffer is the raw mix, not the muted one (a run of repeats stays muted until a block really differs);
//  - a null buffer is ignored. Everything is constexpr, so the cases below are static_asserts: a syntax-only compile runs them.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/audio_repeat_mute_test.cpp -o arm && ./arm
#include "rex/audio/repeat_mute.h"

#include <array>
#include <cstdint>
#include <cstdio>

using rex::audio::RepeatMute;
using Buffer = std::array<int16_t, RepeatMute::kBufferSamples>;

// A buffer whose samples depend on `seed` and the position: no block equals another block, and two seeds never agree.
constexpr Buffer Make(int seed) {
  Buffer b{};
  for (size_t i = 0; i < b.size(); ++i)
    b[i] = int16_t(1000 + ((int(i) * 7 + seed * 131 + int(i / RepeatMute::kBlockSamples) * 17) % 20000));
  return b;
}

constexpr bool Equal(const Buffer &a, const Buffer &b) {
  for (size_t i = 0; i < a.size(); ++i)
    if (a[i] != b[i])
      return false;
  return true;
}

// Real, then the same twice more: the first repeat (one) passes, the second is muted.
constexpr bool RunOfRepeats() {
  RepeatMute m;
  Buffer a = Make(1), raw = a;
  if (m.Process(a.data()) != 0 || !Equal(a, raw))
    return false;  // the first buffer: nothing before it to repeat (the previous one is silence)
  Buffer r1 = raw;
  if (m.Process(r1.data()) != 3 || m.Muted() == false)  // blocks 1..3 of the first repeat are repeat 2, 3, 4: the first block is repeat 1
    return false;
  return true;
}

constexpr bool Unchanged() {
  RepeatMute m;
  for (int s = 1; s < 12; ++s) {
    Buffer b = Make(s), raw = b;
    if (m.Process(b.data()) != 0 || !Equal(b, raw) || m.Muted())
      return false;
  }
  return true;
}

constexpr bool Silence() {
  RepeatMute m;
  Buffer z{};
  for (int i = 0; i < 6; ++i)
    if (m.Process(z.data()) != 0 || m.Muted())
      return false;
  return true;
}

constexpr bool Fades() {
  RepeatMute m;
  Buffer real = Make(2);
  Buffer first = real;
  m.Process(first.data());
  Buffer rep = real;
  m.Process(rep.data());  // block 0 is repeat 1 (kept); blocks 1, 2, 3 are repeats 2..4
  // block 0 untouched
  for (size_t i = 0; i < RepeatMute::kBlockSamples; ++i)
    if (rep[i] != real[i])
      return false;
  // block 1 is the first muted: fade out over 128 frames, then zero
  const int16_t *b1 = rep.data() + RepeatMute::kBlockSamples;
  const int16_t *r1 = real.data() + RepeatMute::kBlockSamples;
  for (size_t f = 0; f < RepeatMute::kFadeOutFrames; ++f) {
    const int32_t want = (int32_t(r1[f * 2]) * int32_t(RepeatMute::kFadeOutFrames - f)) / int32_t(RepeatMute::kFadeOutFrames);
    if (b1[f * 2] != want)
      return false;
    if (f > 0 && !(b1[f * 2] <= b1[(f - 1) * 2]))
      return false;  // the fade only goes down
  }
  for (size_t i = RepeatMute::kFadeOutFrames * 2; i < RepeatMute::kBlockSamples; ++i)
    if (b1[i] != 0)
      return false;
  // blocks 2 and 3 all zero
  for (size_t i = 2 * RepeatMute::kBlockSamples; i < RepeatMute::kBufferSamples; ++i)
    if (rep[i] != 0)
      return false;
  // a third copy: still muted, nothing but zeros (the previous is the raw mix, so the repeat goes on)
  Buffer rep2 = real;
  if (m.Process(rep2.data()) != 4 || !m.Muted())
    return false;
  for (size_t i = 0; i < rep2.size(); ++i)
    if (rep2[i] != 0)
      return false;
  // a real buffer after it: its first block fades in over 96 frames, the rest is untouched
  Buffer next = Make(9), raw = next;
  if (m.Process(next.data()) != 1 || m.Muted())
    return false;
  for (size_t f = 0; f < RepeatMute::kFadeInFrames; ++f)
    if (next[f * 2] != int16_t((int32_t(raw[f * 2]) * int32_t(f)) / int32_t(RepeatMute::kFadeInFrames)))
      return false;
  if (next[0] != 0)
    return false;
  for (size_t i = RepeatMute::kFadeInFrames * 2; i < next.size(); ++i)
    if (next[i] != raw[i])
      return false;
  return true;
}

// A repeat that is not in a row with another (the guest's mixer back after one buffer) is let through: real, repeat, real, repeat.
constexpr bool IsolatedRepeat() {
  RepeatMute m;
  Buffer a = Make(3), c = Make(4);
  Buffer x = a;
  m.Process(x.data());
  Buffer y = c;
  m.Process(y.data());
  Buffer z = a;  // not the buffer before (c): nothing repeats
  if (m.Process(z.data()) != 0 || !Equal(z, a))
    return false;
  return true;
}

// Only the block positions that repeat are muted: a buffer whose blocks 0 and 1 repeat and 2, 3 are new.
constexpr bool PartialRepeat() {
  RepeatMute m;
  Buffer a = Make(5);
  Buffer x = a;
  m.Process(x.data());
  Buffer b = Make(6);
  for (size_t i = 0; i < 2 * RepeatMute::kBlockSamples; ++i)
    b[i] = a[i];  // blocks 0 and 1 as before
  Buffer raw = b;
  m.Process(b.data());
  // block 0: repeat 1 (kept); block 1: repeat 2 (muted, faded out); blocks 2, 3: real, the first one fades in
  for (size_t i = 0; i < RepeatMute::kBlockSamples; ++i)
    if (b[i] != raw[i])
      return false;
  if (b[RepeatMute::kBlockSamples + RepeatMute::kBlockSamples - 1] != 0)
    return false;
  if (b[2 * RepeatMute::kBlockSamples] != 0)  // first frame of the fade in
    return false;
  for (size_t i = 3 * RepeatMute::kBlockSamples; i < RepeatMute::kBufferSamples; ++i)
    if (b[i] != raw[i])
      return false;
  return !m.Muted();
}

static_assert(RunOfRepeats());
static_assert(Unchanged());
static_assert(Silence());
static_assert(Fades());
static_assert(IsolatedRepeat());
static_assert(PartialRepeat());
static_assert(RepeatMute{}.Process(nullptr) == 0);
static_assert(RepeatMute::kMuteAfter == 2 && RepeatMute::kFadeOutFrames <= RepeatMute::kBlockFrames);

int main() {
  const bool ok[] = {RunOfRepeats(), Unchanged(), Silence(), Fades(), IsolatedRepeat(), PartialRepeat()};
  int failures = 0;
  for (bool k : ok)
    failures += k ? 0 : 1;
  std::printf(failures ? "audio_repeat_mute_test: %d FAILURE(S)\n" : "audio_repeat_mute_test: OK\n", failures);
  return failures ? 1 : 0;
}
