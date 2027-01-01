// Ports 1201 and 1202 (fh1-nx, KazekiKitten): the shader translator on microcode made here. 1201: a mini vertex fetch reads
// the index its full fetch latched, not a register written since. 1202: the cube ops of a loop go round the array's 16
// places. Both leave every other shader's text byte for byte as it was (the same program run with the two switches off).
//
//   X=app/thirdparty/reblue-XenosRecomp
//   clang++ -std=c++20 -O1 -static -fexperimental-library -fms-extensions -w -DRENUT_RECOMP -I $X/thirdparty/dxc-bin/inc \
//     -I $X/thirdparty/smol-v/source -I $X/thirdparty/fmt/include -I $X/thirdparty/xxHash -I $X/thirdparty/zstd/lib -I $X/XenosRecomp \
//     -include $X/XenosRecomp/pch.h tools/tests/translator_fetch_latch_test.cpp $X/XenosRecomp/shader_recompiler.cpp \
//     $X/thirdparty/fmt/src/format.cc -o t.exe && ./t.exe
#include "shader_recompiler.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>

static int g_bad = 0;
static void check(bool good, const char *what) {
    if (!good) {
        std::printf("FAIL: %s\n", what);
        ++g_bad;
    }
}

using Words = std::array<uint32_t, 3>;

static VertexFetchInstruction vfetch(bool mini, uint32_t dst, uint32_t src, uint32_t swz, uint32_t dstSwizzle, int offset) {
    VertexFetchInstruction i{};
    i.opcode = FetchOpcode::VertexFetch;
    i.isMiniFetch = mini;
    i.dstRegister = dst;
    i.srcRegister = src;
    i.srcSwizzle = swz;
    i.dstSwizzle = dstSwizzle;
    i.constIndex = 31;  // vf95: 31 * 3 + 2
    i.constIndexSelect = 2;
    i.format = 38;
    i.stride = 8;
    i.offset = offset;
    i.mustBeOne = 1;
    return i;
}
static AluInstruction mov(uint32_t dst, uint32_t mask) {
    AluInstruction i{};
    i.vectorOpcode = AluVectorOpcode::Max;
    i.vectorDest = dst;
    i.vectorWriteMask = mask;
    i.scalarOpcode = AluScalarOpcode::RetainPrev;
    i.src1Select = i.src2Select = i.src3Select = 1;
    i.src1Register = i.src2Register = 3;
    return i;
}
static AluInstruction cubeOp(uint32_t dst) {
    AluInstruction i = mov(dst, 15);
    i.vectorOpcode = AluVectorOpcode::Cube;
    return i;
}
static TextureFetchInstruction tfetchCube(uint32_t dst, uint32_t src) {
    TextureFetchInstruction i{};
    i.opcode = FetchOpcode::TextureFetch;
    i.dstRegister = dst;
    i.srcRegister = src;
    i.srcSwizzle = 1 | (0 << 2) | (3 << 4);
    i.dstSwizzle = 0 | (1 << 3) | (2 << 6) | (3 << 9);
    i.magFilter = i.minFilter = i.mipFilter = 3;
    i.useCompLod = 1;
    i.dimension = TextureDimension::TextureCube;
    return i;
}
template <class T>
static Words words(const T &i) {
    Words w;
    static_assert(sizeof(T) == 12);
    std::memcpy(w.data(), &i, 12);
    return w;
}

struct Code {
    std::vector<ControlFlowInstruction> cf;
    std::vector<Words> body;
    std::vector<bool> fetch;
    void add(const VertexFetchInstruction &i) { body.push_back(words(i)), fetch.push_back(true); }
    void add(const TextureFetchInstruction &i) { body.push_back(words(i)), fetch.push_back(true); }
    void add(const AluInstruction &i) { body.push_back(words(i)), fetch.push_back(false); }
    size_t mark = 0;
    void exec(ControlFlowOpcode op) {  // what was added since the last one
        ControlFlowInstruction c{};
        c.exec.opcode = op;
        c.exec.address = uint32_t(mark);  // (the control flow's own words are added in container())
        c.exec.count = uint32_t(body.size() - mark);
        uint32_t s = 0;
        for (size_t i = mark; i < body.size(); i++)
            s |= uint32_t(fetch[i]) << (2 * (i - mark));
        c.exec.sequence = s;
        cf.push_back(c);
        mark = body.size();
    }
    void loop(bool start) {
        ControlFlowInstruction c{};
        if (start)
            c.loopStart.opcode = ControlFlowOpcode::LoopStart;
        else
            c.loopEnd.opcode = ControlFlowOpcode::LoopEnd;
        cf.push_back(c);
    }
};

