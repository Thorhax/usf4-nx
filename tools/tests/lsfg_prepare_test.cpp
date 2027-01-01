// Port 1120 (2026-12-26): LSFG's shader cache made on the console (backend/lsfg_dxbc.cpp, lsfg_translate.cpp,
// lsfg_prepare.cpp), on the PC with shaders made up here: nothing of Lossless.dll is in this file.
//   - a DLL-shaped file with 48 DXBC shaders of the interfaces the converter looks for: converted, translated by SPIRV-Cross,
//     "compiled" by a stand-in, and the manifest accepted by lsfg-deko3d for both networks, every dispatch of its chain bound
//   - what is refused: another file, a size far off, a missing shader, a failing compiler, a cancel between two modules
//   - the converter and the translator over damaged copies (the argument: how many): no crash, no read past the end (add
//     -fsanitize=address and leave out -static)
// From the repository's root (clang64's bin on PATH):
//   L=app/thirdparty/lsfg-deko3d; X=app/thirdparty/spirv-cross; B=app/src/renut_engine/gpu/backend
//   clang++ -std=c++20 -O1 -static -I$L/include -I$X -I$B -o lsfg_prepare_test.exe tools/tests/lsfg_prepare_test.cpp \
//     $B/lsfg_translate.cpp $B/lsfg_prepare.cpp $X/spirv_*.cpp $(ls $L/src/*.cpp | grep -v cache_store)
#include "lsfg_dxbc.cpp"  // its tables, its PE writer and its parser are in an unnamed namespace

#include "lsfg_prepare.h"

#include <lsfg/backend/binding.hpp>
#include <lsfg/backend/cache_load.hpp>
#include <lsfg/backend/layout.hpp>
#include <lsfg/common/dksh.hpp>

#include <cstdio>
#include <cstdlib>
#include <random>

// cache_store.cpp writes files with calls the PC's C library lacks; nothing here asks for them.
namespace lsfg::cache {
ErrorCode read(std::string_view, Loaded &) { return ErrorCode::cache_missing; }
std::string directory_for(std::string_view, const Digest &) { return {}; }
}  // namespace lsfg::cache

