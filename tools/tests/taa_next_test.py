#!/usr/bin/env python3
"""Port 1977 (renut_taa_no_copy): the image the scene's target gets after TAA. The renderer's own NextLocked and DropNextLocked (render/taa.cpp), cut out of
the source and run against stand-ins for a long play: histories made anew, targets of other sizes and formats, resolves that take the target's image and leave
another, the display's image, a texture left in the target, the A/B's off half. What must hold: the pass draws into the new history and into an image that nobody
else has, of the target's size and format; a framebuffer is never one of an image or a history that is gone; and in a steady play nothing is made any more.
--mutants: broken forms, each of which must be seen. Needs clang++ in the PATH."""
import os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
cpp = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render', 'taa.cpp'), encoding='utf-8').read().replace('\r\n', '\n')


def cut(start, end):
    at = cpp.index(start)
    return cpp[at:cpp.index(end, at) + len(end)]


NEXT = cut('  struct Next {\n', '\n  } next;\n')
DROP = cut('void DropNextLocked() {\n', '\n}\n')
FIND = cut('plume::RenderFramebuffer *NextLocked(', '\n}\n')
MADE = re.search(r'  static uint64_t made = 0;\n  t\.made = made \+= 2;\n', cpp)[0]
RUN = cpp[cpp.index('bool TaaRunLocked('):]
SWAP = re.search(r'  if \(both\) \{[^\n]*\n((?:    [^\n]*\n)+)  \} else \{', RUN)[1]

