#!/usr/bin/env python3
"""Port 794 (pgr3-nx's GPU round and small fixes), the parts that run without a GPU:

  - the raw vertex inputs' constants: render/pipeline.cpp's AddRawVertexInputs and RawVertexFormat, compiled with stand-in types, against
    tools/deko3d_variant_cache.py's raw_constants (the DKSH cache's guess) on random layouts: the same constants, or none on both sides;
  - banjo_renut_game_3d_height (render/surfaces.cpp): at 720 the menu's heights round to a multiple of 9 as before; at 600 each height is the
    3D frame's own lines (720 lines: the targets x1.2), and back;
  - tools/deko3d_glsl_opt.py: jumpsel and rawvin in the default pass list, negabs out of it (not exact for every game); mbhalf leaves a
    shader that is not pgr3-nx's motion blur alone; jumpsel changes none of Beautiful Katamari's shaders (no jump counters in them) when the
    texts are here.

    python tools/tests/pgr3_gpu_round_test.py
"""
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_glsl_opt as g  # noqa: E402
import deko3d_variant_cache as vc  # noqa: E402

bad = 0


def check(what, ok):
    global bad
    print('  %s  %s' % ('ok  ' if ok else 'FAIL', what))
    if not ok:
        bad += 1


def take(text, start):
    """the function that starts at 'start', to its closing brace"""
    at = text.index(start)
    depth, i = 0, text.index('{', at)
    while True:
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth == 0:
                return text[at:i + 1]
        i += 1


cxx = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
pipeline = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render', 'pipeline.cpp'), encoding='utf-8').read()
surfaces = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render', 'surfaces.cpp'), encoding='utf-8').read()
names = vc.render_formats()
number = {v: k for k, v in names.items()}
FORMATS = list(vc.RAW_FORMATS) + ['R8_UNORM', 'R16G16B16A16_UINT']  # two the shader cannot take: none on both sides

