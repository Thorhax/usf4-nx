// Port 519 (sasrt-nx's 2026-12-03 hand-off, its patch 5): smaa_edge_quad_ps.hlsl gives the same edges and mask as
// smaa_edge_ps.hlsl, modelled on the CPU in fp32.
//
// Both shaders are written out here line for line: the five-sample pass (SMAA's left, top, right and bottom luma steps,
// then the local contrast adaptation with the left-left and top-top lumas), and the four-sample one (the step to the
// horizontal neighbour in the pixel's own 2x2 quad from ddx_fine: odd lane minus even lane of the quad's row, each
// lane's luma from its own texel; the neighbour outside the quad fetched; the left luma fetched in the branch for an
// odd column). The samples are point samples clamped to the image, as the point clamp sampler gives; a helper lane
// past an odd-sized image's right edge samples the clamped last texel. Images: 8-bit colour (the targets SMAA runs on),
// even and odd sizes, random noise, flat areas with hard steps, and values on the threshold; thresholds 0.05, 0.1, 0.2.
// Every pixel's two edges and depth must match bit for bit.
//
// This checks the shader's arithmetic and its choice of lanes, not the GPU: the console's 16 comparisons (SASRT,
// banjo_renut_diag_smaa_compare_s, 0 pixels differ) did that. Not the vertical step: uam's dFdy reads 0 on deko3d.
//
// Build: clang++ -std=c++20 -O2 -ffp-contract=off -static tools/tests/smaa_quad_edges_test.cpp -o sqe && ./sqe
// (exit 0: all pass)
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <random>
#include <vector>

namespace {

struct Image {
  int w = 0, h = 0;
  std::vector<float> rgb;  // w * h * 3
  // A point sample clamped to the image (the point clamp sampler at texel centres).
  const float *At(int x, int y) const {
    x = x < 0 ? 0 : (x >= w ? w - 1 : x);
    y = y < 0 ? 0 : (y >= h ? h - 1 : y);
    return &rgb[(size_t(y) * w + x) * 3];
  }
  float L(int x, int y) const {
    const float *c = At(x, y);
    // dot(rgb, float3(0.2126, 0.7152, 0.0722)), the same expression in both passes.
    return c[0] * 0.2126f + c[1] * 0.7152f + c[2] * 0.0722f;
  }
};

struct Out {
  float ex = 0, ey = 0, depth = 0;
};

float Step(float edge, float x) { return x >= edge ? 1.0f : 0.0f; }

// smaa_edge_ps.hlsl.
Out FiveSample(const Image &im, int x, int y, float threshold) {
  const float L = im.L(x, y);
  const float Lleft = im.L(x - 1, y), Ltop = im.L(x, y - 1);
  float d[4];
  d[0] = std::fabs(L - Lleft);
  d[1] = std::fabs(L - Ltop);
  float ex = Step(threshold, d[0]), ey = Step(threshold, d[1]);
  const float Lright = im.L(x + 1, y), Lbottom = im.L(x, y + 1);
  d[2] = std::fabs(L - Lright);
  d[3] = std::fabs(L - Lbottom);
  const bool neighbour = Step(threshold, d[2]) + Step(threshold, d[3]) != 0.0f;
  if (ex + ey != 0.0f) {
    float mx = std::fmax(d[0], d[2]), my = std::fmax(d[1], d[3]);
    const float Lleftleft = im.L(x - 2, y), Ltoptop = im.L(x, y - 2);
    d[2] = std::fabs(Lleft - Lleftleft);
    d[3] = std::fabs(Ltop - Ltoptop);
    mx = std::fmax(mx, d[2]);
    my = std::fmax(my, d[3]);
    const float final_delta = std::fmax(mx, my);
    ex *= Step(final_delta, 2.0f * d[0]);
    ey *= Step(final_delta, 2.0f * d[1]);
  }
  const bool edge = ex + ey != 0.0f;
  return {ex, ey, edge ? 1.0f : (neighbour ? 0.5f : 0.0f)};
}

// smaa_edge_quad_ps.hlsl. A lane's luma is its own texel's (L of the clamped position, a helper lane's included).
Out FourSample(const Image &im, int x, int y, float threshold) {
  const float L = im.L(x, y);
  const int even = x & ~1, odd = x | 1;
  const float step_x = im.L(odd, y) - im.L(even, y);  // ddx_fine(L): odd lane minus even lane
  const bool odd_x = (x & 1) != 0;
  const float Lx = odd_x ? im.L(x + 1, y) : im.L(x - 1, y);
  const float Ltop = im.L(x, y - 1), Lbottom = im.L(x, y + 1);
  const float out_x = std::fabs(L - Lx);
  float d[4];
  d[0] = odd_x ? std::fabs(step_x) : out_x;
  d[2] = odd_x ? out_x : std::fabs(step_x);
  d[1] = std::fabs(L - Ltop);
  d[3] = std::fabs(L - Lbottom);
  float ex = Step(threshold, d[0]), ey = Step(threshold, d[1]);
  const bool neighbour = Step(threshold, d[2]) + Step(threshold, d[3]) != 0.0f;
  if (ex + ey != 0.0f) {
    float mx = std::fmax(d[0], d[2]), my = std::fmax(d[1], d[3]);
    const float Lleft = odd_x ? im.L(x - 1, y) : Lx;
    const float Lleftleft = im.L(x - 2, y), Ltoptop = im.L(x, y - 2);
    d[2] = std::fabs(Lleft - Lleftleft);
    d[3] = std::fabs(Ltop - Ltoptop);
    mx = std::fmax(mx, d[2]);
    my = std::fmax(my, d[3]);
    const float final_delta = std::fmax(mx, my);
    ex *= Step(final_delta, 2.0f * d[0]);
    ey *= Step(final_delta, 2.0f * d[1]);
  }
  const bool edge = ex + ey != 0.0f;
  return {ex, ey, edge ? 1.0f : (neighbour ? 0.5f : 0.0f)};
}

int failures = 0;
uint64_t pixels = 0, edge_pixels = 0, half_pixels = 0;

void Compare(const Image &im, float threshold, const char *what) {
  int bad = 0;
  for (int y = 0; y < im.h; ++y)
    for (int x = 0; x < im.w; ++x) {
      const Out a = FiveSample(im, x, y, threshold), b = FourSample(im, x, y, threshold);
      ++pixels;
      edge_pixels += a.depth == 1.0f;
      half_pixels += a.depth == 0.5f;
      if (a.ex != b.ex || a.ey != b.ey || a.depth != b.depth) {
        if (!bad)
          std::printf("FAIL: %s (%dx%d, threshold %.2f): pixel %d,%d: five %g %g %g, four %g %g %g\n", what, im.w, im.h,
                      threshold, x, y, a.ex, a.ey, a.depth, b.ex, b.ey, b.depth);
        ++bad;
      }
    }
  if (bad)
    ++failures;
}

Image Noise(std::mt19937 &rng, int w, int h) {
  Image im{w, h, std::vector<float>(size_t(w) * h * 3)};
  std::uniform_int_distribution<int> byte(0, 255);
  for (float &v : im.rgb)
    v = float(byte(rng)) / 255.0f;
  return im;
}

// Flat areas with hard steps: blocks of random size and colour, some differing by little.
Image Blocks(std::mt19937 &rng, int w, int h) {
  Image im{w, h, std::vector<float>(size_t(w) * h * 3)};
  std::uniform_int_distribution<int> byte(0, 255), size(1, 9), nudge(-30, 30);
  for (int y = 0; y < h;) {
    const int bh = size(rng);
    int base[3] = {byte(rng), byte(rng), byte(rng)};
    for (int x = 0; x < w;) {
      const int bw = size(rng);
      int c[3];
      for (int k = 0; k < 3; ++k) {
        c[k] = base[k] + nudge(rng);
        c[k] = c[k] < 0 ? 0 : (c[k] > 255 ? 255 : c[k]);
      }
      for (int yy = y; yy < y + bh && yy < h; ++yy)
        for (int xx = x; xx < x + bw && xx < w; ++xx)
          for (int k = 0; k < 3; ++k)
            im.rgb[(size_t(yy) * w + xx) * 3 + k] = float(c[k]) / 255.0f;
      x += bw;
    }
    y += bh;
  }
  return im;
}

// Grey steps of exactly the threshold's size and one 8-bit level either side.
Image ThresholdSteps(int w, int h, float threshold) {
  Image im{w, h, std::vector<float>(size_t(w) * h * 3)};
  const int levels[] = {0, int(std::lround(threshold * 255.0f)) - 1, int(std::lround(threshold * 255.0f)),
                        int(std::lround(threshold * 255.0f)) + 1};
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x) {
      const int v = levels[(x / 3 + y / 2) % 4] + ((x + y) % 5 == 0 ? 40 : 0);
      for (int k = 0; k < 3; ++k)
        im.rgb[(size_t(y) * w + x) * 3 + k] = float(v < 0 ? 0 : v) / 255.0f;
    }
  return im;
}

}  // namespace

