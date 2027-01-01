// Ports 629 and 2022: app/src/renut_engine/gpu/d3d/gpu_constants_rule.h, the registers a D3DDevice_Gpu...ShaderConstantF4 call
// names and their groups, against a loop over the registers (every start and count).
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/gpu_constants_rule_test.cpp -o gcr && ./gcr (exit 0: all pass)
#include "renut_engine/gpu/d3d/gpu_constants_rule.h"

#include <cstdio>
#include <initializer_list>

using namespace renut::gpu::d3d;

int main() {
  int bad = 0;
  long calls = 0;
  for (uint32_t type : {0u, 1u, 2u, 0xFFFFFFFFu})
    for (uint32_t start = 0; start < 260; ++start)
      for (uint32_t count = 0; count < 260; ++count) {
        const bool in = type < 2 && count > 0 && start + count <= 256;
        bad += GpuConstantsInRange(type, start, count) != in;
        if (!in)
          continue;
        uint64_t mask = 0;
        for (uint32_t r = start; r < start + count; ++r)
          mask |= uint64_t(1) << (63 - r / 4);
        bad += FloatConstantGroups(start, count) != mask;
        ++calls;
      }
  bad += GpuConstantsInRange(0, 255, 0xFFFFFFFFu) || GpuConstantsInRange(1, 0xFFFFFFFFu, 2) || GpuConstantsInRange(0, 0, 257);
  std::printf("%ld calls, %d wrong\n", calls, bad);
  return bad ? 1 : 0;
}
