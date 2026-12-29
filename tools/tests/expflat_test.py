#!/usr/bin/env python3
"""Port 1143: pass expflat (tools/deko3d_glsl_opt.py), Renut's memexport without loops, against the text without it. Both texts are
run whole, as C++ (clang's vectors have GLSL's swizzles), on the same random inputs: every format, number type and endian (the
invalid ones too), streams in, across and outside the draw's four windows, indices past the count, NaN and infinite values; the
words stored, their addresses and order, and gl_Position must agree. Also with the format given as constants (pass expfmt, and
port 1144's registers past c31: constants 940-943 and 946 as render/export_words.h gives them) and the windows read from the
constant buffer (pass expwin).

    expflat_test.py                      the sample in tools/tests/data (this repository's own shader, no game's)
    expflat_test.py GLSL [GLSL ...]      vertex shaders of a shader build (the texts before deko3d_glsl_opt.py); one that reads
                                         textures or anything else the harness has not is reported as not run
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import deko3d_glsl_opt as opt  # noqa: E402
import xenos_recomp_build as xr  # noqa: E402

RUNS = 60000
SAMPLE = os.path.join(HERE, 'data', 'memexport_sample.vert.glsl')
HEADER = os.path.join(xr.RECOMP, 'XenosRecomp', 'shader_common.h')

PRELUDE = r"""
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <vector>
typedef unsigned uint;
typedef float vec2 __attribute__((ext_vector_type(2)));
typedef float vec3 __attribute__((ext_vector_type(3)));
typedef float vec4 __attribute__((ext_vector_type(4)));
typedef uint uvec2 __attribute__((ext_vector_type(2)));
typedef uint uvec3 __attribute__((ext_vector_type(3)));
typedef uint uvec4 __attribute__((ext_vector_type(4)));
template <class V, class S, int N> struct Make {
    V v; int n = 0;
    static S conv(float x);
    void put(float x) { if (n < N) v[n++] = conv(x); }
    void put(uint x) { if (n < N) v[n++] = S(x); }
    void put(int x) { if (n < N) v[n++] = S(x); }
    template <class W> void all(W w, int count) { for (int k = 0; k < count; k++) put(w[k]); }
    void put(vec2 w) { all(w, 2); }
    void put(vec3 w) { all(w, 3); }
    void put(vec4 w) { all(w, 4); }
    void put(uvec2 w) { all(w, 2); }
    void put(uvec3 w) { all(w, 3); }
    void put(uvec4 w) { all(w, 4); }
    void put(int __attribute__((ext_vector_type(2))) w) { all(w, 2); }
    void put(int __attribute__((ext_vector_type(3))) w) { all(w, 3); }
    void put(int __attribute__((ext_vector_type(4))) w) { all(w, 4); }
};
// A float turned into an integer saturates, NaN to 0, as on Maxwell.
static uint toUint(float x) { return !(x > 0.0f) ? 0u : x >= 4294967296.0f ? ~0u : uint(x); }
static int toInt(float x) { return x != x ? 0 : x >= 2147483648.0f ? 2147483647 : x < -2147483648.0f ? int(0x80000000u) : int(x); }
static uint toUint(int x) { return uint(x); }
static uint toUint(uint x) { return x; }
static uint toUint(bool x) { return x; }
static int toInt(uint x) { return int(x); }
static int toInt(int x) { return x; }
template <class V, class S, int N> S Make<V, S, N>::conv(float x) { if constexpr (S(0.5f) == S(0)) return S(toUint(x)); else return x; }
template <class V, class S, int N, class A, class... R> static V make(A a, R... r) {
    Make<V, S, N> m;
    m.put(a);
    (m.put(r), ...);
    if constexpr (sizeof...(R) == 0)  // one scalar: every component
        while (m.n < N) {
            m.v[m.n] = m.v[0];
            m.n++;
        }
    return m.v;
}
#define vec2(...) make<vec2, float, 2>(__VA_ARGS__)
#define vec3(...) make<vec3, float, 3>(__VA_ARGS__)
#define vec4(...) make<vec4, float, 4>(__VA_ARGS__)
#define uvec2(...) make<uvec2, uint, 2>(__VA_ARGS__)
#define uvec3(...) make<uvec3, uint, 3>(__VA_ARGS__)
#define uvec4(...) make<uvec4, uint, 4>(__VA_ARGS__)
static uint floatBitsToUint(float x) { uint u; std::memcpy(&u, &x, 4); return u; }
static float uintBitsToFloat(uint x) { float f; std::memcpy(&f, &x, 4); return f; }
static uvec2 floatBitsToUint(vec2 x) { return (uvec2)x; }
static uvec3 floatBitsToUint(vec3 x) { return (uvec3)x; }
static uvec4 floatBitsToUint(vec4 x) { return (uvec4)x; }
static float max(float a, float b) { return std::fmax(a, b); }
static float min(float a, float b) { return std::fmin(a, b); }
static uint max(uint a, uint b) { return a > b ? a : b; }
static uint min(uint a, uint b) { return a < b ? a : b; }
static float clamp(float x, float a, float b) { return std::fmin(std::fmax(x, a), b); }
static float roundEven(float x) { return std::nearbyint(x); }
static float dot(vec4 a, vec4 b) { return a.x * b.x + a.y * b.y + a.z * b.z + a.w * b.w; }
struct mat4 {
    vec4 a, b, c, d;
    mat4(vec4 a_, vec4 b_, vec4 c_, vec4 d_) : a(a_), b(b_), c(c_), d(d_) {}
};
static vec4 operator*(const mat4& m, vec4 v) { return m.a * v.x + m.b * v.y + m.c * v.z + m.d * v.w; }
static int bitCount(uint x) { return __builtin_popcount(x); }
// (deko3d_glsl_opt.py's pass sel: dk_sel has GLSL overloads by type; here one template)
template <class T> static T dk_sel(bool c, T a, T b) { return c ? a : b; }
static uint bitfieldExtract(uint x, int at, int n) { return n >= 32 ? x >> at : (x >> at) & ((1u << n) - 1u); }
typedef int ivec2 __attribute__((ext_vector_type(2)));
typedef int ivec3 __attribute__((ext_vector_type(3)));
typedef int ivec4 __attribute__((ext_vector_type(4)));
static float fract(float x) { return x - std::floor(x); }
static float mix(float a, float b, float t) { return a * (1.0f - t) + b * t; }
typedef ivec2 bvec2;
typedef ivec3 bvec3;
typedef ivec4 bvec4;
#define bvec2(...) make<ivec2, int, 2>(__VA_ARGS__)
#define bvec3(...) make<ivec3, int, 3>(__VA_ARGS__)
#define bvec4(...) make<ivec4, int, 4>(__VA_ARGS__)
#define EACH(V, B, N) \
    static V abs(V x) { return __builtin_elementwise_abs(x); } \
    static V floor(V x) { return __builtin_elementwise_floor(x); } \
    static V trunc(V x) { return __builtin_elementwise_trunc(x); } \
    static V roundEven(V x) { for (int k = 0; k < N; k++) x[k] = std::nearbyint(x[k]); return x; } \
    static V fract(V x) { return x - __builtin_elementwise_floor(x); } \
    static V max(V a, V b) { for (int k = 0; k < N; k++) a[k] = std::fmax(a[k], b[k]); return a; } \
    static V min(V a, V b) { for (int k = 0; k < N; k++) a[k] = std::fmin(a[k], b[k]); return a; } \
    static V clamp(V x, V a, V b) { return min(max(x, a), b); } \
    static B greaterThan(V a, V b) { return (a > b) & 1; } \
    static B equal(V a, V b) { return (a == b) & 1; } \
    static B notEqual(V a, V b) { return (a != b) & 1; } \
    static V mix(V a, V b, V t) { return a * (1.0f - t) + b * t; } \
    static V mix(V a, V b, float t) { return a * (1.0f - t) + b * t; } \
    static V mix(V a, V b, B t) { for (int k = 0; k < N; k++) if (t[k]) a[k] = b[k]; return a; }
