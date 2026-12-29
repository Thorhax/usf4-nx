// Port 2028 (juiced2-nx, EN07Z, 2026-12-28): how small the memory governor may make the XMA frame cache (port 329: half of
// banjo_xma_frame_cache_mb while memory is low, a quarter while it is critical). That was made for Blur's 384 MB; the default 24 MB
// were left with 6, and the decoder did again what the cache had answered: Juiced 2's hit rate fell from 100 % to 18 % (5,170
// decodes more a second on the peer's log) and its sound broke up, for 18 MB. A cache keeps at least 'floor' bytes, or all it has.
// Pure (tools/tests/xma_cache_limit_test.cpp).
#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>

namespace rex::audio::xma {

// The cap of a cache of 'full' bytes held at 'percent' of them; 0: no cap.
constexpr size_t FrameCacheCap(size_t full, uint32_t percent, size_t floor) {
  if (percent >= 100) return 0;
  return std::max(full / 100 * std::max<uint32_t>(percent, 1), std::min(full, floor));
}

}  // namespace rex::audio::xma