static std::vector<uint8_t> container(Code code, bool pixel) {
    if (code.cf.size() & 1)
        code.cf.push_back(ControlFlowInstruction{});
    const uint32_t cfWords = uint32_t(code.cf.size() / 2);
    std::vector<uint32_t> ucode;
    for (size_t i = 0; i < code.cf.size(); i += 2) {
        uint32_t a[4];
        for (int k = 0; k < 2; k++) {
            ControlFlowInstruction c = code.cf[i + k];
            if (c.opcode == ControlFlowOpcode::Exec || c.opcode == ControlFlowOpcode::ExecEnd)
                c.exec.address = c.exec.address + cfWords;
            std::memcpy(a + 2 * k, &c, 8);
        }
        ucode.push_back(a[0]);
        ucode.push_back((a[1] & 0xFFFF) | (a[2] << 16));
        ucode.push_back((a[2] >> 16) | (a[3] << 16));
    }
    for (const Words &w : code.body)
        ucode.insert(ucode.end(), w.begin(), w.end());
    const uint32_t virtualSize = sizeof(ShaderContainer) + sizeof(VertexShader) + 64;
    std::vector<uint32_t> head(virtualSize / 4, 0);
    head[0] = 0x102A1100u | (pixel ? 0u : 1u);
    head[1] = virtualSize;
    head[2] = uint32_t(ucode.size() * 4);
    head[6] = sizeof(ShaderContainer);  // shaderOffset
    head[sizeof(ShaderContainer) / 4 + 1] = uint32_t(ucode.size() * 4);  // Shader::size
    head.insert(head.end(), ucode.begin(), ucode.end());
    std::vector<uint8_t> bytes(head.size() * 4);
    for (size_t i = 0; i < head.size(); i++) {
        const uint32_t v = __builtin_bswap32(head[i]);
        std::memcpy(&bytes[i * 4], &v, 4);
    }
    return bytes;
}

struct Result {
    std::string text;
    uint32_t latched;
    bool wrap;
};
static Result translate(const Code &code, bool pixel) {
    const std::vector<uint8_t> bytes = container(code, pixel);
    ShaderRecompiler r;
    r.recompile(bytes.data(), "//common");
    return {r.out, r.miniFetchesLatched, r.cubeWrap};
}
static size_t count(const std::string &s, const char *what) {
    size_t n = 0;
    for (size_t at = s.find(what); at != std::string::npos; at = s.find(what, at + 1))
        ++n;
    return n;
}

constexpr uint32_t kKeep = 7, kXyz_ = 0 | (1 << 3) | (2 << 6) | (kKeep << 9), k_yzw = kKeep | (1 << 3) | (2 << 6) | (3 << 9),
                   kXyzw = 0 | (1 << 3) | (2 << 6) | (3 << 9);

