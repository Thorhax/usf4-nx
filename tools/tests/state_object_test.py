"""Port 1801: state objects (render/state_object.h, render/state_objects.inl).
1. The rule, compiled from the source and run on random work against plain models: a name holds exactly the words it is to hold; two names are
   the same when every byte is; a name's place is found until another takes it, never the one that is to stay; a name is made at the second
   time in vain; a scene in which names are not found is left alone for a while; and the tiles: the number a name holds is the rect's that
   PredicatedTile would cut the draw to, the same number is the same rect, and when the numbers begin again it is told.
2. What the source must keep: every field of FastState is put in place with an object, or stands on the list below with the reason why it is
   the draw before's; every word of the device that the kept answers are made from is in the name, or read again at each such draw."""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu/'
RENDER = GPU + 'render/'

PROGRAM = r'''
#include <algorithm>
#include <cstdio>
#include <random>
#include <vector>
#include "state_object.h"
using namespace renut::gpu::state_object;
static std::mt19937_64 rng(1801);
#define CHECK(x) do { if (!(x)) { std::printf("line %d: %s\n", __LINE__, #x); return 1; } } while (0)

constexpr NameAt kAt = {512, 128, 144, 160, 300, 400, 404, 340, 16};
static int Names() {
  std::vector<uint8_t> device(1024);
  // The bytes of the device that a name holds.
  std::vector<bool> held(1024, false);
  const struct { uint32_t at, size; } parts[] = {{kAt.control, 48}, {kAt.window, 12}, {kAt.color_mask, 4}, {kAt.values, 36}, {kAt.word_29c0, 4},
                                                 {kAt.vs, 4}, {kAt.ps, 4}, {kAt.declaration, 4}, {kAt.bools, 32}};
  uint32_t bytes = 0;
  for (const auto &p : parts)
    for (uint32_t i = 0; i < p.size; ++i) { CHECK(!held[p.at + i]); held[p.at + i] = true; ++bytes; }
  CHECK(bytes == sizeof(StateName) - 12);
  for (auto &b : device) b = uint8_t(rng());
  StateName a, b;
  std::memset(&a, 0xCD, sizeof(a)), std::memset(&b, 0x11, sizeof(b));
  ReadName<kAt>(device.data(), 4, 7, 9, a);
  ReadName<kAt>(device.data(), 4, 7, 9, b);
  CHECK(!std::memcmp(&a, &b, sizeof(a)) && SameName(a, b) && MarkOf(a) == MarkOf(b));  // (every byte written)
  for (uint32_t i = 0; i < 1024; ++i) {
    for (int bit = 0; bit < 8; ++bit) {
      device[i] ^= 1u << bit;
      ReadName<kAt>(device.data(), 4, 7, 9, b);
      CHECK(SameName(a, b) == !held[i] && SameName(b, a) == !held[i]);
      CHECK((std::memcmp(&a, &b, sizeof(a)) == 0) == !held[i]);
      if (held[i]) CHECK(MarkOf(a) != MarkOf(b));  // (one bit always moves a CRC)
      device[i] ^= 1u << bit;
    }
  }
  for (int k = 0; k < 3; ++k) {
    ReadName<kAt>(device.data(), 4u + (k == 0), 7u + (k == 1), 9u + (k == 2), b);
    CHECK(!SameName(a, b) && MarkOf(a) != MarkOf(b));
  }
  for (int n = 0; n < 200000; ++n) {
    for (auto *p = reinterpret_cast<uint8_t *>(&a); p != reinterpret_cast<uint8_t *>(&a + 1); ++p) *p = uint8_t(rng());
    CHECK(MarkOf(a) != 0);
  }
  return 0;
}

template <uint32_t kBits> static int PlacesOf(uint32_t names, int rounds) {
  using P = Places<kBits>;
  static P p;
  p = P();  // (another run of the same size was here)
  struct Entry { uint64_t name = 0; };
  std::vector<Entry> objects(P::kPlaces);
  const auto mark = [&](uint64_t name) { uint32_t m = renut::gpu::draw_hash::Step(0x9E3779B9u, name % (names / 2 + 1)); return m ? m : 1u; };  // (two names a mark)
  uint32_t current = P::kNone;
  std::vector<std::vector<uint32_t>> seen(P::kSeen);  // (the last four asked for in vain, in each place)
  uint64_t found = 0, made = 0;
  for (int n = 0; n < rounds; ++n) {
    const uint64_t name = 1 + rng() % names;
    const uint32_t m = mark(name);
    uint32_t at = p.Find(m), steps = 0;
    for (; at != P::kNone; at = p.Find(m, at % P::kWays + 1)) {
      CHECK(at < P::kPlaces && p.mark[at / P::kWays][at % P::kWays] == m && ++steps <= P::kWays);
      if (objects[at].name == name) break;
    }
    // The model: every place, whole.
    uint32_t model = P::kNone;
    for (uint32_t k = 0; k < P::kPlaces; ++k)
      if (objects[k].name == name) { CHECK(model == P::kNone); model = k; }
    CHECK(at == model);
    if (at != P::kNone) { ++found, current = at; continue; }
    const bool again = p.Again(m);
    auto &was = seen[m % P::kSeen];
    CHECK(again == (std::find(was.begin(), was.end(), m) != was.end()));
    if (!again) { was.push_back(m); if (was.size() > P::kWays) was.erase(was.begin()); }
    if (!again) { current = P::kNone; continue; }
    uint32_t empty = 0;
    for (uint32_t w = 0; w < P::kWays; ++w) empty += !p.mark[P::SetOf(m)][w];
    const uint64_t kept = current != P::kNone ? objects[current].name : 0;
    const uint32_t to = p.Take(m, current);
    CHECK(to < P::kPlaces && to / P::kWays == P::SetOf(m) && p.mark[to / P::kWays][to % P::kWays] == m);
    CHECK(to != current && (current == P::kNone || objects[current].name == kept));
    if (empty) CHECK(objects[to].name == 0);  // (an empty place first)
    objects[to].name = name, ++made, current = to;
  }
  std::printf("%u names in %u places: %.1f %% found, %llu made\n", names, P::kPlaces, 100.0 * double(found) / rounds, (unsigned long long)made);
  return names <= P::kPlaces / 4 && found * 10 < uint64_t(rounds) * 9;
}

static int PaysRounds() {
  for (const uint32_t percent : {0u, 20u, 24u, 26u, 60u, 100u}) {
    Pays p;
    Pays::Counts all;
    uint64_t asked = 0, found = 0, next = 0;
    constexpr uint32_t kDraws = 400000;
    for (uint32_t n = 0; n < kDraws; ++n) {
      if (!p.Ask() && !p.Round(all)) continue;
      ++asked;
      if (n % 100 < percent) { ++found, ++p.found; if (n & 1) ++next, ++p.by_next; }
      CHECK(p.asked <= Pays::kAsks && p.found <= p.asked && p.by_next <= p.found);
      if (n % 60000 == 59999) p.Fold(all);
    }
    p.Fold(all);
    CHECK(all.found == found && all.by_next == next);
    if (percent >= 30) CHECK(asked == kDraws);             // it pays: every draw asks
    if (percent <= 20) CHECK(asked < kDraws / 10);         // it does not: one in ~17
  }
  return 0;
}

static int Tiles() {
  TileHead head;
  static RectNumbers numbers;
  std::vector<TileRect> named(64, {-1, -1, -1, -1});          // the rect each number was last given for
  uint64_t cut = 0, begun = 0;
  for (int n = 0; n < 60000; ++n) {
    TileRect rects[24];
    const uint32_t count = uint32_t(rng() % 10 == 0 ? rng() % 24 : rng() % 5), kinds = n % 3000 < 2000 ? 5 : 40;
    for (uint32_t i = 0; i < count; ++i)
      rects[i] = {int32_t(rng() % kinds) * 32, 0, int32_t(rng() % 3) * 64 + 640, 720};
    if (NameTiles(rects, count, head, numbers)) {
      ++begun;
      for (auto &r : named) r = {-1, -1, -1, -1};  // (the names of before are another world's)
    }
    CHECK(head.count == count && numbers.count <= RectNumbers::kMost);
    for (uint32_t i = 0; i < std::min(count, 16u); ++i) {
      const uint32_t number = head.rect[i];
      CHECK(number != 0 && number <= RectNumbers::kMost && numbers.rect[number - 1] == rects[i]);
      if (named[number].x1 < 0) named[number] = rects[i];
      CHECK(named[number] == rects[i]);    // never one number for two rects of one world
      for (uint32_t k = 0; k < i; ++k) CHECK((head.rect[k] == number) == (rects[k] == rects[i]));
    }
    for (int k = 0; k < 20; ++k) {
      const uint32_t word = rng() % 3 == 0 ? 0 : uint32_t(rng()) & uint32_t(rng()) & (rng() % 2 ? uint32_t(rng()) & 0xFF : ~0u);
      head.predication = rng() % 3 ? ~0u : uint32_t(rng());
      // As it was before port 1427: tile by tile.
      const uint32_t mask = (word ? word : ~0u) & head.predication;
      int only = -1, hits = 0;
      for (uint32_t i = 0; i < std::min(count, 16u); ++i)
        if ((mask >> (2 * i)) & 3u) only = int(i), ++hits;
      const uint32_t number = TileNumber(word, head);
      if (count >= 2 && hits == 1) { ++cut; CHECK(number != 0 && numbers.rect[number - 1] == rects[only]); }
      else CHECK(number == 0);
      CHECK((TargetsWord(kTargetsMost, number) & kTargetsMost) == kTargetsMost && TargetsWord(5, number) >> kTargetsBits == number);
    }
  }
  CHECK(cut > 100000 && begun > 50);
  return 0;
}
// Two states with one place for both among those asked for in vain, met in turn every frame: both are made.
static int AgainInTurn() {
  static Places<7> p;
  const uint32_t a = 5, b = 5 + 7 * Places<7>::kSeen, c = 5 + 9 * Places<7>::kSeen;
  CHECK(!p.Again(a) && !p.Again(b) && !p.Again(c) && p.Again(a) && p.Again(b) && p.Again(c));
  return 0;
}

int main() {
  static_assert(Places<7>::kPlaces == 512);
  if (Names() || PaysRounds() || Tiles() || AgainInTurn()) return 1;
  return PlacesOf<7>(120, 300000) || PlacesOf<7>(4000, 300000) || PlacesOf<2>(3, 100000) || PlacesOf<2>(200, 200000);
}
'''

