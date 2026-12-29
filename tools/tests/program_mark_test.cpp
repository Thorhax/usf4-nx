// Port 1285: the early program's own code (app/thirdparty/plume/plume_deko3d_program_mark.h). Run by program_mark_test.py.
//   program_mark_test            made-up DKSH files
//   program_mark_test FILE...    real ones: prints "<file> <offset> <control before> <control after>"
#include "plume_deko3d_program_mark.h"

#include <cstdio>
#include <vector>

namespace {
int bad = 0;
void Expect(bool ok, const char *what) {
  std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what);
  bad += !ok;
}
uint64_t Control(uint32_t a, uint32_t b, uint32_t c) { return uint64_t(a) | uint64_t(b) << 21 | uint64_t(c) << 42; }
void Put(std::vector<uint8_t> &d, size_t at, const void *v, size_t n) { std::memcpy(d.data() + at, v, n); }
std::vector<uint8_t> Make(uint32_t type, bool early, uint64_t control, uint64_t second = Control(15, 15, 15), uint32_t w0 = 2u | 5u << 10) {
  std::vector<uint8_t> d(512);
  const uint32_t head[6] = {0x48534B44u, 24, 256, 256, 64, 1};
  const uint32_t entry = 0x30;
  Put(d, 0, head, sizeof(head));
  Put(d, 64, &type, 4);
  Put(d, 68, &entry, 4);
  d[64 + 25] = early;
  Put(d, 256 + entry, &w0, 4);
  Put(d, 256 + entry + 0x50, &control, 8);
  Put(d, 256 + entry + 0x70, &second, 8);
  return d;
}
uint32_t Mark(const std::vector<uint8_t> &d, uint64_t &c) { return plume::Deko3DEarlyProgramMark(d.data(), d.size(), c); }
}  // namespace

int main(int argc, char **argv) {
  for (int i = 1; i < argc; i++) {
    std::FILE *f = std::fopen(argv[i], "rb");
    if (!f)
      return 2;
    std::vector<uint8_t> d(1 << 22);
    d.resize(std::fread(d.data(), 1, d.size(), f));
    std::fclose(f);
    uint64_t before = 0, after = 0;
    const uint32_t at = Mark(d, after);
    if (at)
      std::memcpy(&before, d.data() + at, 8);
    std::printf("%s %u %016llx %016llx\n", argv[i], at, (unsigned long long)before, (unsigned long long)after);
  }
  if (argc > 1)
    return 0;
  uint64_t c = 0;
  const uint32_t code = 256 + 0x30 + 0x50;
  Expect(Mark(Make(1, true, Control(0x7E1, 0x7E2, 0x7E3)), c) == code && c == Control(0x7E2, 0x7E2, 0x7E3), "the first instruction waits a cycle more");
  Expect(Mark(Make(1, true, Control(0x7E0, 0x7E6, 0x7E3)), c) == code && c == Control(0x7E0, 0x7E7, 0x7E3), "not one issued together with the next");
  Expect(Mark(Make(1, true, Control(0x7EB, 0x7EF, 0x7EA)), c) == code && c == Control(0x7EB, 0x7EF, 0x7EB), "not one that waits 11 or more");
  Expect(Mark(Make(1, true, Control(15, 0, 11), Control(0, 4, 0)), c) == code + 32 && c == Control(0, 5, 0), "the second group when the first has none");
  c = 7;
  Expect(Mark(Make(1, true, Control(15, 0, 11)), c) == 0 && c == 7, "none in two groups: nothing changes");
  Expect(Mark(Make(1, false, Control(1, 1, 1)), c) == 0, "not a program without early tests");
  Expect(Mark(Make(0, true, Control(1, 1, 1)), c) == 0, "not a vertex program");
  Expect(Mark(Make(1, true, Control(1, 1, 1), 0, 1u | 5u << 10), c) == 0, "not with another kind of header");
  Expect(Mark(Make(1, true, Control(1, 1, 1) | 1ull << 63), c) == 0, "not a word that is no control word");
  auto d = Make(1, true, Control(1, 1, 1));
  Expect(plume::Deko3DEarlyProgramMark(d.data(), 300, c) == 0 && plume::Deko3DEarlyProgramMark(d.data(), 20, c) == 0, "not a file cut short");
  d[4 * 4] = 250;
  Expect(Mark(d, c) == 0, "not with its program header outside the file's first part");
  std::printf(bad ? "%d FAILED\n" : "ALL OK\n", bad);
  return bad != 0;
}