HEAD = r'''
#include <cstdint>
#include <cstdio>
#include <iterator>
#include <memory>
#include <random>
#include <set>
#include <utility>
#include <vector>
static std::set<const void *> g_live;
static int g_made_textures, g_made_framebuffers;
namespace plume {
enum class RenderFormat { UNKNOWN, A, B, C };
struct RenderTexture { int w, h; RenderFormat f; RenderTexture(int w_, int h_, RenderFormat f_) : w(w_), h(h_), f(f_) { g_live.insert(this); ++g_made_textures; } ~RenderTexture() { g_live.erase(this); } };
struct RenderFramebufferDesc { const RenderTexture *c[2]; RenderFramebufferDesc(const RenderTexture **p, int, void *) : c{p[0], p[1]} {} };
struct RenderFramebuffer { const RenderTexture *c[2]; };
struct RenderPipeline { int kind; RenderFormat second; };
struct RenderShader {};
}
using plume::RenderFormat;
struct DepthImage { std::unique_ptr<plume::RenderTexture> texture; int layout = 0; uint64_t generation = 0; uint32_t host_width = 0, host_height = 0; RenderFormat format = RenderFormat::UNKNOWN;
  int samples = 1; uint32_t format_word = 0; uint64_t pp_strip = 0; };
struct HostSurface { std::unique_ptr<plume::RenderTexture> texture; int layout = 0; uint64_t generation = 0, writes = 0, pp_strip = 0; uint32_t handed = 0, w = 0, h = 0; int8_t swap_index = -1; RenderFormat format = RenderFormat::UNKNOWN;
  int samples = 1; uint32_t format_word = 0; };
static HostSurface *g_pgr3_pending_surface;
static uint64_t g_generation = 1;
static std::vector<std::unique_ptr<plume::RenderTexture>> g_retired;
static bool g_no_memory;
static bool MakeDepthImageLocked(const HostSurface &s, DepthImage &i) {
  if (g_no_memory) return false;
  i.texture = std::make_unique<plume::RenderTexture>(int(s.w), int(s.h), s.format); i.generation = g_generation++; i.host_width = s.w; i.host_height = s.h; i.format = s.format; i.samples = s.samples; i.format_word = s.format_word; i.layout = 0; return true; }
static void RetireDepthImageLocked(DepthImage &i) { g_retired.push_back(std::move(i.texture)); }
static void SwapDepthImageLocked(HostSurface &s, DepthImage &i) { std::swap(s.texture, i.texture); std::swap(s.layout, i.layout); std::swap(s.generation, i.generation); i.host_width = s.w; i.host_height = s.h; i.format = s.format; i.samples = s.samples; i.format_word = s.format_word; }
struct Video { static void DropFramebufferLocked(std::unique_ptr<plume::RenderFramebuffer> &f) { f.reset(); } };
struct Device { std::unique_ptr<plume::RenderFramebuffer> createFramebuffer(const plume::RenderFramebufferDesc &d) { ++g_made_framebuffers; return std::unique_ptr<plume::RenderFramebuffer>(new plume::RenderFramebuffer{{d.c[0], d.c[1]}}); } };
struct VideoState { std::unique_ptr<Device> device = std::make_unique<Device>(); };
enum Kind { kPlain, kOwn, kKinds };
constexpr int kFormats = 4;
constexpr RenderFormat kHistory = RenderFormat::C;
constexpr uint8_t kAll = 15;
static int FormatIndex(RenderFormat f) { return int(f); }
#define RGPU_WARN(...) (void)0
struct History { std::unique_ptr<plume::RenderTexture> texture[2]; uint32_t width = 0, height = 0, side = 0; uint64_t made = 0; };
struct Taa {
'''
MIDDLE = r'''
  std::unique_ptr<plume::RenderPipeline> both[kKinds][kFormats];
  std::unique_ptr<plume::RenderShader> resolve_vs, resolve_ps[kKinds];
} g_taa;
static std::unique_ptr<plume::RenderPipeline> PipelineLocked(VideoState &, const plume::RenderShader *, const plume::RenderShader *, RenderFormat, uint8_t, const char *, RenderFormat second) {
  return std::unique_ptr<plume::RenderPipeline>(new plume::RenderPipeline{0, second}); }
'''
MAIN = r'''
static void Make(History &t, uint32_t w, uint32_t h) {
  for (auto &x : t.texture) x = std::make_unique<plume::RenderTexture>(int(w), int(h), kHistory);
  t.width = w, t.height = h;
MADE_
}
#define CHECK(x, what) do { if (!(x)) { std::printf("seed %u, frame %d: %s\n", seed, frame, what); return 1; } } while (0)
static int Play(uint32_t seed) {
  std::mt19937 r(seed);
  VideoState s; g_taa = Taa{}; g_retired.clear(); g_no_memory = false; g_pgr3_pending_surface = nullptr;
  const uint32_t sizes[3][2] = {{1280, 720}, {1600, 900}, {1280, 736}};
  History h; HostSurface targets[2]; std::vector<DepthImage> held(1 + r() % 2);
  const auto build = [&](HostSurface &t) { const auto &z = sizes[r() % 3]; t.w = z[0], t.h = z[1]; t.format = r() % 2 ? RenderFormat::A : RenderFormat::B; t.texture = std::make_unique<plume::RenderTexture>(int(t.w), int(t.h), t.format); t.generation = g_generation++; t.layout = 0; };
  build(targets[0]); build(targets[1]); int frame = 0; const plume::RenderTexture *shown = nullptr; int which = 0, drawn = 0;
  for (; frame < 400; ++frame) {
    const bool steady = frame >= 300;  // (from here on the same target, its image taken by the same resolves)
    if (frame == 300) for (auto &x : held) x = {};
    if (!steady && r() % 40 == 0) which ^= 1;
    HostSurface &t = targets[which];
    if (!steady && r() % 50 == 0) build(t);
    if (!steady && r() % 60 == 0) { t.format = r() % 2 ? RenderFormat::A : RenderFormat::B; t.texture = std::make_unique<plume::RenderTexture>(int(t.w), int(t.h), t.format); t.generation = g_generation++; }
    if (h.width != t.w || h.height != t.h || (!steady && r() % 70 == 0)) Make(h, t.w, t.h);
    t.handed = !steady && r() % 9 == 0; t.swap_index = !steady && r() % 11 == 0 ? 1 : -1; g_pgr3_pending_surface = !steady && r() % 13 == 0 ? &targets[r() % 2] : nullptr;
    if (!steady && r() % 90 == 0) DropNextLocked();  // (TAA left)
    if (!steady && r() % 400 == 0) g_no_memory = true;
    const uint32_t n = 1 - h.side; const plume::RenderTexture *before = t.texture.get(); const bool off = !steady && r() % 5 == 0, failed = g_taa.next.failed;
    plume::RenderFramebuffer *both = off ? nullptr : NextLocked(s, kPlain, h, n, t);
    CHECK(!both || (!t.handed && t.swap_index < 0 && &t != g_pgr3_pending_surface), "drawn beside where another has to do with the target's image");
    CHECK(off || both || t.handed || t.swap_index >= 0 || &t == g_pgr3_pending_surface || g_no_memory || failed, "not drawn beside without a cause");
    CHECK(both || !g_taa.next.failed || (!g_taa.next.image.texture), "an image kept after a failure");
    if (both) {
      ++drawn;
      CHECK(g_live.count(both->c[0]) && g_live.count(both->c[1]), "a framebuffer of a texture that is gone");
      CHECK(both->c[0] == h.texture[n].get(), "not into the new history");
      CHECK(both->c[1] == g_taa.next.image.texture.get() && both->c[1] != t.texture.get(), "not into the next image, or into the one that is read");
      CHECK(both->c[1]->w == int(t.w) && both->c[1]->h == int(t.h) && both->c[1]->f == t.format, "an image of another size or format");
      CHECK(g_taa.both[kPlain][FormatIndex(t.format)]->second == t.format, "a pass for another format");
      for (auto &x : held) CHECK(!x.texture || x.texture.get() != both->c[1], "an image that a texture has");
      shown = both->c[1]; t.pp_strip = 7; g_taa.next.image.pp_strip = 7;
      HostSurface *surface = &t; Taa &t = g_taa;
SWAP_
      CHECK(surface->texture.get() == shown && g_taa.next.image.texture.get() == before && !surface->pp_strip && !g_taa.next.image.pp_strip, "the target has not the new picture");
    }
    h.side = n;
    if (steady || r() % 2) {  // a resolve takes the target's image and leaves the one its texture had
      DepthImage &x = held[size_t(frame) % held.size()];
      if (!x.texture || x.host_width != t.w || x.host_height != t.h || x.format != t.format) { x = {}; const bool m = std::exchange(g_no_memory, false); MakeDepthImageLocked(t, x); g_no_memory = m; }
      SwapDepthImageLocked(t, x);
    }
    if (r() % 3 == 0) g_retired.clear();
    if (frame == 340) g_made_textures = g_made_framebuffers = 0;
  }
  CHECK(!g_made_textures && !g_made_framebuffers, "something is still made in a steady play");
  CHECK(g_taa.next.failed || drawn > 150, "hardly ever drawn beside");
  DropNextLocked();
  for (auto &i : g_taa.next.into) CHECK(!i.framebuffer, "a framebuffer left behind");
  CHECK(!g_taa.next.image.texture, "an image left behind");
  g_taa = Taa{};
  return 0;
}
int main() { int bad = 0; for (uint32_t seed = 1; seed <= 3000 && !bad; ++seed) bad = Play(seed); if (!bad) std::printf("3000 plays\n"); return bad; }
'''