static std::vector<std::pair<Code, bool>> shaders() {
    std::vector<std::pair<Code, bool>> all;
    {   // 0: fh1's tyres: the full fetch writes its own index
        Code c;
        c.add(vfetch(false, 0, 0, 0, kXyz_, 0));
        c.add(vfetch(true, 1, 0, 0, kXyzw, 3));
        c.add(vfetch(true, 2, 0, 0, kXyzw, 6));
        c.exec(ControlFlowOpcode::ExecEnd);
        all.push_back({c, false});
    }
    {   // 1: the index is left alone (another register, and r0 without its x)
        Code c;
        c.add(vfetch(false, 2, 0, 0, kXyzw, 0));
        c.add(vfetch(true, 0, 0, 0, k_yzw, 3));
        c.add(vfetch(true, 1, 0, 0, kXyzw, 6));
        c.exec(ControlFlowOpcode::ExecEnd);
        all.push_back({c, false});
    }
    {   // 2: an ALU instruction writes it; the second of two full fetches only
        Code c;
        c.add(vfetch(false, 1, 0, 0, kXyzw, 0));
        c.add(vfetch(true, 2, 0, 0, kXyzw, 3));
        c.add(vfetch(false, 4, 3, 1, kXyzw, 0));
        c.add(mov(3, 2));  // r3.y
        c.add(vfetch(true, 5, 0, 0, kXyzw, 3));
        c.exec(ControlFlowOpcode::ExecEnd);
        all.push_back({c, false});
    }
    {   // 3: under a predicate; the write by a mini fetch; ALU writes of other lanes do not count
        Code c;
        VertexFetchInstruction full = vfetch(false, 1, 3, 2, kXyzw, 0);
        full.isPredicated = 1;
        full.predicateCondition = 0;
        c.add(full);
        c.add(mov(3, 1 | 2 | 8));
        c.add(vfetch(true, 3, 0, 0, kXyzw, 3));  // reads r3.z, then writes it
        c.add(vfetch(true, 5, 0, 0, kXyzw, 6));
        c.exec(ControlFlowOpcode::ExecEnd);
        all.push_back({c, false});
    }
    {   // 4: a loop whose body has the mini, and a write after it in the text: the second pass reads the written register
        Code c;
        c.add(vfetch(false, 1, 0, 0, kXyzw, 0));
        c.exec(ControlFlowOpcode::Exec);
        c.loop(true);
        c.add(vfetch(true, 2, 0, 0, kXyzw, 3));
        c.add(mov(0, 1));
        c.exec(ControlFlowOpcode::Exec);
        c.loop(false);
        c.add(mov(4, 15));
        c.exec(ControlFlowOpcode::ExecEnd);
        all.push_back({c, false});
    }
    {   // 5: cube op and fetch, once
        Code c;
        c.add(cubeOp(1));
        c.add(tfetchCube(2, 1));
        c.exec(ControlFlowOpcode::ExecEnd);
        all.push_back({c, true});
    }
    {   // 6: cube op and fetch in a loop
        Code c;
        c.loop(true);
        c.add(cubeOp(1));
        c.add(tfetchCube(2, 1));
        c.exec(ControlFlowOpcode::Exec);
        c.loop(false);
        c.add(mov(4, 15));
        c.exec(ControlFlowOpcode::ExecEnd);
        all.push_back({c, true});
    }
    {   // 7: 18 cube ops in a row, no loop
        Code c;
        for (int i = 0; i < 18; i++) {
            c.add(cubeOp(1));
            c.add(tfetchCube(2, 1));
            if (i % 3 == 2)
                c.exec(i == 17 ? ControlFlowOpcode::ExecEnd : ControlFlowOpcode::Exec);
        }
        all.push_back({c, true});
    }
    return all;
}