# The fields of FastState that an object does not put in place, and why they may stay the draw before's.
STAYS = {
    'surface_epoch framebuffer_epoch handed_none_gen': 'of the targets, which are the draw before\'s; compared with the epochs (SteadyDrawLocked)',
    'texture_epoch depth_epoch layout_epoch texture_frame': 'of the last fill; compared with the epochs, or the fill\'s (RestateTexturesLocked)',
    'spec_held_dims': 'the epoch of the slots\' sizes, compared with the epochs; the object\'s answers are of the same (SpecKeep::dims_epoch)',
    'steady_seq seq clip_kept_seq sasrt_write_seq': 'the chain\'s numbers: SteadyDrawLocked\'s end',
    'steady_ft': 'the switches: the names\' world',
    'steady_bound': 'what is bound: compared, then RestateBindsLocked\'s',
    'steady_vertex': 'the geometry\'s: SteadyDrawLocked',
    'steady_split steady_timed steady_restate': 'asked once behind a draw of FastDrawLocked\'s (StateAskLocked), and behind a pass (port 1892)',
    'targets targets_name bound_framebuffer target_words target_words_valid bind_layout_epoch rs_sig rs_sig_valid': 'of the targets, the draw before\'s',
    'profile_label': 'the targets\' label (with the shaders\' breakdown on, no draw takes an object: kFtUsualOff)',
    'vp_count': 'the count of the last SetViewport, compared (RestateBindsLocked)',
    'steady_none steady_others steady_packets pipeline_lookups': 'counts',
    'fx_float_sampled fx_words_viewed tex_bytes_mask tex_3d_mask tex_cube_mask tex_bytes_valid textures_valid texture_mask texture_bind_gen tex_fetch_bytes tex_word_bytes '
    'texture_va texture_header texture_obj fx': 'of the last fill (RestateTexturesLocked, RefillTexturesLocked)',
    'steady_up': 'whether the draw before had vertices of its own: SteadyMakeLocked\'s alone, behind a draw of FastDrawLocked\'s',
    'valid': 'the state is one',
    'viewport_tiles viewport_predication': 'the tiles and the replay\'s predication: moved, they end the kept state (SetTilesLocked, '
                                           'SetReplayPredicationLocked), and StateAskLocked asks whether the kept draw had these; a draw '
                                           'behind such a pass has them set (RestateLocked, port 1892)',
    'prebuild_epoch': 'only compared: another one makes the next fast draw ask for its pipeline again',
    'export_generation': 'none of the export answers stands (export_*_ok)',
    'profile_label_shaders': 'unused',
    'rs rs_masked_bools rs_bool_spec': 'not valid (rs_valid): read again by the next draw that asks',
    'fetch_kept fetch_kept_mask fetch_kept_chunk fetch_kept_flush fetch_kept_resets fetch_kept_list fetch_kept_export fetch_kept_pool '
    'fetch_kept_words fetch_kept_data':
        'what the last draw that reads by address bound: a draw of an object that reads so asks FetchSectionLocked, one refused drops it '
        '(RestateLocked, tt_steady_fetch)',
    'key': 'a key made outside the table: no object has one',
}
# The device's words the kept answers are made from: in the name ...
NAMED = {'ControlPacket': 'DepthControl BlendControl0 ColorControl HiControl ClipControl ModeControl VteControl Unused EdramModeControl '
                          'BlendControl1 BlendControl2 BlendControl3'.split(),
         'ValuesPacket': 'ColorMask StencilRefMaskBF StencilRefMask AlphaRef VportXScale VportXOffset VportYScale VportYOffset VportZScale '
                         'VportZOffset'.split(),
         'WindowPacket': None}
