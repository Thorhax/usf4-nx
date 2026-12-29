// Port 1144: render/export_words.h, the export registers a pipeline key specialises.
//   clang++ -std=c++20 -I app/src tools/tests/export_words_test.cpp -o t && ./t
#include <cstdio>
#include <initializer_list>

#include "renut_engine/gpu/render/export_words.h"

using namespace renut::gpu::export_words;

int main() {
  int bad = 0;
  const auto check = [&](bool ok, const char *what) {
    if (!ok) {
      ++bad;
      std::printf("FAILED: %s\n", what);
    }
  };
  const uint32_t none[8] = {}, low[8] = {1u << 12, 1u << 4}, high[8] = {0, 0x3FF0u}, last[8] = {0, 0, 0, 0, 0, 0, 0, 0x80000001u};
  for (const bool any : {false, true}) {
    check(Bank(none, any) == 0 && Registers(none, 0) == 0, "no export register");
    check(Bank(low, any) == 0 && Registers(low, 0) == 1u << 12, "c12 first: as before, c36 not named");
  }
  check(Bank(high, true) == 1 && Registers(high, 1) == 0x3FF0u, "c36-c45");
  check(Registers(high, Bank(high, false)) == 0, "the key off: c0-c30 only");
  check(Bank(last, true) == 7 && Registers(last, 7) == 1u, "c224, and never bit 31");
  for (uint32_t bank = 0; bank < 8; ++bank)
    for (uint32_t bit = 0; bit < 32; ++bit) {
      const uint32_t w = WithBank(1u << bit, bank);
      check(BankOf(w) == bank && FormatOf(w) == ((1u << bit) & kFormatBits), "[9] holds both");
    }
  check(WithBank(0x4B072601u, 0) == (0x4B072601u & 0x00073F07u), "bank 0: the word of before");
  std::printf("export_words_test: %s\n", bad ? "FAILED" : "ok");
  return bad != 0;
}