if cxx:
    random.seed(794)
    cases = []
    for _ in range(400):
        streams = random.randint(1, 3)
        strides = [random.choice((8, 12, 16, 20, 24, 28, 32, 36, 40, 48, 64)) for _ in range(streams)] + [0] * (vc.RAW_STREAMS - streams)
        elements, used = [], set()
        for location in range(random.randint(1, 9)):
            slot = random.randrange(streams)
            fmt = random.choice(FORMATS)
            words = vc.RAW_FORMATS.get(fmt, (0, 1))[1]
            off = 4 * random.randrange(max(1, strides[slot] // 4 - words + 1))
            if random.random() < 0.05:
                off += 2  # not on a word: none
            elements.append((location, number[fmt], slot, off))
        reads = sorted(random.sample(range(9), random.randint(1, 9)))
        cases.append((strides, elements, reads))
    stand_in = r'''#include <algorithm>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <vector>
#define PLUME_DEKO3D 1
#define REXCVAR_GET(x) true
constexpr uint32_t kMaxVertexStreams = %d;
namespace plume {
enum class RenderFormat : uint32_t { %s };
struct RenderSpecConstant { uint32_t index, value; RenderSpecConstant() = default; RenderSpecConstant(uint32_t i, uint32_t v) : index(i), value(v) {} };
struct RenderInputElement { uint32_t location; RenderFormat format; uint32_t slotIndex, alignedByteOffset; };
static std::vector<uint32_t> g_vin;
inline const std::vector<uint32_t> *Deko3DShaderRawInputs(const void *) { return &g_vin; }
}
struct PipelineKey { uint32_t sasrt_words[36] = {}; };
struct PipelineInputs { const void *vertex_shader = nullptr; };
struct Stream { uint32_t host_stride = 0; bool used = true; };  // used: port 899's check (banjo-nx's sync: it was missing)
struct HostVertexLayout { std::vector<plume::RenderInputElement> input_elements; Stream streams[kMaxVertexStreams]; };
%s
%s
int main() {
  unsigned n, streams, count, reads;
  while (std::scanf("%%u %%u %%u", &streams, &count, &reads) == 3) {
    HostVertexLayout layout;
    for (unsigned s = 0; s < streams; ++s) std::scanf("%%u", &layout.streams[s].host_stride);
    for (unsigned i = 0; i < count; ++i) {
      plume::RenderInputElement e;
      unsigned f;
      std::scanf("%%u %%u %%u %%u", &e.location, &f, &e.slotIndex, &e.alignedByteOffset);
      e.format = plume::RenderFormat(f);
      layout.input_elements.push_back(e);
    }
    plume::g_vin.clear();
    for (unsigned i = 0; i < reads; ++i) { std::scanf("%%u", &n); plume::g_vin.push_back(n); }
    plume::RenderSpecConstant spec[64];
    uint32_t spec_count = 0;
    AddRawVertexInputs(PipelineKey{}, PipelineInputs{}, layout, spec, spec_count);
    std::sort(spec, spec + spec_count, [](auto &a, auto &b) { return a.index < b.index; });
    for (uint32_t i = 0; i < spec_count; ++i) std::printf("%%u=%%u ", spec[i].index, spec[i].value);
    std::printf("\n");
  }
}
''' % (vc.RAW_STREAMS, ', '.join(names[k] for k in sorted(names)), take(pipeline, 'uint32_t RawVertexFormat('),
       take(pipeline, 'void AddRawVertexInputs('))
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 'raw.cpp'), os.path.join(d, 'raw.exe')
        open(src, 'w').write(stand_in.replace('using F = plume::RenderFormat;', 'using F = plume::RenderFormat;'))
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        p = subprocess.run([cxx, '-std=c++20', '-O1', '-w', '-o', exe, src], capture_output=True, text=True, env=env)
        check('AddRawVertexInputs compiles with stand-in types', p.returncode == 0 or print(p.stderr[:2000]))
        if not p.returncode:
            feed = ''
            for strides, elements, reads in cases:
                live = [s for s in strides if s] or [0]
                feed += '%d %d %d %s %s %s\n' % (len(live), len(elements), len(reads), ' '.join(map(str, live)),
                                                 ' '.join('%d %d %d %d' % e for e in elements), ' '.join(map(str, reads)))
            got = subprocess.run([exe], input=feed, capture_output=True, text=True, env=env).stdout.splitlines()
            same = some = 0
            for (strides, elements, reads), line in zip(cases, got):
                want = vc.raw_constants(set(reads), strides, elements, names)
                mine = dict(tuple(map(int, kv.split('='))) for kv in line.split())
                same += want == mine
                some += bool(want)
            check('the renderer and the DKSH cache tool give the same raw input constants: %d of %d layouts (%d with constants)'
                  % (same, len(cases), some), same == len(cases) and len(got) == len(cases) and some > 20)

    # banjo_renut_game_3d_height
    code = r'''#include <algorithm>
#include <cstdint>
#include <cstdio>
static int32_t g_base = 720;
static int32_t Game3DHeight() { return g_base; }
%s
%s
int main() {
  int bad = 0;
  for (int want = 360; want <= 1080; ++want) {
    g_base = 720;
    const int32_t h = ScaleHeightForLines(want);
    bad += h != std::clamp((want + 4) / 9 * 9, 360, 1080) || LinesForScaleHeight(h) != h;
    g_base = 600;
    bad += LinesForScaleHeight(ScaleHeightForLines(want)) != want;
  }
  g_base = 600;
  std::printf("%%d %%d %%d %%d", bad, ScaleHeightForLines(720), ScaleHeightForLines(1080), LinesForScaleHeight(864));
}
''' % (take(surfaces, 'static int32_t ScaleHeightForLines('), take(surfaces, 'static int32_t LinesForScaleHeight('))
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 'h.cpp'), os.path.join(d, 'h.exe')
        open(src, 'w').write(code)
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        p = subprocess.run([cxx, '-std=c++20', '-O1', '-w', '-o', exe, src], capture_output=True, text=True, env=env)
        check('the 3D height functions compile', p.returncode == 0 or print(p.stderr[:1500]))
        if not p.returncode:
            got = subprocess.run([exe], capture_output=True, text=True, env=env).stdout.split()
            check('game_3d_height: 720 rounds as before, 600 gives each height its own lines (720 -> x1.2, 1080 -> x1.8): ' + ' '.join(got),
                  got == ['0', '864', '1296', '720'])
else:
    print('        (no host compiler: the C++ parts not run)')

# the pass list
default = g.DEFAULT.split(',')
check('jumpsel and rawvin in the default passes, negabs not', 'jumpsel' in default and 'rawvin' in default and 'negabs' not in default)
plain = '#version 460\nlayout(location = 0) out vec4 o;\nvoid main()\n{\n    o = vec4(1.0);\n}\n'
check('mbhalf leaves another shader alone', g.pass_mbhalf(plain, 'ps_0123456789ABCDEF') == plain)
folder = os.path.join(ROOT, 'out', 'deko3d_shaders', 'glsl_opt')
if os.path.isdir(folder):
    texts = [open(os.path.join(folder, n), encoding='utf-8').read() for n in sorted(os.listdir(folder)) if n.startswith('ps_')]
    check('jumpsel changes none of the %d pixel shaders here (no jump counters)' % len(texts), all(g.pass_jumpsel(t) == t for t in texts))
print('ALL OK' if not bad else 'FAILED: %d' % bad)
sys.exit(1 if bad else 0)