# ... or read where they are used, at every such draw (SetDrawDepthBias, DrawBlendConstant, SetSampleMaskLocked, TargetHeadersMovedLocked).
LIVE = {'ValuesPacket': 'BlendRed BlendGreen BlendBlue BlendAlpha'.split(), 'DestinationPacket': None, 'PointPacket': None}


def body(text, start):
    """The function (or struct) whose head begins with 'start'."""
    a = text.index(start)
    return text[a:text.index('\n}', a) + 2]


def source_checks():
    src = open(RENDER + 'draw.cpp', encoding='utf-8').read()
    inl = open(RENDER + 'state_objects.inl', encoding='utf-8').read()
    bad = []
    # FastState's fields.
    state = re.sub(r'//[^\n]*', '', body(src, 'struct FastState {'))
    fields = []
    for line in state[state.index('{') + 1:].split(';'):
        line = re.sub(r'=[^,;]*(\{[^}]*\})?', '', re.sub(r'\{[^}]*\}', '', line)).strip().strip('}').strip()
        if not line:
            continue
        for i, part in enumerate(line.split(',')):
            fields.append(re.sub(r'\[.*', '', part.strip()).split()[-1].lstrip('*'))
    if len(fields) < 100 or 'steady_seq' not in fields or 'fx' not in fields:
        bad.append('FastState was not read: %d fields' % len(fields))
    placed = set(re.findall(r'\bf\.(\w+)(?:\[\d\])?(?= (?:= f\.\w+(?:\[\d\])? )*= )', ' '.join(body(inl, h) for h in (
        '[[gnu::always_inline]] inline void StateObjectTake(', '[[gnu::noinline]] bool RestateSettleLocked('))))
    placed |= set(re.findall(r'\bf\.(\w+)(?:\[\d\])? =(?!=)', body(inl, '[[gnu::always_inline]] inline void StateObjectTake(')))
    placed |= set(re.findall(r'\bf\.(\w+)(?:\[\d\])? =(?!=)', body(inl, '[[gnu::noinline]] bool RestateSettleLocked(')))
    stays = {f for names in STAYS for f in names.split()}
    for f in fields:
        if f not in placed and f not in stays:
            bad.append('FastState::%s: neither put in place with an object nor on the list of what stays' % f)
    for f in stays - set(fields):
        bad.append('the list of what stays names %s, which FastState has not' % f)
    # What is put in place comes from the object that StateObjectNoteLocked made: each of its fields is set there.
    obj = re.sub(r'//[^\n]*', '', body(inl, 'struct alignas(64) StateObject {'))
    note = body(inl, '[[gnu::noinline]] void StateObjectNoteLocked(')
    obj = re.sub(r' : \d+', '', obj)  # (a bit-field's width)
    names = re.findall(r'(\w+)(?:\[\d\])?(?: = [^,;]+)?(?=[,;])', re.sub(r'\{[^}]*\}', '', obj[obj.index('{') + 1:]))
    for n in {x for x in names if not x.isdigit()} - {'next', 'nullptr', 'false', 'true', '0', '7', '0f'}:
        if not re.search(r'\bo\.%s(\[\d\])? = ' % n, note):
            bad.append('StateObject::%s is not set where an object is made' % n)
    # The device's words.
    for head in ('inline void FastRenderState(const d3d::Device &dev', 'const ViewportState &ComputeViewport(', 'bool DrawsWithoutPixelShader(',
                 'bool SasrtInertDrawLocked(', 'bool SasrtCullBothLocked(', 'void SetDrawDepthBias(', 'DrawBlendConstant(',
                 '[[gnu::noinline]] int FastDrawLocked('):
        at = src.find('\n' + head) if src.find('\n' + head) >= 0 else src.find(head)
        if at < 0:
            bad.append('%s: not found' % head)
            continue
        text = re.sub(r'//[^\n]*', '', src[at:src.index('\n}', at)])
        for packet, word in re.findall(r'm_(\w+Packet)\.(\w+)', text) + re.findall(r'\b(ControlPacket) &\w+|\bcp\.(\w+)', text):
            packet, word = (packet, word) if packet else ('ControlPacket', word)
            if not word:
                continue
            ok = any(packet in t and (t[packet] is None or word in t[packet]) for t in (NAMED, LIVE))
            if not ok:
                bad.append('%s reads m_%s.%s: neither in the name nor read at every such draw' % (head, packet, word))
    # (Port 1930: the clip plane's four numbers are no words of the name: each draw of an object sets its own.)
    if 'SetUserClipPlane(sc, dev, ' not in body(inl, '[[gnu::always_inline]] inline void StateObjectTake('):
        bad.append('an object\'s draw does not set its clip plane')
    # The order of the tests: nothing is put in place before the last refusal, and a refusal behind it fills the textures again.
    restate = body(inl, '[[gnu::noinline]] int RestateLocked(')
    take = restate.index('StateObjectTake(f')
    if 'return StateRefuse(' in restate[take:restate.index('SteadyDrawLocked(', take)]:
        bad.append('RestateLocked refuses between putting the answers in place and the draw')
    if 'f.textures_valid = false;' not in restate[restate.index('if (!drawn)'):]:
        bad.append('RestateLocked: a draw found not steady keeps the draw before\'s textures')
    if not re.search(r'if \(o && state_object::SameName\(o->name, n\)\)', restate) or restate.count('state_object::SameName(') != 2:
        bad.append('RestateLocked takes an object whose name it did not compare')
    # Port 1881: the lines asked for ahead are hints and no more: nothing of what is expected is read but where it lies, and only with its key.
    hints = [body(inl, '[[gnu::always_inline]] inline void AskStateObject('), body(inl, '[[gnu::always_inline]] inline void AskStateParts(')]
    left = [re.sub(r'//[^\n]*', '', h[h.index('{') + 1:h.rindex('}')]) for h in hints]
    left = [re.sub(r'__builtin_prefetch\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\);|ask\(o->\w+, (?:0|offsetof\(\w+, \w+\))\);|'
                   r'const char \*const p = reinterpret_cast<const char \*>\(o\);|for \(u32 at = 0; at < kStateObjectAsked; at \+= 64\)|'
                   r'const auto ask = \[\]\(const void \*of, size_t at\) __attribute__\(\(always_inline\)\) \{|\};|\s', '', h) for h in left]
    if any(left):
        bad.append('a hint does something else: %s' % left)
    if len(re.findall(r'if \(Ft\(ft, kFtStateAhead\)\)[^\n]*\n\s*AskStateParts\(o\);', restate)) != 1 or restate.count('AskStateParts(') != 1 or \
            len(re.findall(r'if \(o->next && Ft\(ft, kFtStateAhead\)\)[^\n]*\n\s*AskStateObject\(o->next\);', restate)) != 1:
        bad.append('the next object is asked for without its key, or without one')
    # Every way the names' world moves by: a record or host shader gone, the switches, an A/B half.
    ask = body(inl, '[[gnu::always_inline]] inline StateSpecial StateSpecialLocked(') + body(inl, '[[gnu::noinline]] bool StateAskLocked(')
    if not re.search(r'k\.fw != fw \|\| k\.ft != f\.steady_ft \|\| k\.ab != ab', ask) or 'h.epoch_seen != h.packet_epoch' not in restate:
        bad.append('the names\' world does not move with the switches, the A/B half or g_packet_epoch')
    for test in ('f.viewport_tiles != g_tiles.size()', 'f.viewport_predication != g_replay_predication', 'g_draw_sc_clip_plane', 'g_fetch_3d_mask | g_draw_cube_mask', 'AnyLeft()', 'g_occlusion_query_open',
                 'fsr3::g_live', 'g_uip.active', 'g_cube_half.target_va', 'g_early_depth_listed >= 0', 'f.bind_layout_epoch != g_layout_epoch'):
        if test not in ask:
            bad.append('StateAskLocked does not ask %s' % test)
    # Second part: every field is a steady draw's or the name's (a whole copy's draw marks them all), the tile's rect is in the name, and what
    # reads the tiles is the viewport alone.
    if '(kFieldsNamed | kFieldsSteady) == kFieldsAll' not in inl or not re.search(r'(?s)kFieldsNamed =[^;]*\bkFieldPredication;', inl) or \
            re.search(r'fields & ~', restate) or 'state_object::TargetsWord(f.targets_name, state_object::TileNumber(' not in restate:
        bad.append('a field or the tile is not in the name')
    if src.count('PredicatedTile(device, ') != 4:  # (ComputeViewportKey, ComputeViewportSlow, two diagnostics of tile twins)
        bad.append('another reader of the tiles than the viewport')
    if src.count('f.steady_restate = kRestateAsk;') != 2 or len(re.findall(
            r'f\.steady_headers = kSteadyNotMade;\r?\n +f\.steady_restate = kRestateAsk;', src)) != 2:  # (and behind a composite's own, port 1892)
        bad.append('FastDrawLocked does not have StateAskLocked asked again behind its draw')
    if '++g_state_head.pipelines_made;' not in body(src, '[[gnu::noinline]] void FastPipelineMake('):
        bad.append('FastPipelineMake does not count what it made')
    # The entries' generation moves with the names' world alone: an object looks at its entry only when an entry was made since.
    raised = [m.start() for m in re.finditer(r'g_fast_pipeline_generation (?:\+=|=(?!=)) |\+\+g_fast_pipeline_generation|g_fast_pipeline_generation\+\+', src)]
    raised = [at for at in raised if 'uint64_t g_fast_pipeline_generation' not in src[at - 12:at + 30]]
    if len(raised) != 1 or '++g_packet_epoch;' not in src[raised[0]:src.index('\n}', raised[0])]:
        bad.append('the pipeline cache is emptied without g_packet_epoch (%d places)' % len(raised))
    if len(re.findall(r'\bf\.targets = ', src + inl)) != len(re.findall(r'\bf\.targets = [^\n]*\n\s*f\.targets_name = 0;', src + inl)):
        bad.append('the kept targets change without their number')
    # Port 1892: behind a pass, in FastDrawLocked's order: the textures (whose copies bind buffers of their own), the export buffer, the targets, the
    # layout and the constants' buffers; then what is bound is noted, for the tests that follow.
    way = body(inl, '[[gnu::noinline]] u32 RestateBehindPassLocked(')
    order = ['SurfaceEpochLocked()', 'RestateSettleLocked(', 'DrawMemExportLocked(', 'InheritEdramBeforeDrawLocked(', 'BindTargets(', 'ZcullClearAtBindLocked(',
             'f.layout_epoch = g_layout_epoch;', 'BindDrawLayoutLocked(', 'BindPushedLocked(', 'std::memcpy(f.steady_bound, &g_bound']
    at = [way.find(o) for o in order]
    if -1 in at or at != sorted(at):
        bad.append('RestateBehindPassLocked: another order than FastDrawLocked\'s: %s' % at)
    fast = src[src.index('[[gnu::noinline]] int FastDrawLocked('):]
    at = [fast.find(o) for o in ('RefillTexturesLocked<kUsual>(', '!DrawMemExportLocked(', 'InheritEdramBeforeDrawLocked(', '!BindTargets(', 'ZcullClearAtBindLocked(',
                                 'BindDrawLayoutLocked(', 'BindPushedLocked(')]
    if -1 in at or at != sorted(at):
        bad.append('FastDrawLocked\'s own order moved: %s' % at)
    # What only a pass moved, told by three places alone (port 1894's asks for the targets and the textures again itself); a draw that is refused behind one starts from no targets; a composite's object is made with
    # the switch on alone, and a steady draw never stands behind one.
    if len(re.findall(r'(?<!void )\bSteadyPassedLocked\(\);', src)) != 3 or 'SteadyPassedLocked();' not in body(src, 'static void TilesMovedLocked() {') or \
            'SteadyPassedLocked();' not in body(src, 'u32 SetReplayPredicationLocked(') or \
            not re.search(r'SteadyPassedLocked\(\);\s*f\.surface_epoch = f\.layout_epoch = f\.bind_layout_epoch = 0;[^\n]*\s*f\.textures_valid = ',
                          body(src, '[[gnu::noinline]] static void HookPassedLocked(')):
        bad.append('another place than the tiles, the predication and a hook\'s passes says that only a pass moved')
    if not re.search(r'if \(g_state_objects\.behind_pass\) \[\[unlikely\]\]\s*f\.surface_epoch = 0;', src):
        bad.append('a draw refused behind a pass keeps the targets it was given')
    if 'Ft(ft, kFtStatePasses)))' not in note or '(f.hooked && !object)' not in src or not re.search(
            r'if \(f\.hooked\)[^\n]*\n\s*f\.steady_headers = kSteadyNotMade;', note):
        bad.append('a composite\'s state may be a steady one')
    return bad


def main():
    bad = source_checks()
    for b in bad:
        print(b)
    with tempfile.TemporaryDirectory() as d:
        open(d + '/t.cpp', 'w', encoding='utf-8').write(PROGRAM)
        subprocess.check_call(['clang++', '-std=c++20', '-O1', '-Wall', '-Werror', '-I', RENDER, '-I', GPU, '-I', ROOT + '/app/src', '-o', d + '/t.exe',
                               d + '/t.cpp'])
        bad += ['the rule'] if subprocess.call([d + '/t.exe']) else []
    print('FAILED' if bad else 'ALL OK')
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