def run(broken=()):
    parts = {'NEXT': NEXT, 'DROP': DROP, 'FIND': FIND, 'MADE': MADE, 'SWAP': SWAP}
    for part, a, b in broken:
        assert parts[part].count(a) == 1, (part, a)
        parts[part] = parts[part].replace(a, b)
    source = HEAD + parts['NEXT'] + MIDDLE + parts['DROP'] + parts['FIND'] + MAIN.replace('MADE_', parts['MADE']).replace('SWAP_', parts['SWAP'])
    with tempfile.TemporaryDirectory() as d:
        name = os.path.join(d, 'next')
        open(name + '.cpp', 'w', encoding='utf-8').write(source)
        built = subprocess.run(['clang++', '-std=c++20', '-O1', '-static', '-w', name + '.cpp', '-o', name + '.exe'], capture_output=True, text=True)
        if built.returncode:
            return 'does not compile: ' + built.stderr[:1500]
        ran = subprocess.run([name + '.exe'], capture_output=True, text=True)
        return '' if ran.returncode == 0 else (ran.stdout.strip() or 'ended with %d' % ran.returncode)


BROKEN = {
    'the image of a texture that was left in it is taken': [('FIND', 'surface.handed || ', '')],
    "the display's image is taken": [('FIND', 'surface.swap_index >= 0 || ', '')],
    'the waiting target is taken': [('FIND', ' || &surface == g_pgr3_pending_surface', '')],
    'another size is not seen': [('FIND', 'image.host_width != h.width || image.host_height != h.height || ', '')],
    'another format is not seen': [('FIND', 'image.format != surface.format || ', '')],
    'a framebuffer found by its image alone': [('FIND', ' && i.history == history', '')],
    'a framebuffer found by its history alone': [('FIND', 'i.image == image.generation && ', '')],
    'both sides of a history are one': [('FIND', 'h.made | n;', 'h.made;')],
    'a new history has the old number': [('MADE', 't.made = made += 2;', 't.made = 2;')],
    'two framebuffers kept': [('NEXT', 'into[8];', 'into[2];')],
    'the image stays when TAA is left': [('DROP', 'RetireDepthImageLocked(x.image);', 'return;')],
    'the target keeps its old image': [('SWAP', 'SwapDepthImageLocked(*surface, t.next.image);', '')],
    'what was known of the old image is kept': [('SWAP', 'surface->pp_strip = t.next.image.pp_strip = 0;', '')],
}
if '--mutants' in sys.argv:
    bad = 0
    for name, broken in BROKEN.items():
        said = run(broken)
        seen = bool(said) and 'does not compile' not in said
        bad += not seen
        print('%-6s %s: %s' % ('seen' if seen else 'MISSED', name, said.split('\n')[0][:140]))
    sys.exit(bad)
said = run()
print('taa_next_test:', 'FAIL: ' + said if said else 'ok')
sys.exit(bool(said))
