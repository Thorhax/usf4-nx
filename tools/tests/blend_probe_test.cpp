// Port 1543 (renut_diag_blend_exact): the probe's colours (shaders/host/blend_probe_ps.hlsl, the same numbers here) do ask what they
// are to ask: they stay from 0 to 1, stand on both sides of the middle between every two steps of an 8-bit and a 10-bit channel, close
// enough that a blender which takes the source as a 16-bit float, or rounds it to 12 bits, first gives another step (one that rounds it
// to 16 bits first gives the same: 65535 is 255 times an odd number); and the comparison sees every byte.
//   g++ -std=c++20 -O2 -I app/src tools/tests/blend_probe_test.cpp -o blend_probe_test && ./blend_probe_test
#include <cmath>
#include <cstdio>
#include <vector>

#include "../../app/src/renut_engine/gpu/render/blend_probe.h"

static int g_bad = 0;
static void Check(bool ok, const char *what) {
  if (!ok)
    ++g_bad, std::printf("FAILED: %s\n", what);
}

// To 11 significant bits, half to even, as a 16-bit float (nothing here is below its smallest normal number that matters).
static double Half(double v) {
  if (v <= 0)
    return 0;
  int e;
  const double m = std::frexp(v, &e);
  return std::ldexp(std::nearbyint(m * 2048.0) / 2048.0, e);
}

static uint32_t Step(double v, uint32_t top) { return uint32_t(std::floor(v * top + 0.5)); }

int main() {
  constexpr uint32_t kAll = 1u << 20;
  std::vector<uint8_t> below8(256), above8(256), below10(1024), above10(1024);
  uint32_t twice16 = 0, half = 0, half10 = 0, twice12 = 0, outside = 0;
  for (uint32_t n = 0; n < kAll; ++n) {
    const uint32_t eighth = n / 255u, tenth = n / 1023u;
    const float even = float(n) / 1048575.0f;
    const float at8 = (float(n - eighth * 255u) + 0.5f) / 255.0f + (float(eighth) - 2056.0f) / 8388608.0f;
    const float at10 = (float(n - tenth * 1023u) + 0.5f) / 1023.0f + (float(tenth) - 512.0f) / 8388608.0f;
    for (const float v : {even, at8, at10})
      outside += !(v >= 0.0f && v <= 1.0f);
    const uint32_t k8 = n - eighth * 255u, k10 = n - tenth * 1023u;
    (Step(at8, 255) > k8 ? above8 : below8)[k8] = 1;
    (Step(at10, 1023) > k10 ? above10 : below10)[k10] = 1;
    twice16 += Step(Step(at8, 65535) / 65535.0, 255) != Step(at8, 255);
    half += Step(Half(at8), 255) != Step(at8, 255);
    half10 += Step(Half(at10), 1023) != Step(at10, 1023);
    twice12 += Step(Step(at8, 4095) / 4095.0, 255) != Step(at8, 255);
  }
  Check(outside == 0, "every colour from 0 to 1");
  uint32_t sides8 = 0, sides10 = 0;
  for (uint32_t k = 0; k < 255; ++k)
    sides8 += below8[k] && above8[k];
  for (uint32_t k = 0; k < 1023; ++k)
    sides10 += below10[k] && above10[k];
  Check(sides8 == 255, "both sides of every middle of 8 bits");
  Check(sides10 == 1023, "both sides of every middle of 10 bits");
  Check(twice16 == 0, "a source rounded to 16 bits first gives the same steps");
  Check(half > 1000 && half10 > 1000, "a source made a 16-bit float first shows");
  Check(twice12 > 1000, "a source rounded to 12 bits first shows");

  uint32_t seen = 0, wanted = 0;
  for (const size_t bytes : {size_t(4), size_t(8)}) {
    constexpr size_t kPixels = 300;
    std::vector<uint8_t> a(kPixels * bytes), b;
    for (size_t i = 0; i < a.size(); ++i)
      a[i] = uint8_t(i * 37 + (i >> 8));
    b = a;
    Check(renut::gpu::CompareBlendProbe(a.data(), b.data(), kPixels, bytes).pixels == 0, "the same bytes are the same");
    for (size_t i = 0; i < a.size(); ++i) {  // each byte alone, with a second one further on
      b[i] ^= 1;
      const size_t last = kPixels * bytes - 1;
      b[last] ^= 0x80;
      const auto d = renut::gpu::CompareBlendProbe(a.data(), b.data(), kPixels, bytes);
      seen += d.first == i / bytes && d.pixels == (i / bytes == kPixels - 1 ? 1u : 2u);
      ++wanted;
      b[last] ^= 0x80;
      b[i] ^= 1;
    }
  }
  Check(seen == wanted, "every byte's difference, its pixel and the count");
  std::printf("%s: %u colours, %u (8 bits) and %u (10 bits) of them show a 16-bit float first, %u a source of 12 bits, %u bytes compared\n",
              g_bad ? "FAILED" : "ok", kAll, half, half10, twice12, wanted);
  return g_bad != 0;
}
