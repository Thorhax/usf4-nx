// Port 1032: app/src/cpu/movie_black_rule.h (burnout-nx): an H.265 movie nothing decodes is black, not a hang.
//
// Build: clang++ -std=c++20 -O2 -static tools/tests/movie_black_rule_test.cpp -o mbr && ./mbr
#include "../../app/src/cpu/movie_black_rule.h"

#include <cstdio>
#include <vector>

using namespace renut;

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
  Check(ShowMovieBlack(true, true, false, false, 1), "no decoder: from the first frame");
  Check(!ShowMovieBlack(true, true, true, false, 7) && ShowMovieBlack(true, true, true, false, 8),
        "a decoder that is open: after eight frames without a picture");
  Check(!ShowMovieBlack(true, true, true, true, 100), "a movie that had a picture keeps it");
  Check(!ShowMovieBlack(true, false, false, false, 100), "WMV3: as before");
  Check(!ShowMovieBlack(false, true, false, false, 100), "off: as before");

  std::vector<uint8_t> p(8 * 4 * 3 / 2 + 4, 7);
  Check(FillBlackI420(p.data(), 8, 4, 48), "it fits");
  bool good = true;
  for (size_t i = 0; i < p.size(); ++i) good &= p[i] == (i < 32 ? 16 : i < 48 ? 128 : 7);
  Check(good, "Y 16, U and V 128, nothing past the size");
  p.assign(p.size(), 7);
  Check(!FillBlackI420(p.data(), 8, 4, 47) && !FillBlackI420(p.data(), 0, 4, 48) && !FillBlackI420(nullptr, 8, 4, 48) &&
            !FillBlackI420(p.data(), 0xFFFFFFFFu, 0xFFFFFFFFu, 48) && p[0] == 7,
        "a size that does not fit: nothing written");
  if (failures == 0) std::printf("movie_black_rule_test: ok\n");
  return failures ? 1 : 0;
}
