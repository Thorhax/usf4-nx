#!/usr/bin/env python3
"""Port 1600: when a draw is "the draw before's but for its geometry and its constants" (render/steady_draw_rule.h, compiled for this PC), and
that the rule still speaks for the fast draw it stands in for (render/draw.cpp): the device fields a steady draw may differ in are none that
FastDrawLocked asks for its kept answers, its state's first line is the epochs' line, and what ends a steady run without a draw still says so.

    python tools/tests/steady_draw_test.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
GPU = os.path.join(BASE, 'app', 'src', 'renut_engine', 'gpu')
bad = 0


def check(what, ok):
    global bad
    print('%s %s' % ('ok   ' if ok else 'FAIL ', what))
    bad += not ok


def read(*p):
    return open(os.path.join(GPU, *p), encoding='utf-8').read()


def body(t, head):
    """The function that starts with 'head', to its closing brace in the first column."""
    assert t.count(head) == 1, (t.count(head), head)
    i = t.index(head)
    return t[i:t.index('\n}\n', i)]


SRC = r'''
#include <cstdio>
#include "steady_draw_rule.h"
using namespace renut::gpu::steady;
static int bad = 0;
static void Check(const char *what, bool ok) { std::printf("%s %s\n", ok ? "ok   " : "FAIL ", what); bad += !ok; }
int main() {
  constexpr uint32_t geo = 0b0011, unread = 0b0100, words = 0b11000, other = 0b100000;
  Check("no field changed: the same", FieldsOf(0, geo, unread, words) == Fields::kSame);
  Check("the geometry's and unread fields: the same", FieldsOf(geo | unread, geo, unread, words) == Fields::kSame);
  Check("a words' chunk: compared", FieldsOf(geo | 0b1000, geo, unread, words) == Fields::kByWords);
  Check("both words' chunks: compared", FieldsOf(words, geo, unread, words) == Fields::kByWords);
  Check("any other field: not steady, whatever else", FieldsOf(other, geo, unread, words) == Fields::kOther &&
        FieldsOf(other | words | geo, geo, unread, words) == Fields::kOther);
  Check("the next number follows", Follows(7, 8));
  Check("a skipped draw, the same number or an older one does not", !Follows(7, 9) && !Follows(7, 7) && !Follows(7, 6));
  Check("no kept draw: nothing follows, not number 1 either", !Follows(0, 1) && !Follows(0, 0));
  Check("a draw off the chain (0) follows none", !Follows(5, 0));
  struct M { uint64_t m[2]; };
  M t[26] = {};
  for (int r = 0; r < 26; ++r) t[r].m[r >= 13] = uint64_t(1) << (r % 13);
  const uint64_t all[2] = {0x1FFF, 0x1FFF}, none[2] = {};
  bool one = true;
  for (uint32_t r = 0; r < 26; ++r)
    for (uint32_t c = 0; c < 26; ++c)
      one &= ChunksChanged(t[r].m, t[c].m) == (r == c) && ChunksChanged(all, t[c].m) && !ChunksChanged(none, t[c].m);
  Check("a sampled slot's chunk changed, and only then", one);
  return bad != 0;
}
'''


def rule():
    cxx = shutil.which('clang++') or shutil.which('g++')
    if not cxx:
        print('SKIPPED: no C++ compiler on the PATH')
        return
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(src, 'w').write(SRC)
        subprocess.run([cxx, '-std=c++20', '-O2', '-Wall', '-Werror', '-I', os.path.join(GPU, 'render'), src, '-o', exe], check=True)
        check('the rule (above)', subprocess.run([exe]).returncode == 0)


def source():
    t = read('render', 'draw.cpp')
    fast = body(t, 'int FastDrawLocked(const u8 *device_state, const DrawCall &call, const ReplayConstants *replay,')
    steady = body(t, '[[gnu::noinline]] int SteadyDrawLocked(')
    call = steady[steady.index('steady::FieldsOf(chain.fields,'):]
    args = [a.strip() for a in call[call.index('(') + 1:call.index(');')].split(',')]
    named = {n: set(re.findall(r'kField\w+', v)) for n, v in re.findall(r'constexpr u32 (kFields\w+) = ([^;]*);', t)}
    geometry, unread, words = (named[a] for a in args[1:4])
    check('the first question lets by just the fields the second knows', named['kFieldsSteady'] == set(args[1:4]))
    asked = set()
    for m in re.finditer(r'\bfields\s*&\s*~?\s*(\([^()]*\)|kField\w+)', fast):
        asked |= set(re.findall(r'kField\w+', m.group(1)))
    check('the fast draw asks fields at all (%d found)' % len(asked), len(asked) > 8)
    check('no field called unread is asked by the fast draw: %s' % sorted(unread & asked), not unread & asked)
    # The geometry's own fields: asked only by the fetch section (a steady draw has none: fetch_none), the texture slots from 26 on and the
    # exports' reads (neither ever steady).
    allowed = re.findall(r'[^\n]*\bfields\s*&[^\n]*(?:kFieldVertexFetch|kFieldStreams|kFieldIndex)[^\n]*', fast)
    ok = all(any(w in fast[max(0, fast.index(l) - 700):fast.index(l) + len(l) + 200] for w in
                 ('fetch_none', 'export', 'kTextureFetchSlots', 'kGeometryFields')) for l in allowed)
    check('the geometry\'s fields are asked only where a steady draw has nothing (%d places)' % len(allowed), ok and allowed)
    check('geometry fields: %s' % sorted(geometry), geometry == {'kFieldVertexFetch', 'kFieldStreams', 'kFieldIndex', 'kFieldUnread'})
    check('fields told by their words: %s' % sorted(words), words == {'kFieldTargets', 'kFieldFetch', 'kFieldTexWords'})
    # Every epoch stands in both lines, in one order (the static_assert beside the state).
    epochs = re.findall(r'uint64_t (\w+) = \d;', read('render', 'draw_epochs.h'))
    check('eight epochs, each with a place in the state: %s' % epochs,
          len(epochs) == 8 and all('offsetof(DrawEpochs, %s)' % e in t for e in epochs))
    # What changes without a draw and without an epoch.
    # (Port 1801: the tiles by TilesMovedLocked, called whenever a rect or their number is another.)
    check('other tiles end the kept state', re.search(r'if \(g_tiles\.size\(\) == now && \(!now \|\| std::memcmp\(g_tiles\.data\(\), rects, now \* sizeof\(ClearRect\)\) == 0\)\)\s*'
                                                     r'return;\s*g_tiles\.assign\(rects, rects \+ now\);\s*TilesMovedLocked\(\);', t) is not None)
    # (Port 1892: the first two by SteadyPassedLocked, behind which a state's object may still be taken, which asks for both, but no steady draw.)
    ends = [('render/draw.cpp', 'static void TilesMovedLocked() {', 'SteadyPassedLocked();'), ('render/draw.cpp', 'u32 SetReplayPredicationLocked(', 'SteadyPassedLocked();'),
            ('render/draw.cpp', 'void ForgetSpecKeepLocked(', 'SteadyOffLocked();'), ('render/fsr3_scene.cpp', 'void SetLiveLocked(', 'SteadyOffLocked();')]
    for f, head, end in ends:
        check('%s ends a steady run' % re.search(r"(\w+)\((\) \{)?$", head).group(1), end in body(read(*f.split('/')), head))
    check('both ends leave no steady draw behind them', 'g_fast_single.steady_seq = 0, g_fast_single.steady_restate = kRestateAsk;' in t[t.index('void SteadyOffLocked() {'):][:120] and
          body(t, 'void SteadyPassedLocked() {').endswith('\n  f.steady_seq = 0;'))
    s = read('d3d', 'hooks', 'state.cpp')
    check('so does an occlusion query\'s begin or end', re.search(r'g_occlusion_query_open = begin;\s*SteadyOffLocked\(\);', s) is not None and
          len(re.findall(r'g_occlusion_query_open = (?!false)', s)) == 1)
    check('and the partial UI depth', len(re.findall(r'g_uip\.active = true;\s*SteadyOffLocked\(\);', t)) == len(re.findall(r'g_uip\.active = true;', t)) == 1)
    # Port 1604: the thin entry. What it leaves to the other way is just what that way asks before the steady draw.
    entry = body(t, 'bool DrawStateLocked(const u8 *device_state, const DrawCall &call, const ReplayConstants *replay) {')
    # Port 1801: a draw behind the kept one with other fields is asked for its state's object first; not found, the kept state is asked for no
    # more (SteadyFieldsLocked takes it back) before the other way runs.
    inl = read('render', 'state_objects.inl')
    # (Port 1892: or behind a kept one with nothing between the two but what a pass moves. Not found, the state is taken back whatever the fields are.)
    check('a state\'s object is asked for only behind the kept draw, with fields no steady draw has, behind a hook or with another primitive, by its switch, or behind a pass', re.search(
        r'if \(steady::Follows\(f\.steady_seq, g_chain_hint\.seq\) \? \(\(g_chain_hint\.fields & ~kFieldsSteady\) != 0 \|\| \(f\.hooked && StripsKeepStateOn\(\)\) \|\|\s*'
        r'\(call\.primitive != f\.steady_primitive && StatePrimitiveOn\(\)\)\) &&\s*'
        r'Ft\(f\.steady_ft, kFtStateObjects\)\s*'
        r': f\.steady_restate == kRestatePassed && StateTakenUpLocked\(f\)\) \{\s*'
        r'if \(const int drawn = RestateLocked\(device_state, call, replay, made\)\)[^;]*\s*return drawn > 0;\s*if \(SteadyFieldsLocked\(f, g_chain_hint\.fields\)\)[^\n]*\s*'
        r'f\.steady_seq = 0;', entry) is not None and entry.count('RestateLocked(') == 1)
    taken = body(inl, '[[gnu::noinline]] bool StateTakenUpLocked(')
    check('and a state is taken up behind the draw it is of alone', 'if (!f.valid || !steady::Follows(f.seq, g_chain_hint.seq))\n    return false;\n  f.steady_seq = f.seq;' in taken)
    rest = body(t, '[[gnu::noinline]] bool DrawAnyLocked(')
    before = t[t.index('inline bool DrawOneLocked('):]
    before = before[:before.index('SteadyDrawLocked(')]
    asked = set(re.findall(r'\bew & (kEw\w+)', rest[:rest.index('DrawOneLocked(')] + before)) - {'kEwStrips'}
    named = set(re.findall(r'kEw\w+', re.search(r'kEwBeforeSteady = ([^,]*),', t).group(1)))
    check('the switches asked before a steady draw are the ones that keep the entry from it: %s' % sorted(named), asked == named and
          '(ew & (kEwMade | kEwBeforeSteady)) == kEwMade' in entry)
    check('the fields are asked before all else, and a state not made yet is made before it is used', re.search(
        r'if \(steady::Follows\(f\.steady_seq, g_chain_hint\.seq\) && SteadyFieldsLocked\(f, g_chain_hint\.fields\)\)', entry) is not None and
          '(f.steady_headers != kSteadyNotMade || SteadyMakeLocked(f, ew))' in entry and
          '(g_fast_single.steady_headers != kSteadyNotMade || SteadyMakeLocked(g_fast_single, ew))' in t[t.index('inline bool DrawOneLocked('):])
    check('a split or the strips keep it too', '!f.steady_split' in entry and
          re.search(r'steady_split = \(\(ew & kEwStrips\) && g_smaa_strips\.target\) \|\|', t) is not None)
    check('a run is counted before the next draw of any other way, and before the report', rest.index('SteadyRunCount();') < rest.index('EntrySwitches()') and
          'SteadyRunCount();' in body(t, 'void SteadyFoldLocked() {'))
    check('a run\'s first number is set with the state\'s and taken with it', t.count('f.steady_armed = f.steady_seq;') == 1 and
          re.search(r'steady_seq = 0;[^\n]*\n\s*g_fast_single\.steady_armed = 0;', t) is not None and len(re.findall(r'steady_armed = ', t)) == 5 and
          len(re.findall(r'steady_armed = ', inl)) == 1 and inl.index('SteadyRunCount();') < inl.index('f.steady_armed = f.seq;'))
    # What the kept draw left bound is compared whole: nothing else may stand among those bytes, and only a draw that found its own arms it.
    first = t[t.index('struct BoundFirst {'):]
    first = re.findall(r'^  (?:const )?[\w:]+ \*?(\w+) = ', first[:first.index('\n};')], re.M)[:5]
    check('the compared bytes are the binding\'s first five: %s' % first, first == ['generation', 'framebuffer', 'pipeline', 'viewport_serial', 'layout'])
    # Port 1608: the fast draw notes what it alone knows, SteadyMakeLocked asks the rest at the first draw behind it that may be steady.
    make = body(t, '[[gnu::noinline]] bool SteadyMakeLocked(FastState &f, uint64_t ew, bool object) {')
    asks, made = make[:make.index('return false;')], make[make.index('return false;'):]
    check('armed only with this state bound', all(w in asks for w in ('f.steady_bound[0] != g_bound.generation', 'g_bound.generation != s.list_generation',
          'g_bound.framebuffer != f.bound_framebuffer', 'g_bound.pipeline != f.pipeline', '!g_bound.layout', 'g_bound.viewport_serial != f.vp_serial',
          '((f.key_misc >> 8) & 1u)', 'f.hooked', '!f.valid', 'fsr3::g_live', 'g_uip.active', 'g_occlusion_query_open', 'g_cube_half.target_va')) and
          'f.steady_seq = 0;' in asks)
    notes = fast[fast.index('const bool can = '):]
    notes = notes[:notes.index('#endif')]
    check('the fast draw notes what is its own', '(fetch_none || Ft(ft, kFtSteadyFetch)) && !exports_pending && !tex_objects;' in notes and 'f.steady_fetch = !fetch_none && (' in notes and 'f.steady_seq = can ? chain.seq : 0;' in notes and
          'f.steady_bound[0] = g_bound.generation;' in notes and 'f.steady_headers = kSteadyNotMade;' in notes)
    # Every field of the kept state that only a steady draw reads is set by one of the two (or by what a steady draw does itself).
    state = t[t.index('struct FastState {'):]
    own = set(re.findall(r'\b(steady_\w+)(?:\[\d\])? = ', state[:state.index('\n};')])) - {'steady_none', 'steady_others', 'steady_packets', 'steady_chunks',
                                                                                        'steady_chunk_mask', 'steady_seq'}
    done = set(re.findall(r'f\.(steady_\w+)(?:\[0\])? = |&?f\.(steady_bound), &g_bound', notes + made))
    done = {a or b for a, b in done}
    check('and between the two all of it is set (missing: %s)' % sorted(own - done), own <= done)
    # The index buffer's one word.
    bind = body(t, '[[gnu::always_inline]] inline void SetIndexBuffer(')
    check('any other index bind takes the chunk\'s word back', 'g_bound.index_chunk = 0;' in bind and bind.index('g_bound.index = view;') < bind.index('index_chunk = 0;') and
          len(re.findall(r'g_bound\.index_chunk = ', t)) == 2 and len(re.findall(r'g_bound\.index = ', t)) == 1)
    # Port 1606: other textures alone. All else is asked before the fill and again behind it; the fill is the fast draw's own.
    refill = body(t, '[[gnu::noinline]] bool SteadyRetextureLocked(')
    fill = 'RefillTexturesLocked<true>('
    check('a refill comes behind every test, and every test again behind it', steady.count('SteadyRetextureLocked(') == 1 and
          steady.index('Line64Differs(') < steady.index('PipelineAlphaFuncTested(') < steady.index('SteadyRetextureLocked(') and
          re.search(r'SteadyRetextureLocked\([^;]*\)\)\)[^;]*\s*goto again;\s*why = kStWords;', steady) is not None and
          steady.index('bool filled = !refill;\n') < steady.index('\nagain:\n') < steady.index('g_bound.generation != s.list_generation'))
    # Port 1801: a draw from its state's object goes through the same tests, twice; its slots and words are settled where a refill's are, and
    # only then is anything bound, before the constants.
    check('a restated draw is settled in the refill\'s place, whatever its textures', re.search(
        r'\(restate \? RestateSettleLocked\(f, \*restate->keep, device_state, fw, same_bytes, refill, false, fetch\)\s*: SteadyRetextureLocked\(', steady) is not None and
          re.search(r'if \(restate\)[^{]*\{[^}]*filled = false;', steady) is not None)
    # tt_steady_fetch: what is read by address is asked for in the refill's place, before the spec answers' words are compared and the block goes out;
    # a draw refused with another shader's answers in place keeps no fetch data.
    settle = body(inl, '[[gnu::noinline]] bool RestateSettleLocked(')
    for name, text in (('refill', refill), ('settling', settle)):
        check('the %s asks for the fetch data behind the textures and before the words are compared' % name, text.count('SteadyFetchLocked(') == 1 and
              text.index('RefillTexturesLocked<true>(') < text.index('SteadyFetchLocked(') < text.index('g_spec_lines_seen') < text.index('PushSharedDirty('))
    again = body(inl, '[[gnu::noinline]] int RestateLocked(')
    check('a refused draw of another shader keeps no fetch data', re.search(
        r'if \(restate\.other_fetches\)\s*f\.fetch_kept = false;', again[again.index('if (!drawn)'):again.index('return StateRefuse(kSrDrawn);')]) is not None)
    check('one behind a pass is made good before the tests, not between them', steady.count('RestateBehindPassLocked(') == 1 and
          steady.index('RestateBehindPassLocked(') < steady.index('\nagain:\n') and 'if (restate->behind_pass) [[unlikely]] {' in steady)
    check('and binds behind the last test', steady.count('RestateBindsLocked(') == 1 and
          steady.index('goto again;') < steady.index('return NotSteady(why);') < steady.index('RestateBindsLocked(') < steady.index('SteadyStages('))
    check('a stage with another shader than the draw before\'s has its constants pushed (stages(), below)', re.search(
        r'others = restate->stages;\s*\}\s*u32 stages = SteadyStages\(f, replay, others, by_groups\);', steady) is not None)
    check('nothing is recorded before the last of them', all(steady.index('goto again;') < steady.index(w) for w in
          ('SteadyStages(', 'PushDrawFloats(', 'BindMeshStreams(', 'EmitFastDraw(')))
    check('the run before is counted with its own textures, then the slots are filled as the fast draw fills them',
          refill.index('SteadyRunCount();') < refill.index(fill) and fast.count('RefillTexturesLocked<kUsual>(') == 1)
    check('its header list is made anew, a layout that moved is the fast draw\'s', refill.index(fill) < refill.index('f.steady_headers = kSteadyNotListed;') and
          re.search(r'if \(!f\.steady_seq \|\| f\.bind_layout_epoch != g_layout_epoch\)[^;]*return f\.steady_seq && SteadyRebindsOn\(\) \? false : WordsRefused\(kWwFill, nullptr, sc\);', refill) is not None)
    # tt_steady_rebinds: once a draw, never under the verify, and every test again behind it; what is bound again goes the way behind a pass.
    rebind = body(inl, '[[gnu::cold, gnu::noinline]] bool SteadyRebindLocked(')
    check('what a draw\'s own fill or geometry unbound is made good once and all asked again', steady.count('SteadyRebindLocked(') == 1 and re.search(
        r'if \(\(why == kStBound \|\| why == kStWords\) && !rebound && !Fw\(fw, kFwVerify\) && SteadyRebindsOn\(\)\) \{\s*rebound = true;', steady) is not None and
          re.search(r'filled = true;\s*why = kStWhyCount;\s*goto again;', steady[steady.index('SteadyRebindLocked('):]) is not None)
    check('in a list that goes on, by the way behind a pass, then the steady draw\'s own binds', rebind.index('!s.list_open || g_bound.generation != s.list_generation') <
          rebind.index('SetBaseVertex(') < rebind.index('RestateBehindPassLocked(') < rebind.index('f.surface_epoch = 0;') < rebind.index('RestateBindsLocked('))
    check('the pipeline stands by its spec words, asked before the block goes out', re.search(
        r'lines = g_spec_lines_seen \| \(g_sc_dirty & ~g_sc_spec_exempt\);\s*if \(lines & kSpecLines\) \{\s*const SpecKeep \*const keep = static_cast<const SpecKeep \*>\(f\.spec_held_keep\);\s*'
        r'if \(!keep \|\| SpecInputsCompare\(\*keep, sc, lines\) != kSpecSame\)\s*return WordsRefused\(kWwWords, keep, sc\);', refill) is not None and
          refill.index('return WordsRefused(kWwWords, keep, sc);\n    ++g_steady_counts.spec_words;') < refill.index('PushSharedDirty();'))
    check('a state of a slot no kept answer has is not steady', re.search(r'if \(!f\.textures_valid\)[^;]*\n\s*f\.steady_seq = 0;', steady) is not None)
    # What else the fast draw does for other textures: a new place must be looked at (does a refilled steady draw need it?).
    uses = [l.strip() for l in fast.split('\n') if re.search(r'\btextures_inputs\b', l.split('//')[0])]
    known = ('const bool textures_inputs = ', 'const bool check_textures = exports_pending', 'if ((!kUsual && textures_inputs)', '} else if (textures_inputs && r <',
             'if (!textures_inputs && !tex_objects && Fw(fw, kFwKeptHeaders))', 'const bool skip_textures = ', '} else if (textures_inputs) [[likely]] {',
             'const bool moved[kSwCount] = ')
    check('the fast draw asks nothing more of a draw with other textures (%d places)' % len(uses), all(u.startswith(known) for u in uses) and len(uses) >= 8)
    after = fast[fast.index('// The bools and the alpha test'):]
    # (f.fx: only in the alpha test's proof, which a refilled steady draw asks again: port 1547)
    check('nor of the bindings\' effects behind them', not re.search(r'\bfx_float|\bfx_words', after) and
          len(re.findall(r'\bf\.fx\b', after)) == len(re.findall(r'geometry\.zero_stride_mask, f\.fx, sc, targets\.depth\}\)', after)))
    check('and that proof is asked again for other textures', re.search(
        r'if \(f\.steady_ps && f\.alpha_test_func != 7\)\s*f\.steady_alpha = true;', refill) is not None and
          refill.index('f.steady_alpha = true;') < refill.index('return true;') and
          re.search(r'SteadyRetextureLocked\([^;]*\)\)\) \[\[likely\]\]\s*goto again;', steady) is not None)
    # ... and asks with its own textures alone, once: the words that say whether the draws behind it ask are that answer's.
    check('that proof is asked behind the fill, and its word kept', re.search(
        r'f\.steady_alpha && filled &&[^\n]*\n\s*PipelineAlphaFuncTested\(', steady) is not None and re.search(
        r'if \(\(refill \|\| restate\) && f\.steady_alpha && why == kStWhyCount && filled\)\s*f\.steady_alpha = [^;]*alpha_source >= kAlphaConstant \|\| '
        r'g_alpha_proof_moves;', steady) is not None and steady.index('goto again;') < steady.index('|| g_alpha_proof_moves;'))
    check('and no draw is steady with exports waiting', '!exports_pending' in notes[:notes.index(';')])
    # A draw of any other way ends it before it changes anything.
    one = t[t.index('inline bool DrawOneLocked('):]
    one = one[:one.index('\n}\n')]
    check('the state is taken back before the fast and the full way', one.index('g_fast_single.steady_seq = 0;') < one.index('FastDrawLocked<true>(device_state'))


# Port 1802: which stages' constants are pushed, and what asking leaves behind, against the form of before for every combination of what is read.
STAGES = r'''
#include <cstdint>
#include <cstdio>
#include <cstring>
using u32 = uint32_t;
struct ConstantUpload { uint64_t replay, pending; int model; };
struct ReplayConstants { uint64_t *vs_dirty, *ps_dirty; uint64_t replay; };
struct FastState { const void *steady_ps; uint64_t steady_vs_groups, steady_ps_groups; };
struct { uint64_t skipped_pushes; } g_steady_counts;
struct { ConstantUpload pushed_vs, pushed_ps; } g_bound;
@SOURCE@
bool NoneBefore(const ReplayConstants *replay, bool pixel, uint64_t groups, ConstantUpload &last, bool by_groups) {
  if (replay && replay->replay && last.replay == replay->replay && last.model == 1 && by_groups) {
    if (uint64_t *const dirty = pixel ? replay->ps_dirty : replay->vs_dirty) {
      const uint64_t pending = last.pending | *dirty;
      if ((pending & groups) == 0) {
        last.pending = pending;
        *dirty = 0;
        ++g_steady_counts.skipped_pushes;
        return true;
      }
    }
  }
  return false;
}
u32 Before(const FastState &f, const ReplayConstants *replay, u32 others, bool by_groups) {
  u32 stages = !(others & 1u) && NoneBefore(replay, false, f.steady_vs_groups, g_bound.pushed_vs, by_groups) ? 0u : 1u;
  if (f.steady_ps && ((others & 2u) || !NoneBefore(replay, true, f.steady_ps_groups, g_bound.pushed_ps, by_groups)))
    stages |= 2u;
  return stages;
}
struct End { u32 stages; uint64_t dirty[2]; uint64_t skipped; ConstantUpload vs, ps; };
int main() {
  long cases = 0, wrong = 0, seen[4] = {};
  // A stage: the last upload's replay (none, this one, another), its model, pending and dirty groups (none, one read, one not read), whether
  // there is a dirty word; and the draw's replay (none, number 0, this one), by_groups, others, a pixel shader.
  for (u32 v = 0; v < 108; ++v)
    for (u32 p = 0; p < 108; ++p)
      for (u32 d = 0; d < 3 * 2 * 4 * 2; ++d) {
        End end[2];
        for (int form = 0; form < 2; ++form) {
          std::memset(&end[form], 0, sizeof(End));
          uint64_t dirty[2];
          const uint64_t group[3] = {0, 1, 2};
          const auto stage = [&](u32 x, ConstantUpload &last, uint64_t &word) {
            std::memset(&last, 0, sizeof(last));
            last.replay = x % 3 == 0 ? 0 : x % 3 == 1 ? 7 : 8;
            last.model = int(x / 3 % 2);
            last.pending = group[x / 6 % 3];
            word = group[x / 18 % 3];
            return x / 54 % 2 ? &word : nullptr;
          };
          ReplayConstants r{};
          r.vs_dirty = stage(v, g_bound.pushed_vs, dirty[0]);
          r.ps_dirty = stage(p, g_bound.pushed_ps, dirty[1]);
          r.replay = d % 3 == 2 ? 7 : 0;
          const ReplayConstants *const replay = d % 3 ? &r : nullptr;
          const FastState f{d / 24 % 2 ? &r : nullptr, 1, 1};
          g_steady_counts.skipped_pushes = 0;
          End &e = end[form];
          e.stages = form ? SteadyStages(f, replay, d / 6 % 4, d / 3 % 2 != 0) : Before(f, replay, d / 6 % 4, d / 3 % 2 != 0);
          e.dirty[0] = dirty[0], e.dirty[1] = dirty[1], e.skipped = g_steady_counts.skipped_pushes;
          std::memcpy(&e.vs, &g_bound.pushed_vs, sizeof(e.vs));
          std::memcpy(&e.ps, &g_bound.pushed_ps, sizeof(e.ps));
        }
        ++cases;
        ++seen[end[0].stages];
        wrong += std::memcmp(&end[0], &end[1], sizeof(End)) != 0;
      }
  std::printf("%ld cases: %ld differ; stages none %ld, vertex %ld, pixel %ld, both %ld\n", cases, wrong, seen[0], seen[1], seen[2], seen[3]);
  return wrong || !seen[0] || !seen[1] || !seen[2] || !seen[3];
}
'''


def stages():
    t = read('render', 'draw.cpp')
    at = t.index('[[gnu::always_inline]] inline bool SteadyConstantsNone(')
    end = t.index('\n}\n', t.index('inline u32 SteadyStages(', at)) + 3
    cxx = shutil.which('clang++') or shutil.which('g++')
    if not cxx:
        print('SKIPPED: no C++ compiler on the PATH')
        return
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 's.cpp'), os.path.join(d, 's.exe')
        with open(src, 'w', encoding='utf-8') as f:
            f.write(STAGES.replace('@SOURCE@', t[at:end]))
        subprocess.run([cxx, '-std=c++20', '-O2', '-Wall', '-Werror', src, '-o', exe], check=True)
        check('the stages to push are those of the form before (above)', subprocess.run([exe]).returncode == 0)


rule()
stages()
source()
sys.exit(1 if bad else 0)