int main(int argc, char **argv) {
    const auto all = shaders();
    if (argc > 2) {  // the switches off, by the caller: the texts into a file
        std::ofstream f(argv[2], std::ios::binary);
        for (const auto &[code, pixel] : all)
            f << translate(code, pixel).text << '\1';
        return 0;
    }
    std::vector<Result> r;
    for (const auto &[code, pixel] : all)
        r.push_back(translate(code, pixel));
    for (const Result &x : r)
        check(count(x.text, "/*renut fetch index") == 0, "no place left in the text");

    const std::string latch = "renutFetchIndex = r0.x;\n";
    check(r[0].latched == 2 && count(r[0].text, "float renutFetchIndex = 0.0;") == 1 && count(r[0].text, latch.c_str()) == 1,
          "the full fetch that writes its own index keeps it");
    check(r[0].text.find(latch) < r[0].text.find("vfetchMemory(g_VertexFetchSlot(95), r0.x,") &&
              count(r[0].text, "vfetchMemory(g_VertexFetchSlot(95), renutFetchIndex,") == 2 &&
              count(r[0].text, "vfetchMemory(g_VertexFetchSlot(95), r0.x,") == 1,
          "kept before the fetch; the full reads the register, both minis the copy");
    check(r[1].latched == 0 && count(r[1].text, "renutFetchIndex") == 0 && count(r[1].text, ", r0.x,") == 3, "an index left alone");
    check(r[2].latched == 1 && count(r[2].text, "\trenutFetchIndex = r3.y;\n") == 1 && count(r[2].text, "renutFetchIndex = r0.x") == 0 &&
              count(r[2].text, "vfetchMemory(g_VertexFetchSlot(95), r0.x,") == 2,
          "only the full fetch whose register an ALU instruction wrote");
    check(r[3].latched == 1 && count(r[3].text, "\tif (!p0) renutFetchIndex = r3.z;\n") == 1 && count(r[3].text, ", r3.z,") == 2,
          "under the full fetch's predicate; the first mini still reads the register");
    check(r[4].latched == 1 && count(r[4].text, latch.c_str()) == 1 && r[4].text.find(latch) < r[4].text.find("for (int loopIteration0"),
          "a mini in a loop, its full fetch before it");
    check(!r[5].wrap && count(r[5].text, "#define RENUT_CUBE_SLOTS 1\n") == 1 && count(r[5].text, "RENUT_CUBE_WRAP") == 0,
          "a cube op that runs once: registers, as before");
    check(r[6].wrap && count(r[6].text, "#define RENUT_CUBE_WRAP 1\n") == 1 && count(r[6].text, "RENUT_CUBE_SLOTS") == 0, "in a loop: wrapped");
    check(r[7].wrap && count(r[7].text, "#define RENUT_CUBE_WRAP 1\n") == 1, "18 cube ops in a row: wrapped");

    // Off, in a process of its own (the switches are read once): the unchanged shaders' texts are the same, and the others
    // differ only by the switches' lines.
#ifdef _WIN32
    _putenv("RENUT_RECOMP_MINI_LATCH=0");
    _putenv("RENUT_CUBE_WRAP=0");
#else
    setenv("RENUT_RECOMP_MINI_LATCH", "0", 1);
    setenv("RENUT_CUBE_WRAP", "0", 1);
#endif
    const std::string file = std::string(argv[0]) + ".off.txt";
    check(std::system(("\"\"" + std::string(argv[0]) + "\" off \"" + file + "\"\"").c_str()) == 0, "the run with the switches off");
    std::ifstream f(file, std::ios::binary);
    std::vector<std::string> off;
    for (std::string s; std::getline(f, s, '\1');)
        off.push_back(s);
    f.close();
    std::remove(file.c_str());
    check(off.size() == r.size(), "every shader again");
    for (size_t i = 0; i < off.size() && i < r.size(); i++) {
        if (i == 1 || i == 5) {
            check(off[i] == r[i].text, "a shader the ports do not concern has the same text");
            continue;
        }
        check(off[i] != r[i].text && count(off[i], "renutFetchIndex") == 0 && count(off[i], "RENUT_CUBE_WRAP") == 0, "off: as before");
        std::string back = r[i].text;
        const auto drop = [&](const std::string &what, const std::string &with) {
            for (size_t at; (at = back.find(what)) != std::string::npos;)
                back.replace(at, what.size(), with);
        };
        drop("#define RENUT_CUBE_WRAP 1\n", "");
        drop("\tfloat renutFetchIndex = 0.0;\n", "");
        const char *index = i == 2 ? "r3.y" : i == 3 ? "r3.z" : "r0.x";
        drop(std::string("\tif (!p0) renutFetchIndex = ") + index + ";\n", "");
        drop(std::string("\trenutFetchIndex = ") + index + ";\n", "");
        drop("renutFetchIndex", index);
        check(back == off[i], "nothing else differs");
    }

    // shader_common.h's rule: the index comes from the counter, and goes round only under RENUT_CUBE_WRAP.
    {
        std::ifstream h(std::string(argc > 1 ? argv[1] : "app/thirdparty/reblue-XenosRecomp/XenosRecomp") + "/shader_common.h");
        std::stringstream s;
        s << h.rdbuf();
        const std::string t = s.str();
        const size_t cube = t.find("float4 cube(float4 value, inout CubeMapData cubeMapData)");
        const size_t wrap = t.find("defined(RENUT_CUBE_WRAP)", cube), mask = t.find("index &= 15u;", cube);
        check(cube != std::string::npos && wrap < mask && mask < t.find("cubeMapDirections[index] = value.xyz;", cube) &&
                  mask < t.find("return float4(0.0, 0.0, 0.0, index);", cube) && t.find("float3 cubeMapDirections[16];") != std::string::npos,
              "cube(): wrapped before the write and the returned index, an array of 16");
    }
    std::puts(g_bad ? "translator_fetch_latch_test: FAILED" : "translator_fetch_latch_test: all passed");
    return g_bad != 0;
}
