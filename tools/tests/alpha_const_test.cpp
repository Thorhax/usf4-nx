// Port 1212 (fh1-nx, KazekiKitten): plume_deko3d_alpha_const.h, an alpha test on a value that is one for the whole draw.
//   clang++ -std=c++20 -O2 -static -I app/thirdparty/plume tools/tests/alpha_const_test.cpp -o t.exe && ./t.exe
#include "plume_deko3d_alpha_const.h"

#include <cstdio>
#include <limits>

using plume::Deko3DAlphaPasses;
using plume::Deko3DAlphaSource;
using plume::ParseDeko3DAlphaSource;

static int g_bad = 0;
#define CHECK(x) do { if (!(x)) { std::printf("FAIL %d: %s\n", __LINE__, #x); ++g_bad; } } while (0)

static std::string Call(const std::string &a) {
    return "    if (!((g_banjoAlphaFunc != 0u) ? (dk_sel(...)) : dk_alpha_pass(g_UboShared.v[34u].w, " + a + ", _99)))\n";
}
static const std::string kHelper = "bool dk_alpha_pass(uint f, float a, float r)\n{\n}\n";

// The shaders' own dk_alpha_pass (tools/deko3d_glsl_opt.py ALPHA_HELPER; mix takes its second value when the condition holds).
static bool Shader(uint32_t f, float a, float r) {
    uint32_t m = a == r ? 2u : 5u;
    m = a > r ? 4u : m;
    m = a < r ? 1u : m;
    return m == 5u ? (f & 5u) == 5u : (f & m) != 0u;
}

int main() {
    auto parse = [](const std::string &a) { return ParseDeko3DAlphaSource(kHelper + Call(a)); };
    for (const char *form : {"g_UboPixel.v[57].x", "g_UboPixel.v[57u].x"}) {
        const Deko3DAlphaSource s = parse(form);
        CHECK(s.kind == Deko3DAlphaSource::Constant && s.reg == 57 && s.component == 0);
    }
    {
        const Deko3DAlphaSource s = parse("g_UboPixel.v[255].w");
        CHECK(s.kind == Deko3DAlphaSource::Constant && s.reg == 255 && s.component == 3);
    }
    for (const char *form : {"1.0", "0.300000011920928955078125", "-2.5", "1.0e-05"}) {
        const Deko3DAlphaSource s = parse(form);
        CHECK(s.kind == Deko3DAlphaSource::Value && s.value == std::strtof(form, nullptr));
    }
    for (const char *form : {"_91", "g_UboPixel.v[256].x", "g_UboPixel.v[57].xy", "g_UboPixel.v[_3].x", "g_UboPixel.v[].x",
                             "g_UboPixel.v[57].x * _3", "g_UboPixel.v[57]", "-g_UboPixel.v[57].x", "g_UboVertex.v[57].x",
                             "clamp(g_UboPixel.v[57].x, 0.0, 1.0)", "g_UboPixel.v[99999].x", "g_UboPixel.v[57].q", "1", "0x1.0",
                             "1.0f", "uintBitsToFloat(0x7f800000u)", ".", "e.", "", "1.0.0", "_91.w"})
        CHECK(parse(form).kind == Deko3DAlphaSource::None);
    CHECK(ParseDeko3DAlphaSource("").kind == Deko3DAlphaSource::None);
    CHECK(ParseDeko3DAlphaSource(kHelper).kind == Deko3DAlphaSource::None);
    CHECK(ParseDeko3DAlphaSource("dk_alpha_pass(g_UboShared.v[34u].w, g_UboPixel.v[5").kind == Deko3DAlphaSource::None);
    CHECK(ParseDeko3DAlphaSource("dk_alpha_pass(g_UboShared.v[34u].w, ").kind == Deko3DAlphaSource::None);
    // Two calls (pass earlyhoist): the same value is one, two values are none.
    CHECK(ParseDeko3DAlphaSource(Call("g_UboPixel.v[3].y") + Call("g_UboPixel.v[3].y")).kind == Deko3DAlphaSource::Constant);
    CHECK(ParseDeko3DAlphaSource(Call("g_UboPixel.v[3].y") + Call("g_UboPixel.v[3].z")).kind == Deko3DAlphaSource::None);
    CHECK(ParseDeko3DAlphaSource(Call("1.0") + Call("_7")).kind == Deko3DAlphaSource::None);

    const float inf = std::numeric_limits<float>::infinity(), nan = std::nanf(""), den = 1.0e-41f;
    const float values[] = {0.0f, -0.0f, 0.0626f, 0.0627f, 0.0627451017f, 0.5f, 1.0f, -1.0f, 3.0e38f, den, -den, inf, -inf, nan};
    int passes = 0;
    for (uint32_t f = 0; f < 8; ++f)
        for (float a : values)
            for (float r : values) {
                const bool said = Deko3DAlphaPasses(f, a, r);
                passes += said;
                const bool plain = (std::isnormal(a) || a == 0.0f) && (std::isnormal(r) || r == 0.0f);
                CHECK(plain ? said == Shader(f, a, r) : !said);
                // As the GPU sees them: denormals and flushed constants as 0. Never "passes" where the shader discards.
                const auto gpu = [](float v) { return std::isnormal(v) ? v : 0.0f; };
                CHECK(!said || Shader(f, gpu(a), gpu(r)));
            }
    CHECK(passes > 100);
    CHECK(Deko3DAlphaPasses(6, 1.0f, 0.0627f) && !Deko3DAlphaPasses(6, 0.05f, 0.0627f) && !Deko3DAlphaPasses(0, 1.0f, 0.0f));
    std::printf(g_bad ? "alpha_const_test: %d failed\n" : "alpha_const_test: OK\n", g_bad);
    return g_bad ? 1 : 0;
}
