// Port 1680 (host code round 2, 2026-12-27): sdk/include/rex/audio/stereo_out.h, as SwitchAudioDriver uses it (CopyFrame when the game
// delivers a frame, FoldToPcm when it is mixed; its NEON through simde's), against the way before it: the whole frame copied,
// conversion.h's fold of all six channels, pcm_out.h's MixToPcm. The 16-bit samples must be the same, and what the counters are told:
// the peak, "sounding", and that a frame with a NaN or an infinity in a channel that is heard is sent the old way.
//
//   export PATH=/c/devkitPro/msys2/clang64/bin:$PATH
//   clang++ -std=c++23 -O2 -mssse3 -ffp-contract=off -I sdk/thirdparty/simde -I sdk/include tools/tests/stereo_out_test.cpp -o out/stereo_out_test.exe
#define SIMDE_ARM_NEON_A32V7_ENABLE_NATIVE_ALIASES
#define SIMDE_ARM_NEON_A64V8_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>

#include <cmath>
// (as pcm_out_test.cpp: simde's own takes a value past int32's end for INT_MIN)
static int32x4_t Fcvtns(float32x4_t v) {
  float f[4];
  int32_t n[4];
  vst1q_f32(f, v);
  for (int i = 0; i < 4; ++i)
    n[i] = std::isnan(f[i]) ? 0 : f[i] >= 2147483648.0f ? INT32_MAX : f[i] <= -2147483648.0f ? INT32_MIN : int32_t(std::nearbyint(f[i]));
  return vld1q_s32(n);
}
#undef vcvtnq_s32_f32
#define vcvtnq_s32_f32 Fcvtns
#define REX_PCM_OUT_NEON
#define REX_STEREO_OUT_NEON
#include <rex/audio/conversion.h>
#include <rex/audio/pcm_out.h>
#include <rex/audio/stereo_out.h>

#include <bit>
#include <cstdio>
#include <random>
#include <vector>

using namespace rex::audio;

int main() {
  constexpr size_t kN = 256;
  std::mt19937 r(1680);
  size_t frames = 0, bad = 0, old_way = 0, parts_seen[3] = {};
  const uint32_t special[] = {0x7F800000u, 0xFF800000u, 0x7FC00000u, 0xFFC00001u, 0x7F7FFFFFu, 0xFF7FFFFFu, 0x00000001u, 0x80000001u, 0x80000000u, 0x3F800000u};
  alignas(64) float from[6 * kN], kept[6 * kN], whole[6 * kN], mix[2 * kN];
  for (int round = 0; round < 60000; ++round, ++frames) {
    // a frame: each channel silent (+0 and -0), quiet, usual, loud, or with special words
    bool heard_wild = false;
    StereoFold fold;
    if (r() % 2) fold.lfe = r() % 3 ? 0.5f : -0.25f;
    if (r() % 4 == 0) fold = {float(r() % 100) / 50.0f, float(r() % 100) / 50.0f, float(r() % 3) / 2.0f, float(r() % 100) / 60.0f};
    const float gain = r() % 3 ? 1.0f : float(r() % 1000) / 300.0f;
    const uint32_t silent = r() % 3 == 0 ? 0x3C : r() % 3 == 0 ? 0x0C : r();
    for (int c = 0; c < 6; ++c) {
      const int kind = (silent >> c) & 1 ? 0 : 1 + int(r() % 4);
      const uint32_t wild_at = r() % 300;
      for (size_t i = 0; i < kN; ++i) {
        float v = 0.0f;
        if (kind == 0) v = r() % 2 ? -0.0f : 0.0f;
        else if (kind == 1) v = (float(int32_t(r())) / 2147483648.0f) * 1e-4f;
        else if (kind == 2) v = float(int32_t(r())) / 2147483648.0f;
        else if (kind == 3) v = float(int32_t(r())) / 500000000.0f;
        else v = i == wild_at ? std::bit_cast<float>(special[r() % 10]) : float(int32_t(r())) / 2147483648.0f;
        if (kind == 0 && r() % 5000 == 0) v = 1e-30f;  // silence but for one word
        if (!std::isfinite(v) && (c != 3 || fold.lfe != 0.0f)) heard_wild = true;
        from[c * kN + i] = std::bit_cast<float>(__builtin_bswap32(std::bit_cast<uint32_t>(v)));
      }
    }
    std::memcpy(whole, from, sizeof(whole));
    std::memset(kept, 0x55, sizeof(kept));  // (what the frame before left)
    const FrameParts parts = stereo_out::CopyFrame(kept, from, r() % 8 == 0);
    ++parts_seen[int(parts)];
    // the old way
    int16_t old_pcm[2 * kN], pcm[2 * kN];
    uint32_t non_finite = 0;
    MixSeen seen;
    conversion::sequential_6_BE_to_interleaved_2_LE(mix, whole, kN, fold, gain, &non_finite);
    MixToPcmScalar(mix, old_pcm, 2 * kN, seen);
    // the new one
    const stereo_out::Folded f = stereo_out::FoldToPcm(kept, kept, parts, fold, fold.scale * gain, pcm);
    if (f.top >= 0x7F800000u) {
      ++old_way;
      continue;
    }
    if (heard_wild) ++bad;  // a word that is not finite went unseen
    if (std::memcmp(pcm, old_pcm, sizeof(pcm)) != 0) ++bad;
    if (std::min(std::bit_cast<float>(f.top), 1.0f) != seen.peak || f.sounding != seen.sounding || seen.saturated != 0) ++bad;
    bool any = false;
    for (float v : mix) any |= v != 0.0f;
    if (any != (f.top != 0)) ++bad;  // NoteGuestGap's question
  }
  std::printf("%zu frames (%zu front only, %zu with the rears, %zu whole; %zu the old way), %zu wrong\n", frames, parts_seen[0], parts_seen[1], parts_seen[2], old_way, bad);
  return bad || !parts_seen[0] || !parts_seen[1] || !parts_seen[2] || !old_way;
}
