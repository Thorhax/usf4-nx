// tools/tests/spirv_cross_compute_test.py: the GLSL and the slots lsfg_translate.cpp makes of each compute shader given, or
// its error; with a count, of so many damaged copies of each too (a word or two changed, always the same ones).
//   spirv_cross_compute_test <Lossless.dll or .spv> <first case> <damaged copies of each>
#include <lsfg_prepare.h>

#include <lsfg/common/error.hpp>
#include <lsfg/common/translate.hpp>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iterator>
#include <random>
#include <string>
#include <vector>

namespace {
void One(const std::vector<uint8_t>& module, long number) {
  std::printf("== case %ld\n", number);
  std::fflush(stdout);  // (SPIRV-Cross may fall over a damaged file: the case it fell over is known)
  lsfg::translate::Module out;
  const lsfg::ErrorCode code = lsfg::translate::to_glsl(module, lsfg::translate::Options{}, out);
  std::printf("code %s, %u %u %u, local %u %u %u, dummy %d\n", std::string(lsfg::error_name(code)).c_str(), out.texture_count,
              out.storage_image_count, out.uniform_buffer_count, out.local_size_x, out.local_size_y, out.local_size_z,
              int(out.needed_dummy_sampler));
  for (const auto& s : out.slots)
    std::printf("slot %d %u %u %u %d %s\n", int(s.kind), s.slot, s.spirv_binding, s.spirv_sampler_binding, int(s.uses_dummy_sampler), s.name.c_str());
  std::printf("%s\n", out.glsl.c_str());
  std::fflush(stdout);
}
}  // namespace

int main(int argc, char** argv) {
  if (argc < 4) return 2;
  std::ifstream file(argv[1], std::ios::binary);
  const std::vector<char> raw((std::istreambuf_iterator<char>(file)), {});
  const std::vector<uint8_t> bytes(raw.begin(), raw.end());
  std::vector<std::vector<uint8_t>> modules;
  if (std::string(argv[1]).ends_with(".spv")) {
    modules.push_back(bytes);
  } else {
    for (const bool performance : {false, true}) {
      lsfg_prepare::Source source;
      std::string error;
      if (!lsfg_prepare::Extract(bytes, performance, source, error)) {
        std::printf("not taken: %s\n", error.c_str());
        return 3;
      }
      for (auto& m : source.modules) modules.push_back(m.spirv);
    }
  }
  const long first = std::atol(argv[2]), damaged = std::atol(argv[3]);
  long number = 0;
  for (const auto& module : modules)
    for (long copy = 0; copy <= damaged; ++copy, ++number) {
      if (number < first) continue;
      std::vector<uint8_t> m = module;
      std::mt19937 random{uint32_t(number)};
      const size_t words = m.size() / 4;
      for (long k = 0; copy && k < 1 + copy % 2 && words > 5; ++k) {
        const size_t at = 5 + random() % (words - 5);
        uint32_t w;
        std::memcpy(&w, m.data() + at * 4, 4);
        switch (random() % 4) {
          case 0: w ^= 1u << (random() % 32); break;
          case 1: w = random() % 64; break;
          case 2: w += 1; break;
          default: std::memcpy(&w, module.data() + (5 + random() % (words - 5)) * 4, 4); break;
        }
        std::memcpy(m.data() + at * 4, &w, 4);
      }
      One(m, number);
    }
  std::printf("== end %ld\n", number);
  return 0;
}
