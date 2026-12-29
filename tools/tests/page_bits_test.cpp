// Port 2046: rex/graphics/page_bits.h against a page by page look, and where the texture cache uses it.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/page_bits_test.cpp -o pb && ./pb
#include "rex/graphics/page_bits.h"

#include <cstdio>
#include <fstream>
#include <iterator>
#include <random>
#include <string>

using rex::graphics::AllPagesSet;

static int failures = 0;
static void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  failures += !ok;
}
static std::string Read(const char* path) {
  std::ifstream f(path, std::ios::binary);
  return std::string(std::istreambuf_iterator<char>(f), {});
}

int main() {
  std::mt19937_64 rng(7);
  bool same = true;
  int held = 0;
  for (int k = 0; k < 200'000; ++k) {
    uint64_t flags[4] = {~0ull, ~0ull, ~0ull, ~0ull};
    for (uint64_t n = rng() % 4; n; --n) flags[rng() % 4] &= ~(1ull << (rng() & 63));
    const uint32_t first = uint32_t(rng() % 256), last = first + uint32_t(rng() % (256 - first));
    bool want = true;
    for (uint32_t p = first; p <= last; ++p) want &= (flags[p >> 6] >> (p & 63)) & 1;
    same &= AllPagesSet(flags, 4, first, last) == want;
    held += want;
  }
  Check(same && held > 50'000 && held < 190'000, "as a look at every page has it");
  const uint64_t all[1] = {~0ull}, none[1] = {0};
  Check(AllPagesSet(all, 1, 0, 63) && AllPagesSet(all, 1, 63, 63) && !AllPagesSet(none, 1, 0, 0), "whole words and single pages");
  Check(!AllPagesSet(all, 1, 60, 64) && AllPagesSet(none, 1, 5, 4), "past the table: no; an empty range: yes");

  const std::string cache = Read("sdk/src/graphics/pipeline/texture/cache.cpp");
  if (cache.empty()) {
    std::printf("skipped: not run from the tree\n");
  } else {
    const size_t at = cache.find("void TextureCache::Texture::MakeUpToDateAndWatch(");
    const std::string body = cache.substr(at, cache.find("\n}", at) - at);
    const size_t base_ask = body.find("WrittenDuringLoad(key().base_page << 12, GetGuestBaseSize())"), mips_ask = body.find("WrittenDuringLoad(key().mip_page << 12, GetGuestMipsSize())");
    Check(base_ask < body.find("base_outdated_ = false;") && mips_ask < body.find("mips_outdated_ = false;"), "asked before a texture counts as up to date, each part for itself");
    Check(cache.find("REXCVAR_DEFINE_BOOL(texture_load_race_reload, true,") != std::string::npos, "its key is there and on");
  }
  std::printf("page_bits_test: %s\n", failures ? "FAILED" : "all hold");
  return failures != 0;
}
