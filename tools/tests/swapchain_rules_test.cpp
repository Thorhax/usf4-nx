// Ports 1110 and 1113 (2026-12-26): plume_deko3d_swapchain_rules.h.
//  - 1110: a window as libnx keeps it (nwindowCreate, nwindowConfigureBuffer, nwindowReleaseBuffers, read from libnx.a's code): the
//    second swap chain on it registers its buffers with their own format, not 0; the first one is left alone.
//  - 1113: the interval a swap chain has on its own, which LSFG's Drain puts back.
//
// Build: clang++ -std=c++20 -O2 -static -I app/thirdparty/plume tools/tests/swapchain_rules_test.cpp -o srt && ./srt
#include "plume_deko3d_swapchain_rules.h"

#include <cstdio>

namespace {
int failures = 0;
void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

struct Window {
  uint64_t configured = 0;
  uint32_t width = 1280, height = 720, format = ~0u, usage = 0;
  uint32_t registered = 0;  // the format the display was given for the buffers
  void Configure(uint32_t slot, uint32_t buffer_format) {
    if (format == ~0u)
      format = buffer_format;
    registered = format;
    configured |= 1ull << slot;
  }
  void Release() {  // stp cur_slot = -1, width = 0; stp height = 0, format = 0; usage = 0
    configured = 0;
    width = height = format = usage = 0;
  }
};
void MakeSwapChain(Window &w, bool fixed) {
  if (fixed && plume::WindowFormatLeftUnset(w.configured, w.format))
    w.format = plume::kWindowFormatNotSet;
  for (uint32_t i = 0; i < 3; ++i)
    w.Configure(i, 5);  // BGRA8's
}
}  // namespace

int main() {
  Window before, after;
  MakeSwapChain(before, false);
  MakeSwapChain(after, true);
  Check(before.registered == 5 && after.registered == 5, "the first swap chain: the buffers' own format either way");
  for (int turn = 0; turn < 3; ++turn) {  // docked, undocked, docked
    before.Release();
    after.Release();
    MakeSwapChain(before, false);
    MakeSwapChain(after, true);
    Check(before.registered == 0, "without the rule a swap chain made again asks for format 0 (the refusal)");
    Check(after.registered == 5, "with it, the buffers' own format");
  }
  Check(!plume::WindowFormatLeftUnset(0, ~0u), "a new window is left alone");
  Check(!plume::WindowFormatLeftUnset(7, 0), "a window with buffers is left alone");
  Check(!plume::WindowFormatLeftUnset(0, 5), "a format somebody set is left alone");

  using plume::SwapChainInterval;
  Check(SwapChainInterval(false, 1) == 0 && SwapChainInterval(false, 2) == 0, "vsync off: 0");
  Check(SwapChainInterval(true, 0) == 1 && SwapChainInterval(true, 1) == 1, "vsync on: one refresh at least");
  Check(SwapChainInterval(true, 2) == 2 && SwapChainInterval(true, 4) == 4 && SwapChainInterval(true, 9) == 4,
        "vsync on: banjo_deko3d_swap_interval, 4 at most");
  // Port 1123: every image whole, aligned and apart from the others, inside the block; the block no longer than that.
  for (const uint32_t bytes : {1u, 4096u, 3686400u, 3735552u, 8294400u, 8847360u})
    for (const uint32_t align : {512u, 4096u, 65536u, 131072u})
      for (const uint32_t count : {1u, 2u, 3u, 4u}) {
        const plume::SwapImagesBlock b = plume::SwapImagesTogether(bytes, align, 4096, count);
        Check(b.step >= bytes && b.step % align == 0 && b.step % 4096 == 0 && b.step - bytes < (align > 4096 ? align : 4096),
              "one block: the step");
        Check(b.bytes % 4096 == 0 && uint64_t(b.step) * (count - 1) + bytes <= b.bytes &&
                  b.bytes - (uint64_t(b.step) * (count - 1) + bytes) < 4096,
              "one block: its size");
      }
  Check(!plume::SwapImagesTogether(0, 4096, 4096, 3).bytes && !plume::SwapImagesTogether(4096, 4096, 4096, 0).bytes &&
            !plume::SwapImagesTogether(0xFFFFFFFFu, 4096, 4096, 3).bytes && !plume::SwapImagesTogether(4096, 6000, 4096, 3).bytes,
        "one block: refused where it makes no sense");
  std::printf("swapchain_rules_test: %s\n", failures ? "FAIL" : "PASS");
  return failures != 0;
}