EACH(vec2, ivec2, 2)
EACH(vec3, ivec3, 3)
EACH(vec4, ivec4, 4)
static float dot(vec2 a, vec2 b) { return a.x * b.x + a.y * b.y; }
static float dot(vec3 a, vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
// What a shader reads of the guest's memory (vertices) and of textures: words that depend on where it reads, and on the run.
static uint g_seed;
static uint mixed(uint x) { x ^= g_seed; x ^= x >> 16; x *= 0x7FEB352Du; x ^= x >> 15; x *= 0x846CA68Bu; return x ^ (x >> 16); }
static float texel(uint x) { return float(mixed(x) >> 8) / 16777216.0f * 4.0f - 2.0f; }
struct Memory {
    uint operator[](uint k) const {  // any word; in three runs of four also small numbers, as the console stores them: an index
        const uint x = mixed(k), kind = (g_seed & 3u) == 3u ? x >> 30 : g_seed & 3u;
        return kind == 0u ? x : __builtin_bswap32(kind == 1u ? x % 6u : floatBitsToUint(float(x % 6u)));
    }
};
static struct { Memory _m0; } g_DkAddressWindow;
struct Sampler { uint id; };
static uint lanes(vec2) { return 2; }  // (not sizeof: a vec3 takes 16 bytes, the last 4 of them unset)
static uint lanes(vec3) { return 3; }
static uint lanes(vec4) { return 4; }
template <class V> static vec4 textureLod(Sampler t, V at, float lod) {
    uint h = mixed(t.id + 977u) + floatBitsToUint(lod);
    for (uint k = 0; k < lanes(at); k++) h = mixed(h * 31u + floatBitsToUint(at[k]));
    return vec4{texel(h), texel(h + 1u), texel(h + 2u), texel(h + 3u)};
}
static uint half_(float f) { __fp16 h = f; uint16_t u; std::memcpy(&u, &h, 2); return u; }
static uint packHalf2x16(vec2 v) { return half_(v.x) | (half_(v.y) << 16); }
static struct { vec4 v[264]; } g_UboVertex;
static struct { uvec4 v[128]; } g_UboShared;
static vec4 gl_Position;
static float gl_ClipDistance[8];
static uint gl_VertexID, gl_InstanceID;
static std::vector<uint64_t> g_out;
struct Word { uint at; void operator=(uint v) { g_out.push_back(uint64_t(at) << 32 | v); } };
static struct { struct { Word operator[](uint k) { return {k}; } } _m0; } g_DkMemExport;
static uint C940, C941, C942, C943, C946;
"""

MAIN = r"""
#undef uint
#undef int
#undef float
int main(int argc, char** argv) {
    std::mt19937 rng(11);
    const int runs = argc > 1 ? std::atoi(argv[1]) : RUNS;
    const auto pick = [&](uint n) { return uint(rng() % n); };
    const uint formats[] = {36, 37, 38, 31, 32, 6, 7, 25, 26, 33, 34, 35};
    uint64_t words = 0;
    int bad = 0;
    for (int run = 0; run < runs && bad < 5; run++) {
        for (auto& v : g_UboShared.v)
            for (int k = 0; k < 4; k++)
                v[k] = rng();
        for (auto& v : g_UboVertex.v)
            for (int k = 0; k < 4; k++)
                v[k] = float(int(pick(65)) - 32) * 0.125f;
        uint base[4], at = 0;
        for (int w = 0; w < 4; w++) {
            const uint sizes[] = {0, 16, 64, 256, 4096};
            const uint size = sizes[pick(5)];
            base[w] = pick(1u << 27) * 4u;
            g_UboShared.v[WINDOW + w] = uvec4{base[w], size, at, uint(rng())};
            at += size;
        }
        C940 = C941 = C942 = C943 = C946 = 0;
        if (run % 4 == 3)  // a draw's constants name the first 32 registers with one; here any, as another shader's might
            C946 = pick(8);
        uint rank = 0;
        for (const int c : STREAMS) {
            const uint format = pick(13) ? formats[(run + rank) % 12] : pick(64);
            const uint info = 0x4B000000u | pick(8) << 16 | format << 8 | pick(32) << 3 | (pick(6) ? pick(4) : pick(8));
            const uint w = pick(4), size = g_UboShared.v[WINDOW + w].y;
            const uint starts[] = {0, 0, 0, 4, 8, size - 16, size - 4, size, uint(-4), uint(-16)};
            const float first = pick(16) ? float(pick(4)) : -1.0f, count = pick(8) ? 1000.0f : float(pick(6)) - 1.0f;
            g_UboVertex.v[c] = vec4{uintBitsToFloat(0x40000000u | (((base[w] + starts[pick(10)]) >> 2) & 0x3FFFFFFFu)),
                                    8388608.0f + first, uintBitsToFloat(info), 8388608.0f + count};
            if (run % 2 && uint(c) / 32 == (run % 4 == 3 ? C946 : 0u) && c % 32 < 31 && rank < 3) {
                C940 |= 1u << (c % 32);
                (rank == 0 ? C941 : rank == 1 ? C942 : C943) = info;
                rank++;
            }
        }
        const float scales[] = {0.4f, 1.0f, 1.5f, 600.0f, 70000.0f, 5e9f}, odd[] = {0.0f, 1.0f, -1.0f, NAN, INFINITY, -INFINITY};
        const float scale = scales[pick(6)];
        const auto value = [&] { return pick(16) ? (float(rng()) / 4294967296.0f * 2.0f - 1.0f) * scale : odd[pick(6)]; };
        gl_VertexID = pick(6);
        g_seed = rng();
        gl_InstanceID = 0;
        INPUTS
        const auto keep = [](float x) { g_out.push_back(0xFFFFFFFF00000000ull | (x != x ? 0x7FC00000u : floatBitsToUint(x))); };
        g_out.clear();
        gl_Position = 0.0f;
        CLEAR_OUTPUTS
        before::shader();
        words += g_out.size();
        KEEP_OUTPUTS
        const auto was = g_out;
        const vec4 position = gl_Position;
        g_out.clear();
        gl_Position = 0.0f;
        CLEAR_OUTPUTS
        after::shader();
        KEEP_OUTPUTS
        if (was != g_out || std::memcmp(&position, &gl_Position, 16)) {
            std::printf("run %d: %zu words before, %zu after\n", run, was.size(), g_out.size());
            for (size_t k = 0, shown = 0; k < was.size() && k < g_out.size() && shown < 4; k++)
                if (was[k] != g_out[k])
                    shown++, std::printf("  word %zu: %016llx before, %016llx after\n", k, (unsigned long long)was[k], (unsigned long long)g_out[k]);
            for (int k = 0; k < 4; k++)
                if (floatBitsToUint(position[k]) != floatBitsToUint(gl_Position[k]))
                    std::printf("  position %d: %08x before, %08x after\n", k, floatBitsToUint(position[k]), floatBitsToUint(gl_Position[k]));
            bad++;
        }
    }
    std::printf("%llu words, bad %d\n", (unsigned long long)words, bad);
}
"""


def to_cpp(text, space):
    """The GLSL vertex shader as C++ in a namespace of its own."""
    text = re.sub(r'//[^\n]*', '', text)
    text = re.sub(r'^#(?:version|extension)[^\n]*$', '', text, flags=re.M)
    inputs = re.findall(r'layout\(location = \d+\) in (\w+) (\w+);', text)
    outputs = re.findall(r'layout\(location = \d+\) out (\w+) (\w+);', text)
    size = {'sampler2D': 'vec2{64, 32}', 'sampler3D': 'vec3{16, 8, 4}', 'sampler2DArray': 'vec3{64, 32, 4}'}
    samplers = re.findall(r'layout\(binding = (\d+)\) uniform (sampler\w+) (\w+);', text)
    for b, t, n in samplers:
        text = re.sub(r'\btextureSize\(%s, 0\)' % n, size.get(t, 'textureSize'), text)
    text = re.sub(r'layout\([^)]*\)[^;{]*(?:\{[^}]*\}[^;]*)?;', '', text)
    text = ''.join(f'static const Sampler {n} = {{{b}u}};\n' for b, t, n in samplers) + text
    text = re.sub(r'\n(?:out float gl_ClipDistance\[\d+\]|invariant gl_Position|in int gl_\w+);', '\n', text)
    text = re.sub(r'const uint (\w+) = SPIRV_CROSS_CONSTANT_ID_(94[0-36]);', r'#undef \1\n#define \1 C\2', text)
    text = re.sub(r'(uvec4 _\w+\[4\]) = uvec4\[\]\(([^;]*)\);', r'\1 = {\2};', text)
    text = re.sub(r'^\w+ dk_sel\([^\n]*\n', '', text, flags=re.M)
    text = re.sub(r'\buint\(', 'toUint(', text)
    text = re.sub(r'\bint\(', 'toInt(', text)
    text = re.sub(r'(?<![\w.])(\d+\.\d+(?:e[+-]?\d+)?)(?!\w)', r'\1f', text)
    return f'namespace {space} {{\n' + text.replace('void main()', 'static void shader()') + '\n}\n', inputs, outputs


def compare(path, folder, env, ubo):
    """'' if both texts store the same, 'not run ...' if the harness cannot run it, else what differs."""
    text = open(path, encoding='utf-8').read()
    passes = opt.DEFAULT.split(',')
    if 'expflat' not in passes:
        passes.insert(passes.index('expwin'), 'expflat')
    # (expparts: an experiment that only adds tests of its constant around the stores and inputs)
    before = opt.optimise(text, [p for p in passes if p not in ('expflat', 'expparts', 'expfmt')], 'vert')
    after = opt.optimise(text, [p for p in passes if p != 'expparts'], 'vert')
    if before == after:
        return 'not run: the pass left it as it is', 0
    body = after[after.index('\nvoid main()'):]
    if 'g_DkMemExport' in body or body.count(' dkExport(') != text.count('g_DkMemExport._m0['):
        return 'an export is left in main, or one is missing', 0
    window = int(re.search(r's0 = g_UboShared\.v\[(\d+)u\]', after).group(1))
    streams = sorted({int(n) for n in re.findall(r'\+ g_UboVertex\.v\[(\d+)u\]\.xyzw;', text)})
    a, inputs, outputs = to_cpp(before, 'before')
    b, _, outputs_after = to_cpp(after, 'after')
    sizes = {'vec2': 2, 'vec3': 3, 'vec4': 4}
    if outputs != outputs_after or any(t not in sizes and t != 'float' for t, _ in outputs):
        return 'other outputs, or one of a type the harness has not', 0
    if any(t not in sizes and t != 'float' for t, _ in inputs):
        return 'not run: an input of another type', 0
    declare = ''.join(f'static {t} {n};\n' for t, n in inputs + outputs)
    # an output counts as a store at an address no export has; a NaN as a NaN (which one is the C++ compiler's choice here)
    clear = ' '.join(f'{n} = 0.0f;' for _, n in outputs)
    kept = ' '.join(f'for (int k = 0; k < {sizes[t]}; k++) keep({n}[k]);' if t in sizes else f'keep({n});' for t, n in outputs)
    fill = ' '.join(f'for (int k = 0; k < {sizes[t]}; k++) {n}[k] = value();' if t in sizes else f'{n} = value();' for t, n in inputs)
    fill += ''.join(f' if (pick(4)) {n}.x = float(pick(6));' for t, n in inputs if t in sizes)  # an index
    cpp = os.path.join(folder, 'run.cpp')
    main = MAIN.replace('RUNS', str(RUNS)).replace('WINDOW', str(window)).replace('INPUTS', fill).replace(
        'STREAMS', '{' + ', '.join(map(str, streams)) + '}').replace('CLEAR_OUTPUTS', clear).replace('KEEP_OUTPUTS', kept)
    open(cpp, 'w', encoding='utf-8', newline='\n').write(
        f'#define SPIRV_CROSS_CONSTANT_ID_944 {ubo}u\n' + PRELUDE + declare + a + b + main)
    exe = os.path.join(folder, 'run.exe')
    r = subprocess.run([xr.CXX, '-std=c++20', '-O1', '-ffp-contract=off', '-w', '-static', cpp, '-o', exe], capture_output=True, text=True, env=env)
    if r.returncode:
        return 'not run: ' + next((l for l in r.stderr.split('\n') if 'error' in l), r.stderr[:300]), 0
    # (a game's shader whose export address or test comes from its vertices or a texture stores in few of the runs: more runs)
    for runs in (RUNS, RUNS * 40) if sys.argv[1:] else (RUNS,):
        out = subprocess.run([exe, str(runs)], capture_output=True, text=True, env=env).stdout
        m = re.search(r'(\d+) words, bad (\d+)\s*$', out)
        if not m:
            return 'the run ended early: ' + out[:200], 0
        if m.group(2) != '0' or int(m.group(1)) > 1000:
            break
    if m.group(2) != '0':
        return 'DIFFERENT: ' + out[:400], int(m.group(1))
    return ('' if int(m.group(1)) > (1000 if sys.argv[1:] else RUNS // 4) else f'too few words stored to say: {m.group(1)}'), int(m.group(1))


def main():
    if not xr.available():
        print('expflat_test: skipped (no host clang++)')
        return 0
    env = dict(os.environ)
    if xr.CLANG:
        env['PATH'] = xr.CLANG + os.pathsep + env.get('PATH', '')
    files, errors, words = sys.argv[1:] or [SAMPLE], [], 0
    not_run = 0
    with tempfile.TemporaryDirectory() as folder:
        for f in files:
            for ubo in (0, 1):
                e, n = compare(f, folder, env, ubo)
                words += n
                if e.startswith('not run') and sys.argv[1:]:
                    not_run += ubo
                    if ubo:
                        print(os.path.basename(f) + ':', e[:200])
                elif e:
                    errors.append(f'{os.path.basename(f)} (constant 944 = {ubo}): {e}')
    if not sys.argv[1:]:
        text = open(SAMPLE, encoding='utf-8').read()

        def kept(what, old, new):
            if old not in text:
                errors.append('the sample has no ' + old)
            elif 'dkExport' in opt.pass_expflat(text.replace(old, new, 1)):
                errors.append('replaced although ' + what)
        # A block that is not memExport's, or does more: the text stays.
        kept('a format is missing', 'case 26u:', 'case 27u:')
        kept('the count is not the address register\'s', '.w - 8388608.0', '.w - 8388607.0')
        kept('the block sets something else too', 'g_DkMemExport._m0[', 'gl_Position.x = 1.0; g_DkMemExport._m0[')
        kept('the windows are not four in a row', 'g_UboShared.v[64u]);', 'g_UboShared.v[65u]);')
        kept('the scale is another', '4294967296.0', '4294967040.0')
        kept('what a block sets is read after it', '    gl_Position = ', '    gl_Position.x = ' + re.search(
            r'\n    float (_\d+);', text).group(1) + ';\n    gl_Position = ')
        # Port 1144: the sample exports through c12 and c36, by one product: each named by its own bank only; a text whose
        # address register is another sum is left alone, and a shader with c0-c30 alone does not declare 946.
        spec = opt.pass_expfmt(text)
        if not all(s in spec for s in ('((g_sasrtExpSet >> 12u) & 1u) != 0u && (g_renutExpBank == 0u)',
                                       '((g_sasrtExpSet >> 4u) & 1u) != 0u && (g_renutExpBank == 1u)')):
            errors.append('expfmt did not take c12 and c36')
        low = opt.pass_expfmt(text.replace('g_UboVertex.v[36u]', 'g_UboVertex.v[20u]'))
        if 'ID_946' in low or '((g_sasrtExpSet >> 20u) & 1u) != 0u) ?' not in low:
            errors.append('expfmt with c12 and c20 is not what it was')
        other = re.sub(r'(vec4 _\d+ = )([^;\n]+) \* vec4\(0\.0, 1\.0, 0\.0, 0\.0\);', r'\1in_var_POSITION0 + \2 * vec4(0.0, 1.0, 0.0, 0.0);', text)
        if other == text or opt.pass_expfmt(other) != other:
            errors.append('expfmt took an address register that is not index * (0, 1, 0, 0) + c')
        once = opt.pass_expflat(text)
        if opt.pass_expflat(once) != once or 'dkExport' not in once:
            errors.append('run twice it is not the same')
        if 'dkExport' in opt.optimise(text, [p for p in opt.DEFAULT.split(',') if p != 'expflat'], 'vert'):
            errors.append('there without the pass')
        # The pass writes what shader_common.h's memExport does: a change there has to be made in EXPFLAT_FN too.
        header = open(HEADER, encoding='utf-8').read()
        part = header[header.index('uint memExportElement('):]
        part = re.sub(r'//[^\n]*|\s+', '', part[:part.index('\n#endif')])
        import hashlib
        if hashlib.sha256(part.encode()).hexdigest()[:16] != '1300e0d8eff1d729':
            errors.append('memExport in shader_common.h changed: bring EXPFLAT_FN in line, make the sample again, then this hash')
    if sys.argv[1:] and not words and not errors:
        errors.append('none of these shaders could be run')
    for e in errors:
        print('FAILED:', e)
    print('expflat_test:', 'ok' if not errors else f'{len(errors)} failures', f'({len(files)} shaders, {not_run} not run, {words} words)')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
