// Port 2028: rex/audio/xma/cache_limit.h, what the memory governor leaves of the XMA frame cache.
//   clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/xma_cache_limit_test.cpp -o t && ./t
#include <rex/audio/xma/cache_limit.h>

#include <cstdio>
#include <initializer_list>

int main() {
  using rex::audio::xma::FrameCacheCap;
  constexpr size_t MB = 1u << 20;
  int bad = 0;
  for (size_t full : {size_t(1), size_t(4), size_t(24), size_t(64), size_t(128), size_t(384), size_t(512)})
    for (uint32_t percent : {0u, 1u, 25u, 50u, 99u, 100u, 200u})
      for (size_t floor : {size_t(0), size_t(24), size_t(512)}) {
        const size_t cap = FrameCacheCap(full * MB, percent, floor * MB);
        if (percent >= 100) {
          bad += cap != 0;
          continue;
        }
        const size_t before = full * MB / 100 * (percent ? percent : 1);
        bad += !cap || cap > full * MB || cap < before || (cap < floor * MB && cap != full * MB);
        bad += floor == 0 && cap != before;                                   // 0: as before the port
        bad += cap > before && cap != (floor < full ? floor : full) * MB;    // never more than the floor asks
      }
  bad += FrameCacheCap(24 * MB, 25, 24 * MB) != 24 * MB;                     // the default cache is left alone
  bad += FrameCacheCap(384 * MB, 25, 24 * MB) != 384 * MB / 100 * 25;        // Blur's goes to a quarter as before
  bad += FrameCacheCap(64 * MB, 25, 24 * MB) != 24 * MB;
  std::printf("xma_cache_limit_test: %s\n", bad ? "FAILED" : "ok");
  return bad != 0;
}