int main() {
  std::mt19937 rng(519);
  const int sizes[][2] = {{1, 1}, {2, 2}, {3, 3}, {16, 9}, {17, 9}, {33, 17}, {64, 36}, {65, 37}, {127, 72}};
  const float thresholds[] = {0.05f, 0.1f, 0.2f};
  for (const auto &s : sizes)
    for (float t : thresholds) {
      for (int i = 0; i < 4; ++i) {
        Compare(Noise(rng, s[0], s[1]), t, "noise");
        Compare(Blocks(rng, s[0], s[1]), t, "blocks");
      }
      Compare(ThresholdSteps(s[0], s[1], t), t, "steps at the threshold");
    }
  // A 1843-wide strip (PGR3's docked width: odd) and a 1280x720 frame of blocks.
  Compare(Blocks(rng, 1843, 8), 0.1f, "blocks, 1843 wide");
  Compare(Blocks(rng, 1280, 720), 0.1f, "blocks, 1280x720");
  Compare(Noise(rng, 1280, 720), 0.1f, "noise, 1280x720");

  if (!edge_pixels || !half_pixels) {
    std::printf("FAIL: the images gave no edge or no neighbour-only pixels (%llu, %llu)\n",
                (unsigned long long)edge_pixels, (unsigned long long)half_pixels);
    ++failures;
  }
  if (failures)
    return 1;
  std::printf("smaa_quad_edges: all pass (%llu pixels, %llu with an edge, %llu neighbour-only)\n",
              (unsigned long long)pixels, (unsigned long long)edge_pixels, (unsigned long long)half_pixels);
  return 0;
}
