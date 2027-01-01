#!/usr/bin/env python3
"""Port 1546 (renut_draw_into_swap_image): the pass whose picture is presented is drawn straight into the display's image. The renderer's own
functions (render/draw.cpp from "Port 1546 (renut_draw_into_swap_image): the presented pass" on, and the hand-over they work in;
render/surfaces.cpp SwapDepthImageLocked, SwapAliasLeaveLocked; render/swap_target_rule.h) against plain memory and a display with three images,
which it lends in any order and may show for two presents: the world of handover_share_test.py with a present at each frame's end.
What the display has is never written, every present shows the picture its texture has, every texture keeps its picture, the images
the renderer owns come back, and a steady frame is presented without a copy. Then the rule alone.
  python tools/tests/swap_target_test.py [--mutants]"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import handover_share_test as h  # noqa: E402

DISPLAY = r'''
namespace plume {
static RenderTexture *g_alias[4];
static std::unique_ptr<RenderTexture> Deko3DSwapImageAlias(void *, uint32_t index) {
  CHECK(!g_alias[index], "a second target over image %u", index);
  auto t = std::make_unique<RenderTexture>(); t->swap = int(index); t->width = 128; t->format = RenderFormat::A; t->samples = 1; g_alias[index] = t.get(); return t;
}
static void Deko3DHoldColourClears(RenderTexture *) {}
}
namespace banjo::renut_gpu { static bool Deko3DCoveredClearsOn() { return true; } }
struct PresentImage { plume::RenderTexture *texture = nullptr; uint32_t source_width = 0, source_height = 0; float gamma = 0.0f; };
static HostTexture *g_all = nullptr;  // twelve
static HostTexture *FindHostTextureLocked(u32 va) { return va ? &g_all[va - 1] : nullptr; }
static void TexturesHoldingLocked(const DepthImage *image, std::vector<HostTexture *> &out) { for (int i = 0; i < 12; ++i) if (g_all[i].held.get() == image) out.push_back(&g_all[i]); }
static PresentImage FrontBufferImageLocked(u32 va) {
  HostTexture &t = *FindHostTextureLocked(va);
  return {t.handed_from ? t.handed_from->texture.get() : t.held_current ? t.held->texture.get() : t.texture.get()};
}
static uint64_t NewImageGenerationLocked() { return g_generation++; }
struct Display {
  enum { kFree, kRenderer, kDisplay };
  int state[3] = {}, order[2] = {-1, -1}; bool pending = false, refuse = false; uint32_t index = 0; uint32_t salt = 0;
  uint32_t take() {
    int free[3], n = 0; for (int i = 0; i < 3; ++i) if (state[i] == kFree) free[n++] = i;
    CHECK(n > 0, "the display has every image");
    const int i = free[(salt = salt * 7 + 3) % uint32_t(n)]; state[i] = kRenderer; return uint32_t(i);
  }
  void show(uint32_t i) { state[i] = kDisplay; if (order[0] >= 0) state[order[0]] = kFree; order[0] = order[1]; order[1] = int(i); }
};
static Display g_display;
bool EarlySwapImageLocked(uint32_t w, uint32_t h, uint32_t &index) {
  if (g_display.pending || g_display.refuse || w != 128 || h != 64) return false;
  index = g_display.index = g_display.take(); g_display.pending = true; return true;
}
'''

MAIN = r'''
static bool MayWrite(const plume::RenderTexture *t) { return t->swap < 0 || g_display.state[t->swap] == Display::kRenderer; }
struct Screen : World {
  int presents = 0;
  Screen() { g_all = t; g_display = Display{}; g_into_swap = true; g_swap_rule = SwapTargetRule{}; g_may_write = &MayWrite; g_before_clear = &SwapTargetBeforeClearLocked; }
  ~Screen() { if (g_display.pending) present(0); resize(); g_may_write = nullptr; g_before_clear = nullptr; g_into_swap = false; }
  bool present(int k, bool game = true, bool plain = true) {
    ++presents;
    PresentImage image = FrontBufferImageLocked(State().last_front_buffer = u32(k + 1));
    const bool early = std::exchange(g_display.pending, false); const uint32_t i = early ? g_display.index : g_display.take();
    const bool straight = SwapTargetPresentLocked(&image, i, early, plain, game);
    CHECK(image.texture->content == it[k], "a present of texture %d shows %llu, not %llu", k, (unsigned long long)image.texture->content, (unsigned long long)it[k]);
    CHECK((image.texture->swap == int(i)) == straight, "the picture is in image %d, the present is of %u, drawn: %d", image.texture->swap, i, !straight);
    CHECK(!straight || (early && plain && game), "not to be left out");
    if (!straight && plume::g_alias[i]) plume::g_alias[i]->content = next++;  // the present's draw, or an overlay's
    g_display.show(i);
    return straight;
  }
  void retire(int i) {  // RetireTarget and BuildTarget of render/surfaces.cpp
    HostSurface &x = s[i]; DepthHandOverBeforeRetireLocked(&x);
    if (x.swap_index >= 0) SwapDepthImageLocked(x, g_swap_aliases.home[x.swap_index]);
    CHECK(x.texture && x.texture->swap < 0, "a target takes the display's image with it"); x.texture->released = true;
    x.texture = std::make_unique<plume::RenderTexture>(); x.texture->width = x.width; x.texture->format = x.format; x.texture->samples = x.samples; x.generation = g_generation++; put(i);
  }
  void resize() {
    CHECK(!g_display.pending, "a resize with an image out"); SwapImagesGoLocked();
    for (const HostSurface &x : s) CHECK(x.texture->swap < 0, "a target in an image of the old swap chain");
    for (const HostTexture &x : t) CHECK(!x.held || !x.held->texture || x.held->texture->swap < 0, "a texture in an image of the old swap chain");
    for (plume::RenderTexture *&a : plume::g_alias) a = nullptr;
    const uint32_t salt = g_display.salt; g_display = Display{}; g_display.salt = salt;
  }
  void frame(int front, bool more) {  // two passes into target 0 before the last one, which the front buffer takes
    whole(0); draw(0); resolve(0, 6); whole(0); draw(4); resolve(4, 7); whole(4); draw(0); resolve(0, 8); whole(0); draw(1); if (more) draw(3);
    whole(0); draw(0); draw(0); resolve(0, front); whole(0);
  }
};
int main() {
  std::mt19937 rng(1546);
  uint64_t straight = 0, presents = 0;
  for (int run = 0; run < 3000; ++run) {
    banjo::renut_gpu::g_ab_off_plain = 0;
    Screen w; const int odd = 20 + int(rng() % 400); const int fronts = 1 + run % 3;
    for (int f = 0; f < 60; ++f, ++g_frame) {
      const int front = 2 + f % fronts;
      const auto some = [&] {
        while (rng() % uint32_t(odd) == 0 || rng() % 60 == 0) {
          const int i = int(rng() % 5), k = int(rng() % 12), op = int(rng() % 24); const char *what = "a draw";
          if (op < 3) w.draw(i);
          else if (op < 6) w.whole(i), what = "a whole clear";
          else if (op < 11) w.resolve(i, k), what = "a resolve";
          else if (op < 12) { if (w.t[k].handed_from || w.t[k].held_current) MaterialiseLocked(w.t[k], false); what = "a drawing out"; }
          else if (op < 15) w.exchange(i, k), what = "an exchange";
          else if (op < 16) w.forget(k), what = "a texture made anew";
          else if (op < 17) w.retire(i), what = "a target made anew";
          else if (op < 18) { if (!g_display.pending) w.resize(); what = "a resize"; }
          else if (op < 19) w.present(k, false), what = "a present while the game stalls";
          else if (op < 20) w.present(k, true, rng() % 2), what = "another present";
          else if (op < 21) g_display.refuse = !g_display.refuse;
          else if (op < 22) banjo::renut_gpu::g_ab_off_plain = rng() % 2 ? 671 : 0;
          else w.exchange(1, front), w.draw(4), w.resolve(4, front), what = "a copy and a multisampled resolve";
          w.check(what);
        }
      };
      some(); w.whole(0); some(); w.draw(0); some(); w.resolve(0, 6); some(); w.whole(0); some(); w.draw(4); w.resolve(4, 7); some(); w.whole(4); w.exchange(1, 7); some(); w.whole(0); some(); w.draw(0); some(); w.draw(0);
      some(); w.resolve(0, front); some(); w.whole(0); some(); w.check("a frame"); straight += w.present(front, true, rng() % 50 != 0); w.check("a present"); ++presents;
    }
  }
  CHECK(straight > presents / 10 && g_swap_counts.lost == 0, "%llu of %llu presents straight, %llu lost", (unsigned long long)straight, (unsigned long long)presents, (unsigned long long)g_swap_counts.lost);
  CHECK(g_swap_counts.copied_out > 500, "%llu copied out", (unsigned long long)g_swap_counts.copied_out);
  // Steady frames, with one to three front buffers.
  for (int fronts = 1; fronts <= 3; ++fronts) {
    banjo::renut_gpu::g_ab_off_plain = 0;
    Screen w; int got = 0, made = 0; uint64_t copies = 0; const int drawn = g_drawn;
    for (int f = 0; f < 700; ++f, ++g_frame) {
      if (f == 100) got = 0, made = g_images, copies = g_swap_counts.copied_out;
      w.frame(2 + f % fronts, f % 5 == 0); w.check("a steady frame"); got += w.present(2 + f % fronts); w.check("a steady present");
    }
    made = g_images - made; copies = g_swap_counts.copied_out - copies;
    std::printf("%d front buffers: %d of 600 steady presents without a copy, %d images made, %d pictures copied out\n", fronts, got, made, int(copies));
    CHECK(fronts == 3 ? got <= 300 && copies < 300 : got == 600 && copies == 0, "not what the display allows"); CHECK(made == 0 && g_drawn == drawn + 700, "%d images made, %d resolves drawn", made, g_drawn - drawn);
  }
  {  // a pass longer than kDraws, and the A/B's other half
    Screen w; int got = 0; for (int f = 0; f < 60; ++f, ++g_frame) { w.whole(0); for (int n = 0; n < 70; ++n) w.draw(0); w.resolve(0, 2); w.whole(0); got += w.present(2); } CHECK(got == 0, "a long pass drawn into the display's image");
    banjo::renut_gpu::g_ab_off_plain = 671; for (int f = 0; f < 60; ++f, ++g_frame) { w.frame(2, false); got += w.present(2); } CHECK(got == 0, "not off");
    banjo::renut_gpu::g_ab_off_plain = 0; w.frame(2, false); CHECK(w.present(2), "the other half forgot the place");
  }
  while (!g_put_aside.empty()) DropAsideLocked();
  CHECK(plume::RenderTexture::live == 0, "%d images left", plume::RenderTexture::live);
  std::printf("%llu of %llu presents straight among random work, %llu pictures copied out; %d wrong\n", (unsigned long long)straight, (unsigned long long)presents, (unsigned long long)g_swap_counts.copied_out, failures);
  return failures != 0;
}
'''

RULE = r'''
#include <cstdio>
#include "rule.h"
using renut::gpu::SwapTargetRule;
static int bad = 0;
#define CHECK(c) do { if (!(c)) { ++bad; std::printf("line %d: %s\n", __LINE__, #c); } } while (0)
int main() {
  int a, b;
  const SwapTargetRule::Place p{&a, 3, 5}, q{&b, 3, 5};
  SwapTargetRule r;
  for (uint32_t i = 0; i < SwapTargetRule::kFrames; ++i) { CHECK(!r.Wanted(&a, 3)); r.Presented(p, true, false, false); }
  CHECK(r.Wanted(&a, 3) && !r.Wanted(&a, 2) && !r.Wanted(&b, 3) && !r.Wanted(nullptr, 0));
  r.Presented(q, true, false, false); CHECK(!r.Wanted(&a, 3) && !r.Wanted(&b, 3));
  for (int i = 0; i < 20; ++i) r.Presented(p, true, false, false);
  r.Presented(p, false, false, false); CHECK(!r.Wanted(&a, 3));  // not one to one
  for (int i = 0; i < 20; ++i) r.Presented({&a, 3, SwapTargetRule::kDraws + 1}, true, false, false);
  CHECK(!r.Wanted(&a, 3));  // a long pass
  uint32_t rests[9];
  for (int n = 0; n < 9; ++n) {
    for (int i = 0; i < 20; ++i) r.Presented(p, true, false, false);
    while (!r.Wanted(&a, 3)) r.Presented(p, true, false, false);
    r.Presented(p, true, true, false);  // taken for nothing
    rests[n] = r.rest(); CHECK(!r.Wanted(&a, 3));
  }
  CHECK(rests[0] == SwapTargetRule::kRest && rests[1] == 2 * rests[0] && rests[8] == SwapTargetRule::kRestMost);
  while (!r.Wanted(&a, 3)) r.Presented(p, true, false, false);
  for (uint32_t i = 0; i < SwapTargetRule::kGood; ++i) r.Presented(p, true, true, true);
  r.Missed(); CHECK(r.rest() == SwapTargetRule::kRest);
  std::printf("the rule: %d wrong\n", bad);
  return bad != 0;
}
'''

MUTANTS = [
    ('draw', '  SpareOfItsOwnLocked(d.held);  // port 1546\n', ''),
    ('draw', '  SpareOfItsOwnLocked(image);\n', ''),
    ('draw', '  SpareOfItsOwnLocked(d->held);  // port 1546\n', ''),
    ('draw', '         d.held->swap_index < 0 &&  // (port 1546: that one is with the display)\n', ''),
    ('draw', '    wanted = wanted || d->held_current;\n', '    wanted = false;\n'),
    ('draw', '  bool wanted = at.on || holders.empty();\n', '  bool wanted = holders.empty() && !at.on;\n'),
    ('draw', '        d->handed_generation = at.on->generation;\n', '        ;\n'),
    ('draw', 'taken && held->swap_index == int(index);', 'taken && held->swap_index >= 0;'),
    ('draw', 'plain && taken && held->swap_index', 'taken && held && held->swap_index'),
    ('draw', '    *image = FrontBufferImageLocked(State().last_front_buffer);\n', ''),
    ('draw', '    SwapImageFreeLocked(i);\n    DepthImage &home', '    DepthImage &home'),
    ('draw', '      RetireDepthImageLocked(home);\n    }\n    home = DepthImage{};', '    }\n    home = DepthImage{};'),
    ('draw', '    g_swap_rule.Missed();  // a picture lives longer', '    ;  // a picture lives longer'),
    ('draw', ' || banjo::renut_gpu::g_ab_off_plain == 671)', ')'),
    ('draw', '    State().command_list->copyTextureRegion(plume::RenderTextureCopyLocation::Subresource(home.texture.get()),\n                                            plume::RenderTextureCopyLocation::Subresource(from), 0, 0, 0, &whole);\n', ''),
    ('surfaces', '  std::swap(image.sharers, home.sharers);\n', ''),
    ('surfaces', '  if ((surface.swap_index & image.swap_index) != -1) [[unlikely]]  // port 1546\n    SwapAliasMovedLocked(surface, image);\n', ''),
    ('surfaces', '  std::swap(surface.swap_index, image.swap_index);\n', ''),
    ('rule', 'image == place_.image;\n', 'true;\n'),
    ('rule', '    if (!plain || !from.target || from.writes > kDraws) {', '    if (!plain || !from.target) {'),
]


def sources():
    s = {'draw': h.read('draw.cpp'), 'surfaces': h.read('surfaces.cpp'), 'header': h.read('surfaces.h'), 'rule': h.read('swap_target_rule.h')}
    s['present'] = h.read(os.path.join('..', 'backend', 'present.cpp'))
    return s


def run(s):
    rule = s['rule'].replace('#pragma once\n', '')
    block = h.between(s['draw'], 'SwapTargetRule g_swap_rule;\n', '// pgr3-nx (2026-12-14, pgr3_post_handover, A/B 433): PGR3\'s post chain resolves')
    # the two functions backend/present.cpp calls stand outside the unnamed namespace (they did not link before)
    head, _, rest = block.partition('\n}  // namespace\n'); public, _, tail = rest.partition('\nnamespace {\n')
    assert all(f in public for f in ('\nvoid SwapImagesGoLocked() {', '\nbool SwapTargetPresentLocked(')), 'present.cpp cannot see its functions'
    block = head + '\n' + public + '\n' + tail
    short = re.sub(r'kRest = 120, kRestMost = 7680', 'kRest = 3, kRestMost = 100', rule)
    assert short != rule
    world = h.MAIN[:h.MAIN.index('int main() {')]
    status, out = h.run(s['draw'], s['surfaces'], s['header'], main=world + MAIN,
                        more=('#define PLUME_DEKO3D\n', DISPLAY, short, 'using renut::gpu::SwapTargetRule;\n', block))
    if status:
        return status, out
    status, more = h.program(RULE, {'rule.h': rule})
    return status, out + more


def text_checks(s):
    """What the world above stands in for: the lines of the renderer it copies, and the present's order."""
    bad = []

    def order(name, text, *parts):
        at = -1
        for part in parts:
            at = text.find(part, at + 1)
            if at < 0:
                bad.append('%s: "%s" is missing or too early' % (name, part[:70]))
                return
    order('RetireTarget', h.function(s['surfaces'], '[[gnu::cold]] void RetireTarget('), 'DepthHandOverBeforeRetireLocked(&surface)',
          'if (surface.swap_index >= 0) [[unlikely]]', 'SwapDepthImageLocked(surface, g_swap_aliases.home[surface.swap_index]);',
          'FreeDepthViews(surface.handover_views)', 'Video::RetireLocked(std::move(surface.texture))')
    order('RetireDepthImageLocked', h.function(s['surfaces'], '[[gnu::cold]] void RetireDepthImageLocked('), 'if (image.swap_index >= 0) {',
          'SwapAliasLeaveLocked(image);', 'image.generation')
    clear = h.function(s['draw'], '[[gnu::noinline]] void ClearTargetsWhole(')
    order('PassWordMake', h.function(s['draw'], 'uint64_t PassWordMake()'), 'bit(kPwClearWhole, IntoSwapImageOn() || ')  # port 1621's usual way does not look
    order('ClearTargetsWhole', clear, 'HandOverBeforeColorClearLocked(clear_t.colors[i]', 'if (IntoSwapImageOn() && clear_t.color_count == 1 && (flags & 1u))',
          'SwapTargetBeforeClearLocked(clear_t.colors[0], rect);', 'BindTargets(clear_t')
    present = s['present'][s['present'].index('\nvoid PresentLocked('):]
    present = present[:present.index('\n}\n')]
    order('PresentLocked', present, 'if (g_keyboard_presentation_paused) {', 'const bool early = std::exchange(g_early.pending, false);',
          'if (!early && (s.swap_chain->needsResize()', 'if (!early) {', 'const bool acquired = early || acquire_image();', 'image_index = g_early.index;',
          'acquire = nullptr;', 'image != &diag_image && !OverlayDrawer::HasLatest();', 'straight = SwapTargetPresentLocked(', 'plan = PlanScanOut(s, *image',
          'if (straight) {', 'back = image->texture;', '} else {', 'RecordPlannedScanOut(s, *image, plan);', 'plume::RenderTextureBarrier(back, plume::RenderTextureLayout::PRESENT)',
          'detail::SubmitAndAdvance(s, acquire,')
    if present.count('return;') != 6 or present.index('const bool early') < present.index('g_keyboard_presentation_paused'):
        bad.append('PresentLocked has a new way out: does the early image stay taken on it? (%d)' % present.count('return;'))
    early = h.function(s['present'], 'bool EarlySwapImageLocked(')
    order('EarlySwapImageLocked', early, 'g_early.pending || g_early.stopped || g_keyboard_presentation_paused', 'lsfg_present::Planned(', 'record::IsProxy(',
          'record::WaitStageCall(g_last_present_call)', 'plume::Deko3DAcquireImageOnCpu(', 'g_early.pending = true;', 'record::StageCall(&StageAcquiredCall')
    order('RebuildSwapChain', s['present'][s['present'].index('void RebuildSwapChain('):], 'SwapImagesGoLocked();', 'detail::SubmitAndAdvance(s, nullptr, nullptr);',
          'detail::WaitAllSubmitted(s);', 's.swap_chain->resize()')
    return bad


def main():
    s = sources()
    bad = text_checks(s)
    status, out = run(s)
    print(out.strip())
    for line in bad:
        print(line)
    if status or bad:
        sys.exit('swap_target_test: failed')
    if '--mutants' in sys.argv:
        unseen = 0
        for i, (where, a, b) in enumerate(MUTANTS):
            if s[where].count(a) != 1:
                sys.exit('mutant %d: %d places' % (i, s[where].count(a)))
            status, out = run(dict(s, **{where: s[where].replace(a, b)}))
            print('mutant %d: %s' % (i, 'does not compile: ' + out[:300] if status == 2 else 'seen' if status else 'NOT SEEN: ' + a.strip()[:80]))
            unseen += status in (0, 2)
        if unseen:
            sys.exit('%d mutants not seen' % unseen)
    print('swap_target_test: ok')


if __name__ == '__main__':
    main()