namespace {

int g_failures = 0;
#define CHECK(x) \
  do { \
    if (!(x)) { \
      std::printf("FAILED line %d: %s\n", __LINE__, #x); \
      ++g_failures; \
    } \
  } while (0)

using Words = std::vector<uint32_t>;

// ---- A shader model 5 assembler, as much of it as the shaders below need -------------------------------------------
constexpr uint32_t kMaskXyzw = 15, kMaskXy = 3;
uint32_t Token(uint32_t type, uint32_t dims, uint32_t mode, uint32_t bits, uint32_t components = 2) {
  return components | mode << 2 | bits << 4 | type << 12 | dims << 20;
}
Words Dst(uint32_t type, uint32_t index, uint32_t mask) { return {Token(type, 1, 0, mask), index}; }
Words Src(uint32_t type, uint32_t index, uint32_t swizzle = 0xE4) { return {Token(type, 1, 1, swizzle), index}; }
Words One(uint32_t type, uint32_t index, uint32_t component) { return {Token(type, 1, 2, component), index}; }
Words Cb(uint32_t row, uint32_t component) { return {Token(lsfg_dxbc::kCBuffer, 2, 2, component), 0, row}; }
Words Thread(uint32_t swizzle = 0xE4) { return {Token(lsfg_dxbc::kThread, 0, 1, swizzle)}; }
Words Imm(uint32_t bits) { return {Token(lsfg_dxbc::kImm32, 0, 0, 0, 1), bits}; }
Words Imm4(uint32_t x, uint32_t y, uint32_t z, uint32_t w) { return {Token(lsfg_dxbc::kImm32, 0, 0, 0), x, y, z, w}; }
uint32_t Bits(float f) {
  uint32_t u;
  std::memcpy(&u, &f, 4);
  return u;
}

struct Asm {
  Words code;
  void Op(uint32_t op, std::initializer_list<Words> operands, uint32_t control = 0) {
    const size_t at = code.size();
    code.push_back(0);
    for (const Words &o : operands)
      code.insert(code.end(), o.begin(), o.end());
    code[at] = op | control << 11 | uint32_t(code.size() - at) << 24;
  }
};

std::vector<uint8_t> Dxbc(const Words &body) {
  Words words = {lsfg_dxbc::kDxbcMagic, 0, 0, 0, 0, 1, 0, 1, 36};
  const uint32_t bytes = uint32_t(body.size() + 2) * 4;
  words.push_back(0x58454853u);  // SHEX
  words.push_back(bytes);
  words.push_back(0x50050u);
  words.push_back(uint32_t(body.size()) + 2);
  words.insert(words.end(), body.begin(), body.end());
  words[6] = uint32_t(words.size()) * 4;
  std::vector<uint8_t> out(words.size() * 4);
  std::memcpy(out.data(), words.data(), out.size());
  return out;
}

// Whether shader i of the block reads the constant buffer: the converter's table does not say, lsfg-deko3d's chains do.
bool ReadsConstants(size_t i) {
  static const std::vector<bool> reads = [] {
    std::vector<bool> out(lsfg_dxbc::kShaderCount);
    for (const bool performance : {true, false}) {
      ::lsfg::graph::Config config;
      config.performance = performance;
      ::lsfg::graph::Graph graph;
      if (!::lsfg::succeeded(::lsfg::graph::build(config, graph)))
        std::abort();
      for (const auto &dispatch : graph.dispatches)
        if (const uint32_t at = ::lsfg::graph::block_index_of(graph, dispatch) - 1; at < out.size())  // it counts from 1
          out[at] = out[at] || graph.variants[dispatch.variant_first].uniform_buffer != ::lsfg::graph::no_uniform_buffer;
    }
    return out;
  }();
  return reads[i];
}

// A shader with the interface of the converter's table entry i, and a body with every operation the converter knows.
std::vector<uint8_t> Shader(size_t i) {
  using namespace lsfg_dxbc;
  uint32_t textures, samplers, uavs, x, y, z;
  if (std::sscanf(kShaders[i].signature, "%u %u %u %u %u %u", &textures, &samplers, &uavs, &x, &y, &z) != 6)
    std::abort();
  Asm a;
  a.Op(OP_DCL_GLOBAL_FLAGS, {});
  const bool cb = ReadsConstants(i), tgsm = x == 32;
  if (cb)
    a.Op(OP_DCL_CONSTANT_BUFFER, {{Token(kCBuffer, 2, 1, 0xE4), 0, 3}});
  for (uint32_t s = 0; s < samplers; ++s)
    a.Op(OP_DCL_SAMPLER, {{Token(kSampler, 1, 0, 0, 0), s}});
  for (uint32_t t = 0; t < textures; ++t)
    a.Op(OP_DCL_RESOURCE, {{Token(kResource, 1, 0, 0, 0), t}, {0x5555}}, 3);
  for (uint32_t u = 0; u < uavs; ++u)
    a.Op(OP_DCL_UAV_TYPED, {{Token(kUav, 1, 0, 0, 0), u}, {0x5555}}, 3);
  a.Op(OP_DCL_INPUT, {{Token(kThread, 0, 0, kMaskXy)}});
  a.Op(OP_DCL_TEMPS, {{4}});
  if (tgsm)
    a.Op(OP_DCL_TGSM_STRUCTURED, {{Token(kTgsm, 1, 0, 0, 0), 0}, {128}, {32}});
  a.Op(OP_DCL_THREAD_GROUP, {{x}, {y}, {z}});
  // r0.xy = (id + 0.5) / size
  a.Op(OP_UTOF, {Dst(kTemp, 0, kMaskXy), Thread()});
  a.Op(OP_ADD, {Dst(kTemp, 0, kMaskXy), Src(kTemp, 0), Imm4(Bits(0.5f), Bits(0.5f), 0, 0)});
  a.Op(OP_RESINFO, {Dst(kTemp, 1, kMaskXy), Imm(0), Src(kResource, 0)});
  a.Op(OP_DIV, {Dst(kTemp, 0, kMaskXy), Src(kTemp, 0), Src(kTemp, 1)});
  a.Op(OP_MOV, {Dst(kTemp, 2, kMaskXyzw), Imm4(0, 0, 0, 0)});
  for (uint32_t t = 0; t < textures; ++t) {
    a.Op(OP_SAMPLE_L, {Dst(kTemp, 1, kMaskXyzw), Src(kTemp, 0), Src(kResource, t), Src(kSampler, t % samplers), Imm(0)});
    a.Op(OP_MAD, {Dst(kTemp, 2, kMaskXyzw), Src(kTemp, 1), cb ? Cb(1, 3) : Imm(Bits(0.5f)), Src(kTemp, 2)});
  }
  a.Op(OP_DP4, {Dst(kTemp, 3, 1), Src(kTemp, 1), Src(kTemp, 2)});
  a.Op(OP_DP3, {Dst(kTemp, 3, 2), Src(kTemp, 1), Src(kTemp, 2)});
  a.Op(OP_MIN, {Dst(kTemp, 3, 1), One(kTemp, 3, 0), One(kTemp, 3, 1)});
  a.Op(OP_MAX, {Dst(kTemp, 3, 1), One(kTemp, 3, 0), Imm(Bits(0.25f))});
  a.Op(OP_LOG, {Dst(kTemp, 3, 4), One(kTemp, 3, 0)});
  a.Op(OP_EXP, {Dst(kTemp, 3, 4), One(kTemp, 3, 2)});
  a.Op(OP_GE, {Dst(kTemp, 3, 8), One(kTemp, 3, 2), cb ? Cb(0, 0) : Imm(Bits(0.5f))});
  a.Op(OP_MOVC, {Dst(kTemp, 2, 1), One(kTemp, 3, 3), One(kTemp, 2, 1), One(kTemp, 2, 0)});
  a.Op(OP_AND, {Dst(kTemp, 3, 1), Thread(0), Imm(1)});
  a.Op(OP_ISHL, {Dst(kTemp, 3, 1), One(kTemp, 3, 0), Imm(1)});
  a.Op(OP_USHR, {Dst(kTemp, 3, 1), One(kTemp, 3, 0), Imm(1)});
  a.Op(OP_IADD, {Dst(kTemp, 3, 2), One(kTemp, 3, 0), Imm(1)});
  a.Op(OP_IMAD, {Dst(kTemp, 3, 2), One(kTemp, 3, 0), Imm(3), One(kTemp, 3, 1)});
  a.Op(OP_IMUL, {{Token(kNull, 0, 0, 0, 0)}, Dst(kTemp, 3, 2), One(kTemp, 3, 1), Imm(3)});
  a.Op(OP_UDIV, {{Token(kNull, 0, 0, 0, 0)}, Dst(kTemp, 3, 2), One(kTemp, 3, 1), Imm(4)});
  a.Op(OP_INE, {Dst(kTemp, 3, 2), One(kTemp, 3, 1), Imm(2)});
  a.Op(OP_IEQ, {Dst(kTemp, 3, 1), One(kTemp, 3, 0), Imm(0)});
  if (tgsm) {
    a.Op(OP_STORE_STRUCTURED, {{Token(kTgsm, 1, 0, 1), 0}, {Token(kLocal, 0, 2, 0)}, Imm(4), One(kTemp, 2, 0)});
    a.Op(OP_SYNC, {}, 3);
    a.Op(OP_LD_STRUCTURED, {Dst(kTemp, 1, 1), {Token(kLocal, 0, 2, 1)}, Imm(4), One(kTgsm, 0, 0)});
  }
  a.Op(OP_IF, {One(kTemp, 3, 0)}, 0x80);
  a.Op(OP_MUL, {Dst(kTemp, 2, kMaskXyzw), Src(kTemp, 2), Imm4(Bits(0.5f), Bits(0.5f), Bits(0.5f), Bits(1.0f))});
  a.Op(OP_ELSE, {});
  a.Op(OP_ITOF, {Dst(kTemp, 2, 2), One(kTemp, 3, 1)});
  a.Op(OP_ENDIF, {});
  for (uint32_t u = 0; u < uavs; ++u)
    a.Op(OP_STORE_UAV_TYPED, {{Token(kUav, 1, 0, kMaskXyzw), u}, Thread(), Src(kTemp, 2)});
  a.Op(OP_RET, {});
  return Dxbc(a.code);
}

std::vector<uint8_t> Dll(uint32_t first, size_t without = size_t(-1)) {
  std::vector<std::pair<uint32_t, std::vector<uint8_t>>> modules;
  for (size_t i = 0; i < lsfg_dxbc::kShaderCount; ++i)
    if (i != without)
      modules.emplace_back(first + uint32_t(i), Shader(i));
  modules.emplace_back(first + 60, std::vector<uint8_t>(lsfg_prepare::kMinDllBytes, 0x11));  // the size of a real file
  return lsfg_dxbc::build_pe(modules);
}

// The stand-in for uam: a DKSH with the group size the GLSL declares.
bool FakeCompile(const std::string &glsl, std::vector<uint8_t> &dksh, std::string &) {
  uint32_t x = 0, y = 0, z = 0;
  const size_t at = glsl.find("layout(local_size_x");
  if (at == std::string::npos ||
      std::sscanf(glsl.c_str() + at, "layout(local_size_x = %u, local_size_y = %u, local_size_z = %u)", &x, &y, &z) != 3)
    return false;
  ::lsfg::dksh::FileHeader header{};
  header.magic = ::lsfg::dksh::magic;
  header.header_size = sizeof(header);
  header.control_size = header.code_size = 256;
  header.programs_offset = 64;
  header.program_count = 1;
  dksh.assign(512, 0);
  std::memcpy(dksh.data(), &header, sizeof(header));
  const uint32_t program[14] = {uint32_t(::lsfg::dksh::ProgramType::compute), 0, 16, 0, 0, 2048, x, y, z, x == 32 ? 4096u : 0u};
  std::memcpy(dksh.data() + 64, program, sizeof(program));
  return true;
}

void TestWhole(uint32_t first) {
  const std::vector<uint8_t> dll = Dll(first);
  for (const bool performance : {true, false}) {
    lsfg_prepare::Source source;
    std::string error;
    CHECK(lsfg_prepare::Extract(dll, performance, source, error));
    if (!error.empty())
      std::printf("  %s\n", error.c_str());
    CHECK(source.from_dxbc && source.modules.size() == 25 && source.dll_size == dll.size());
    lsfg_prepare::Hooks hooks;
    uint32_t last = 0;
    hooks.compile = FakeCompile;
    hooks.progress = [&](uint32_t done, uint32_t total, const std::string &) {
      CHECK(done == last + 1 && total == 25);
      last = done;
    };
    ::lsfg::prepare::Result result;
    CHECK(lsfg_prepare::Compile(source, hooks, result, error));
    if (!error.empty())
      std::printf("  %s\n", error.c_str());
    CHECK(last == 25 && result.contents.passes.size() == 25);

    // As FrameGen has it: the chain for a size and a flow, over these modules.
    ::lsfg::cache::Loaded cache;
    cache.header = result.contents.header;
    for (const auto &pass : result.contents.passes)
      cache.passes.push_back({pass.entry, pass.slots, {pass.dksh.begin(), pass.dksh.end()}});
    ::lsfg::graph::Config config;
    config.performance = performance;
    config.flow_denominator = 4;
    CHECK(::lsfg::succeeded(::lsfg::graph::build(config, cache.graph)));
    ::lsfg::cache::describe(cache.header, cache.graph);
    const ::lsfg::backend::Request request{.config = config,
                                           .precision = ::lsfg::cache::Precision::high,
                                           .output = {1280, 720},
                                           .memory_budget_bytes = 256u << 20};
    ::lsfg::backend::Plan plan;
    ::lsfg::backend::Rejection why;
    const bool accepted = ::lsfg::backend::accept(cache, request, plan, why);
    CHECK(accepted);
    if (!accepted) {
      std::printf("  %s\n", std::string(why.reason).c_str());
      continue;
    }
    ::lsfg::backend::DescriptorLayout layout;
    CHECK(::lsfg::succeeded(::lsfg::backend::describe(cache.graph, layout)));
    uint32_t bound = 0;
    for (uint32_t d = 0; d < cache.graph.dispatches.size(); ++d)
      for (uint32_t phase = 0; phase < cache.graph.dispatches[d].variant_count; ++phase) {
        ::lsfg::backend::DispatchBinding binding;
        CHECK(::lsfg::succeeded(::lsfg::backend::bind(cache, plan, layout, d, phase, binding)));
        ++bound;
      }
    std::printf("first %u, %s: 25 shaders, %u dispatches bound\n", first, performance ? "performance" : "quality", bound);
  }
}

void TestRefused() {
  lsfg_prepare::Source source;
  std::string error;
  CHECK(!lsfg_prepare::Extract(std::vector<uint8_t>(1000, 0), true, source, error) && !error.empty());
  CHECK(!lsfg_prepare::Extract(std::vector<uint8_t>(200000, 0), true, source, error) && !error.empty());
  CHECK(!lsfg_prepare::Extract(Dll(255, 20), true, source, error) && error == "no LSFG shaders");
  std::vector<uint8_t> cut = Dll(255);
  cut.resize(cut.size() - 100000);
  CHECK(!lsfg_prepare::Extract(cut, true, source, error) && !error.empty());

  CHECK(lsfg_prepare::Extract(Dll(255), true, source, error));
  ::lsfg::prepare::Result result;
  lsfg_prepare::Hooks hooks;
  CHECK(!lsfg_prepare::Compile(source, hooks, result, error));  // no compiler
  hooks.compile = [](const std::string &, std::vector<uint8_t> &, std::string &log) {
    log = "a reason";
    return false;
  };
  CHECK(!lsfg_prepare::Compile(source, hooks, result, error) && error.find("a reason") != std::string::npos);
  hooks.compile = [](const std::string &, std::vector<uint8_t> &dksh, std::string &) {
    dksh.assign(512, 0x55);
    return true;
  };
  CHECK(!lsfg_prepare::Compile(source, hooks, result, error));  // not a DKSH
  std::atomic<bool> cancel{false};
  uint32_t compiled = 0;
  hooks.cancel = &cancel;
  hooks.compile = [&](const std::string &glsl, std::vector<uint8_t> &dksh, std::string &log) {
    cancel = ++compiled == 3;
    return FakeCompile(glsl, dksh, log);
  };
  CHECK(!lsfg_prepare::Compile(source, hooks, result, error) && compiled == 3);
}

// Damaged copies: refused, or converted into something the next step refuses or takes; never a crash.
void TestDamaged(uint32_t rounds) {
  const std::vector<uint8_t> dll = Dll(255);
  const size_t shaders_at = 0x200, shaders_end = dll.size() - lsfg_prepare::kMinDllBytes;
  std::mt19937 random(1120);
  uint32_t taken = 0, compiled = 0;
  for (uint32_t round = 0; round < rounds; ++round) {
    std::vector<uint8_t> damaged = dll;
    const uint32_t changes = 1 + random() % 4;
    for (uint32_t c = 0; c < changes; ++c) {
      const size_t at = round % 8 == 0 ? random() % 0x400 : shaders_at + random() % (shaders_end - shaders_at);
      damaged[at] = random() % 3 ? uint8_t(random()) : uint8_t(damaged[at] ^ 1u << random() % 8);
    }
    lsfg_prepare::Source source;
    std::string error;
    if (!lsfg_prepare::Extract(damaged, round & 1, source, error)) {
      CHECK(!error.empty());
      continue;
    }
    ++taken;
    if (taken % 16)
      continue;
    lsfg_prepare::Hooks hooks;
    hooks.compile = FakeCompile;
    ::lsfg::prepare::Result result;
    compiled += lsfg_prepare::Compile(source, hooks, result, error);
  }
  std::printf("%u damaged copies: %u converted, of 1 in 16 of them %u translated\n", rounds, taken, compiled);
}

}  // namespace

int main(int argc, char **argv) {
  TestWhole(255);
  TestWhole(401);
  TestRefused();
  TestDamaged(argc > 1 ? uint32_t(std::atoi(argv[1])) : 500);
  std::printf(g_failures ? "FAILED: %d\n" : "PASS\n", g_failures);
  return g_failures != 0;
}
