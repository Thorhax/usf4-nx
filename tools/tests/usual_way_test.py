"""The short ways of the draw's path are in force with every key at its default (ports 1568, 1569, 1580).

    python tools/tests/usual_way_test.py [FILE=OTHER ...]    (OTHER read in place of the source file named FILE, for a broken one)

A short way holds only while every question the general way asks has its usual answer. Two of them asked for an idea that is off by default
(host50's N23: the usual draws; N61: the state setters), so nothing ever went them, and nothing said so. Here each condition of a short
way (WAYS) is worked out from the sources with the keys' defaults (tools/key_defaults.py). What a condition needs and that cannot follow
is said and counts as wrong. A new short way gets its line in WAYS; dead_way_test.py looks at all conditions there are, without a list."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from key_defaults import DRAWING, Sources, UNKNOWN, closing, parts, upto  # noqa: E402

GPU = 'app/src/renut_engine/gpu/'
S = Sources(swap=dict(a.split('=', 1) for a in sys.argv[1:]))
S.known.update(DRAWING)
S.calls.update({'DeltaMarksSink': True, 'StackHeaderModeNow': 2 if S.keys['blur_renut_stack_surface_headers'] == 'true' else 1, 'UnmarkedAnyLatched':
                S.keys['pes13_renut_unmarked_vs_groups'] != '"0"' or S.keys['pes13_renut_unmarked_ps_groups'] != '"0"'})


def macro(unit, name):
    """X("what", condition) ..."""
    m = re.search(r'#define %s\(X\)((?:[^\n]*\\\n)*[^\n]*)' % name, S.text[GPU + unit])
    e, out = m[1].replace('\\\n', '\n'), []
    for x in re.finditer(r'\bX\(\s*"([^"]*)",', e):
        out.append((x[1], e[x.end():closing(e, e.index('(', x.start())) - 1].strip()))
    return out


def found(unit, pattern):
    """a condition by its place in the text, its parts apart"""
    m = re.search(pattern, S.text[GPU + unit], re.S)
    if not m:
        raise ValueError('%s has no %s' % (unit, pattern))
    return [(x, x) for x in parts(m[1])]


def word(unit, make, quick, held):
    """a short way that is a bit of a word of switches: bit(quick, (w & (kNeeds | kNot)) == kNeeds && more): each switch that kNeeds names,
    each that kNot names the other way round, then the rest ('held': conditions of the console's own, said here)"""
    b = S.body(GPU + unit, make)
    bits = {m[1]: re.sub(r'\s+', ' ', upto(b, m.end())).strip() for m in re.finditer(r'\bbit\((k\w+),', b)}
    lists = [re.findall(r'k\w+', re.search(r'\b%s = ([^;]*);' % n, b)[1]) for n in ('kNeeds', 'kNot')]
    return ([(k, bits[k]) for k in lists[0]] + [(k, '!(%s)' % bits[k]) for k in lists[1]] +
            [(x, x) for x in parts(bits[quick]) if 'kNeeds' not in x and x not in held])


def one(unit, make, bit, held=()):
    """the same of a bit that asks everything itself"""
    b = S.body(GPU + unit, make)
    return [(x, x) for x in parts(upto(b, re.search(r'\bbit\(%s,' % bit, b).end())) if x not in held]


R, H = 'backend/render_thread.cpp', 'd3d/hooks/resource.cpp'
S.known.update({'g_started': True, 'g_accepting': True, 'g_ring_runs': S.keys['renut_ring_draw_runs'] == 'true',  # (the ring runs)
                'g_push_config.submit': S.keys['ssasr_submit_worker'] == 'true'})
Q, N, T = 'backend/queued.cpp', 'd3d/d3d_native_state.cpp', 'banjo_renut_tuning.cpp'
DRAW_HOT = [(Q, 'void RefreshDrawHot() {'), (Q, 'void RebaseChain('), (Q, 'void KeepUsualWay('), (Q, 'LayoutGuardInit(')]
SETTERS = [(N, 'void RefreshSetterLatches() {'), (N, 'void RefreshSetterHot() {'), (N, 'static inline void CopySetterGlobals() {'), (N, 'void SetDrawingDevice('), (Q, 'void PlaceDeltaShadow('),
           (T, 'void BeforeDeviceCreated() {')]
D, FILL, MESH, PAGES = 'render/draw.cpp', 'uint64_t FillSwitchesMake() {', 'uint64_t MeshSwitchesMake() {', 'uint64_t PagesCleanWordMake() {'
TAIL = 'FdlTailWordMake() {'
S.known.update({'g_join_marks_failed': False,  # (set when a whole compare finds what no mark had said)
                'g_cards_census': False,  # (renut_steady_census's, off)
                'frame_objects::g_ahead': S.key('renut_frame_objects_ahead'), 'g_ahead': S.key('renut_frame_objects_ahead')})  # (off since port 1592)
S.calls.update({'IsDeko3DSw': True, 'StoreCards': True})
# (the way and its ports, its conditions, the functions that set what they read, how many there are at least)
WAYS = [
    ('the usual draws (1412, 1416, 1419)', lambda: macro(Q, 'RENUT_USUAL_CONDITIONS'), DRAW_HOT, 33),
    ('Begin*Vertices draws that join by the marks (1638)', lambda: found(Q, r'return kImageWholeChunks && (.*?);'), DRAW_HOT, 5),
    ('and before a frame\'s first plain draw (1891)', lambda: found(Q, r'return !JoinsByMarks\(\) \? 0 : (.*?) \? kJoinMarks'), DRAW_HOT, 2),
    ('the usual draws on the render thread', lambda: found(Q, r'if \(!census && (.*?)\)\s*b \|= kHandOverUsual;'), DRAW_HOT, 8),
    ('the state setters (1401 to 1405, 1409)', lambda: macro(N, 'RENUT_PLAIN_USUAL') + macro(N, 'RENUT_PLAIN_DEVICE'), SETTERS + DRAW_HOT, 21),
    ('the hook that goes straight to its capture (1419)', lambda: [('no copy of the indices at the draw', '!REXCVAR_GET(renut_index_copy_at_draw)')], [], 1),
    ('a plain draw\'s push (1413)', lambda: found(R, r'look\.usual\.store\((h\.on.*?) &&\s*flags_say,'), [(R, 'void RefreshPushHot() {'), (R, 'void Start() {')], 7),
    ('a draw\'s textures (1612)', lambda: word(D, FILL, 'kFsQuick', ()), [(D, FILL)], 15),
    ('a mesh object\'s hit (1611)', lambda: word(D, MESH, 'kMsQuick', ('(PagesCleanWordMake() & kPcQuick)',)), [(D, MESH)], 13),
    ('immediate vertices (1619)', lambda: one(D, MESH, 'kMsUpQuick'), [(D, MESH)], 4),
    ('a texture\'s bytes asked in line (1613)', lambda: one(D, FILL, 'kFsCards', ('(PagesCleanWordMake() & kPcQuick)', 'TextureRefreshPlain()')) +
        found('render/textures.cpp', r'bool TextureRefreshPlain\(\) \{.*?return (.*?);'), [(D, FILL)], 5),
    ('a draw\'s float constants (1614)', lambda: one(D, TAIL, 'kFtFloatsQuick'), [(D, TAIL)], 6),
    ('a mesh object\'s streams (1615)', lambda: one(D, TAIL, 'kFtStreamsQuick'), [(D, TAIL)], 4),
    ('a draw\'s streams in its own command (1656)', lambda: one(D, TAIL, 'kFtStreamsInDraw'), [(D, TAIL)], 2),
    ('the block\'s marked lines (1616)', lambda: one(D, TAIL, 'kFtSharedQuick'), [(D, TAIL)], 3),
    ('a range\'s pages by the card groups (1610)', lambda: found(D, r'const bool quick = (CardGroupsOn\(\).*?);'), [(D, PAGES)], 5),
    ('AddRef and Release in their hooks (1405)', lambda: found(H, r'w\.quick = (.*?);'), [(H, 'static void RefreshRefSwitches('), (H, 'void RefSeqFrame() {')], 6),
]
# Text that has to be there: that a way goes by its conditions.
HOLDS = [
    (Q, r'const u32 usual = missing \? kNoUsualDevice : device_va;\s*c\.usual_va\.store\(usual,', 'the usual draws go by their conditions'),
    (Q, r'const bool holds\[\] = \{\s*#define RENUT_USUAL_HOLDS\(name, holds\) bool\(holds\),\s*RENUT_USUAL_CONDITIONS\(RENUT_USUAL_HOLDS\)', 'all of them are asked'),
    (Q, r'c\.plain\.store\(REXCVAR_GET\(renut_index_copy_at_draw\) \|\| usual == kNoUsualDevice \|\| RecordsNow\(bytes\) \? kNoUsualDevice\s*: PlainWord\(usual, VerticesWaitingSlot\(usual\)\)', 'the hook\'s own way goes by the usual one'),
    (N, r'const bool holds\[\] = \{RENUT_PLAIN_USUAL\(RENUT_PLAIN_HOLDS\)\};\s*bool usual = true;\s*for \(const bool one : holds\)\s*usual = usual && one;'
        r'\s*g_setter_hot\.plain = PlainDeviceWord\(h, usual,', 'the setters go by theirs'),
]


def main():
    bad, count = [], 0
    for way, conditions, where, least in WAYS:
        try:
            text = '\n'.join(S.body(GPU + u, w) for u, w in where)
            got = conditions()
        except (ValueError, TypeError) as x:
            got, text = [], ''
            print('WRONG %s: %s' % (way, x))
        if len(got) < least:
            bad.append(way)
            print('WRONG %s: %d conditions read, %d expected' % (way, len(got), least))
        for what, e in got:
            v = S.value(e, text)
            count += 1
            if v is UNKNOWN or not v:
                bad.append(what)
                print('WRONG %s: %s: %s%s' % (way, what[:60], re.sub(r'\s+', ' ', e)[:120], '; not followed: ' + ', '.join(S.missing) if v is UNKNOWN else
                                              ' (%s)' % ', '.join(sorted(S.used))))
    for unit, pattern, what in HOLDS:
        if not re.search(pattern, S.text[GPU + unit]):
            bad.append(what)
            print('WRONG no longer so: ' + what)
    print('%d conditions of %d short ways with the defaults' % (count, len(WAYS)))
    print('ALL OK' if not bad else '%d WRONG' % len(bad))
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
