// Port 823: shader_cache.h's cube fetch flags (tekken6-nx).
//  - fetch constant i sampled as a cube is bit kShaderFlagCubeShift + i of shaderFlags, 28 of them (fetch slots 0-27);
//  - the kill and depth bits (0, 1) and the 2 and 3 in between never read as cube slots;
//  - the translator's SHADER_FLAG_CUBE_SHIFT is the same number (kept equal by hand: checked here as text).
//
// Build: clang++ -std=c++20 -O2 -static -I app/src/renut_engine/gpu/shaders tools/tests/cube_flags_test.cpp -o cft && ./cft
#include "shader_cache.h"

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  check(ShaderCubeFetchMask(0) == 0, "no flags: no cube slot");
  check(ShaderCubeFetchMask(kShaderFlagPixelKill | kShaderFlagPixelDepth) == 0, "kill and depth are no cube slots");
  check(ShaderCubeFetchMask(0xFu) == 0, "bits 0-3 are no cube slots");
  check(ShaderCubeFetchMask(1u << (kShaderFlagCubeShift + 5)) == (1u << 5), "slot 5");
  check(ShaderCubeFetchMask(0xFFFFFFFFu) == 0x0FFFFFFFu, "28 slots");
  std::ifstream in("app/thirdparty/reblue-XenosRecomp/XenosRecomp/shader_recompiler.h");
  std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  const std::string want = "SHADER_FLAG_CUBE_SHIFT = " + std::to_string(kShaderFlagCubeShift) + ";";
  check(text.find(want) != std::string::npos, "the translator's shift equals kShaderFlagCubeShift (run from the repo root)");
  if (failures == 0) std::printf("cube_flags_test: ok\n");
  return failures ? 1 : 0;
}
