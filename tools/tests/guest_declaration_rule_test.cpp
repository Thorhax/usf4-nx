// Port 1088: the elements of a vertex declaration the game laid out itself (renut_engine/gpu/render/guest_declaration_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/guest_declaration_rule_test.cpp -o t && ./t
#include "renut_engine/gpu/render/guest_declaration_rule.h"

#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

using namespace renut::gpu;

struct Decl {
  // exactly the bytes the rule may read: the header and 64 elements (the address sanitizer or a page end would tell)
  std::vector<uint8_t> bytes = std::vector<uint8_t>(52 + 64 * 12, 0);
  void Word(uint32_t at, uint32_t v) {
    for (int i = 0; i < 4; ++i)
      bytes[at + i] = uint8_t(v >> (24 - 8 * i));
  }
  void Element(uint32_t i, uint32_t stream, uint32_t offset, uint32_t type) {
    Word(52 + i * 12, stream << 16 | offset);
    Word(52 + i * 12 + 4, type);
    Word(52 + i * 12 + 8, 0x00050000);
  }
  void End(uint32_t i) {
    Word(52 + i * 12, 0x00FF0000);
    Word(52 + i * 12 + 4, 0xFFFFFFFF);
    Word(52 + i * 12 + 8, 0);
  }
};

int main() {
  int bad = 0;
  const auto expect = [&](uint32_t got, uint32_t want, const char *what) {
    if (got != want && ++bad < 30)
      std::printf("FAIL: %s: %u, not %u\n", what, got, want);
  };
  std::mt19937 rng(1088);
  const uint32_t types[] = {0x2A23B9, 0x2C23A5, 0x182886, 0x1A2286, 0x1A23A6, 0x2C2359};
  for (uint32_t n = 1; n <= 64; ++n) {
    for (int garbage = 0; garbage < 40; ++garbage) {
      Decl d;
      d.Word(0, 5);
      for (uint32_t i = n; i < 64; ++i)  // what lies behind: anything, now and then an end mark or good elements
        for (uint32_t w = 0; w < 3; ++w)
          d.Word(52 + i * 12 + w * 4, garbage % 4 == 0 ? 0xFFFFFFFF : garbage % 4 == 1 ? 0x2A23B9 : uint32_t(rng()));
      for (uint32_t i = 0; i < n; ++i)
        d.Element(i, rng() % 16, rng() % 256, types[rng() % 6]);
      d.Word(24, n);
      expect(GuestDeclarationElements(d.bytes.data()), n, "a count and no end mark (Enslaved, Batman)");
      if (n < 64) {
        d.End(n);
        for (const uint32_t word : {n, n + 1, 0u, 65u, 0xFFFFFFFFu, 0x82001234u}) {
          d.Word(24, word);
          expect(GuestDeclarationElements(d.bytes.data()), n, "an end mark, the count right, one more or no count");
        }
      }
    }
  }
  {  // a count over an element that is none: the end mark's place, as before
    Decl d;
    for (uint32_t i = 0; i < 6; ++i)
      d.Element(i, 0, i * 4, 0x2A23B9);
    d.Element(2, 0x8200, 0, 0x2A23B9);
    d.End(6);
    d.Word(24, 4);
    expect(GuestDeclarationElements(d.bytes.data()), 6, "an element that does not hold: the search for the mark");
  }
  {  // no mark anywhere and no count: none; with a count: the count, as port 624 did
    Decl d;
    for (uint32_t i = 0; i < 64; ++i)
      d.Element(i, 40, 0, 0x2A23B9);
    expect(GuestDeclarationElements(d.bytes.data()), 0, "no mark, no count");
    d.Word(24, 3);
    expect(GuestDeclarationElements(d.bytes.data()), 3, "no mark, elements that look odd: the count as before");
  }
  {
    Decl d;
    d.End(0);
    expect(GuestDeclarationElements(d.bytes.data()), 0, "an empty declaration");
    d.Word(24, 1);
    expect(GuestDeclarationElements(d.bytes.data()), 0, "an empty declaration whose count holds the mark");
    d.Element(0, 0, 0, 0x2A23B9);
    d.Element(1, 0, 12, 0x2A23B9);
    d.Word(52 + 24, 0x00FF0000);
    d.Word(52 + 28, 0);
    d.Word(24, 0);
    expect(GuestDeclarationElements(d.bytes.data()), 2, "the first XDKs' end: stream 255 alone");
  }
  std::printf("guest_declaration_rule_test: %s\n", bad ? "FAILED" : "OK");
  return bad ? 1 : 0;
}
