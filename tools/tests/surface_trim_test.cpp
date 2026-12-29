// Port 1063: renut_surface_trim_width / _height (render/surface_trim.h): the lists, what is not taken, and that a trimmed target
// keeps the EDRAM tiles of the D3D surface when the rounding to tiles made it.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/surface_trim_test.cpp -o t && ./t
#include "renut_engine/gpu/render/surface_trim.h"

#include <cstdio>

using namespace renut::gpu;

int main() {
  int bad = 0;
  const auto expect = [&](bool ok, const char *what) {
    if (!ok) {
      std::printf("FAIL: %s\n", what);
      ++bad;
    }
  };
  std::vector<std::string> no;
  auto w = ParseSurfaceTrims("1040:1024, 560 : 512", kSurfaceTrimTileWidth, &no);
  expect(w.size() == 2 && no.empty() && w[0].from == 1040 && w[0].to == 1024 && w[1].from == 560 && w[1].to == 512, "a list");
  expect(TrimmedSurfaceSize(w, 1040) == 1024 && TrimmedSurfaceSize(w, 560) == 512, "listed sizes are trimmed");
  expect(TrimmedSurfaceSize(w, 1024) == 1024 && TrimmedSurfaceSize(w, 1280) == 1280, "others are not");
  w[0].refused = true;
  expect(TrimmedSurfaceSize(w, 1040) == 1040 && TrimmedSurfaceSize(w, 560) == 512, "a refused size is D3D's again, the others stay");
  auto h = ParseSurfaceTrims("368:360", kSurfaceTrimTileRows, &no);
  expect(h.size() == 1 && TrimmedSurfaceSize(h, 368) == 360, "rows");
  expect(ParseSurfaceTrims("", 80, &no).empty() && no.empty(), "empty: nothing, no complaint");
  expect(TrimmedSurfaceSize({}, 1040) == 1040, "no list: D3D's size");
  // not taken: a tile or more apart, growing, equal, zero, no number, junk after it, an overlong number, twice the same size
  for (const char *t : {"1040:960", "1024:1040", "1024:1024", "1024:0", "0:0", "x:1", "1040", "1040:", ":1024", "1040:1024x",
                        "1040-1024", "99999999999:1", "9000:8990", "-1040:1024"}) {
    no.clear();
    expect(ParseSurfaceTrims(t, kSurfaceTrimTileWidth, &no).empty() && no.size() == 1, t);
  }
  no.clear();
  w = ParseSurfaceTrims("1040:1024,1040:1000,,  ,560:512", kSurfaceTrimTileWidth, &no);
  expect(w.size() == 2 && w[0].to == 1024 && no.size() == 1, "a size once, empty entries skipped");
  expect(ParseSurfaceTrims("1040:1024", kSurfaceTrimTileWidth, nullptr).size() == 1 &&
             ParseSurfaceTrims("junk", kSurfaceTrimTileWidth, nullptr).empty(), "no list of the rejected asked for");
  std::string many;
  for (int i = 1; i <= 40; ++i)
    many += std::to_string(i * 80) + ":" + std::to_string(i * 80 - 8) + ",";
  no.clear();
  expect(ParseSurfaceTrims(many, kSurfaceTrimTileWidth, &no).size() == kMostSurfaceTrims && no.size() == 40 - kMostSurfaceTrims, "at most 16");
  // the sizes D3D's rounding makes: the trimmed size covers the same EDRAM tiles, so spans and tile rows stay the D3D surface's
  for (uint32_t used = 1; used <= 2048; ++used) {
    const uint32_t from = (used + 79) / 80 * 80;
    if (from != used)
      expect(SurfaceTrimTaken(from, used, kSurfaceTrimTileWidth) && (used + 79) / 80 == from / 80, "the same tiles across");
    const uint32_t rows = (used + 15) / 16 * 16;
    if (rows != used)
      expect(SurfaceTrimTaken(rows, used, kSurfaceTrimTileRows) && (used + 15) / 16 == rows / 16, "the same tile rows");
  }
  std::printf(bad ? "FAILED: %d\n" : "ALL OK\n", bad);
  return bad != 0;
}
