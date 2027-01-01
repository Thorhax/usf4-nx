// Port 2070: the GPU registers' answers without an emulated GPU, and the fallback's vertical blanks
// (sdk/include/rex/system/display_registers.h). The values are held against GraphicsSystem::ReadRegister's own text.
//   clang++ -std=c++20 -O2 -I sdk/include tools/tests/display_registers_test.cpp && ./a.exe
#include <cstdio>
#include <fstream>
#include <iterator>
#include <string>

#include <rex/system/display_registers.h>

using namespace rex::system::display_registers;

static int failed = 0;
#define CHECK(x) \
  do { if (!(x)) { std::printf("FAILED line %d: %s\n", __LINE__, #x); ++failed; } } while (0)

static std::string Text(const char* path) {
  std::ifstream f(path, std::ios::binary);
  return std::string(std::istreambuf_iterator<char>(f), {});
}

int main() {
  CHECK(Inside(0x7FC80000) && Inside(0x7FC8FFFC) && !Inside(0x7FC90000) && !Inside(0x7FEA0000) && !Inside(0x7FC7FFFC));
  CHECK(RegisterOf(0x7FC86544) == 0x1951 && RegisterOf(0x7FC86110) == 0x1844 && RegisterOf(0x7FC80714) == 0x01C5);

  File file;
  int asked = 0;
  const auto mode = [&] { ++asked; return Mode{1280, 720}; };
  CHECK(file.Read(0x7FC86544, mode) == 1);  // the handler's question: a vertical blank
  CHECK(file.Read(0x7FC83C00, mode) == 0x08100748 && file.Read(0x7FC83C04, mode) == 0x0000200E);
  CHECK(asked == 0);  // (the mode is looked up only where it counts)
  CHECK(file.Read(0x7FC80000 + 0x194C * 4, mode) == 720);
  CHECK(file.Read(0x7FC80000 + 0x1961 * 4, mode) == ((1280u << 16) | 720));
  CHECK(asked == 2);
  CHECK(Fixed(0x1961, {0x12345, 0x23456}) == 0x0FFF0FFF);

  // Written ones read back in the display's block only; the fixed ones keep their answer.
  file.Write(0x7FC86110, 0x1F000000);
  CHECK(file.Read(0x7FC86110, mode) == 0x1F000000);
  file.Write(0x7FC86544, 0);
  CHECK(file.Read(0x7FC86544, mode) == 1);
  file.Write(0x7FC80714, 77);
  CHECK(file.Read(0x7FC80714, mode) == 0);
  file.Write(0x7FC80000 + 0x1800 * 4, 5);
  file.Write(0x7FC80000 + 0x1BFF * 4, 6);
  file.Write(0x7FC80000 + 0x1C00 * 4, 7);
  file.Write(0x7FC80000 + 0x17FF * 4, 8);
  CHECK(file.Read(0x7FC80000 + 0x1800 * 4, mode) == 5 && file.Read(0x7FC80000 + 0x1BFF * 4, mode) == 6);
  CHECK(file.Read(0x7FC80000 + 0x1C00 * 4, mode) == 0 && file.Read(0x7FC80000 + 0x17FF * 4, mode) == 0);

  // The same answers as the emulated GPU's.
  const std::string gs = Text("sdk/src/graphics/graphics_system.cpp");
  CHECK(!gs.empty());
  const size_t at = gs.find("uint32_t GraphicsSystem::ReadRegister(uint32_t addr) {");
  CHECK(at != std::string::npos);
  const std::string body = at == std::string::npos ? "" : gs.substr(at, gs.find("\n}", at) - at);
  size_t cases = 0;
  for (size_t p = body.find("case 0x"); p != std::string::npos; p = body.find("case 0x", p + 1)) {
    ++cases;
    CHECK(IsFixed(uint32_t(std::stoul(body.substr(p + 5), nullptr, 16))));
  }
  CHECK(cases == 5);
  CHECK(body.find("return 0x08100748;") != std::string::npos && body.find("return 0x0000200E;") != std::string::npos);

  // A miss never leaves the caller's word unset, and the ranges registered by a renderer of its own come first.
  const std::string mm = Text("sdk/src/system/mmio_handler.cpp");
  const size_t load = mm.find("bool MMIOHandler::CheckLoad(");
  const std::string l = load == std::string::npos ? "" : mm.substr(load, mm.find("\n}", load) - load);
  CHECK(l.find("mapped_ranges_") < l.find("ReadWithoutGpu(") && l.find("ReadWithoutGpu(") != std::string::npos);

  // The blanks: 60 in a second whatever the calls take, one after a long hold.
  const int64_t p = PeriodNs(60.0);
  CHECK(p == 16666666 && PeriodNs(3000.0) == p && PeriodNs(0.0) == p && PeriodNs(50.0) == 20000000);
  int64_t due = p;
  for (int i = 0; i < 600; ++i) due = NextDue(due, due + (i % 9) * 1000000, p);
  CHECK(due == p * 601);
  CHECK(NextDue(1000, 1000 + p * 100, p) == 1000 + p * 101);

  if (!failed) std::printf("display_registers_test: all passed\n");
  return failed != 0;
}
