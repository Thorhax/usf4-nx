#!/usr/bin/env python3
"""Port 796 (renut_resolve_clears_held): a resolve's clear after it is held while the next resolves read rects apart from it.

  - RectsApart (backend/queued.cpp), compiled: Katamari's four 320-pixel strips are apart from one another, a strip and the whole
    target are not, rects that touch at an edge are apart, rects that share a row or a column of pixels are not;
  - a model of the queue on a strip frame: with the rule, every strip's read comes before any clear, and no read of a rect comes
    after a clear of that rect that the game issued later (the order the game's reads see is the game's own);
  - the code keeps its guards: the third before-push hook runs before the other two and not on the render thread, a held clear is
    pushed with this thread's flag set (no re-entry), and a resolve without a rect or with one not apart flushes first.
  - ports 1060 and 1061 (clos2-nx, gracemeria-nx, spongebob-nx, 2026-12-26): JoinClear and JoinResolve compare the captured
    headers in use only (SameStackHeaders); every target's strips are joined, not every second one's (a model of a frame of
    four targets in two strips); what is held goes out before every push and every wait for the render thread.

    python tools/tests/resolve_clears_held_test.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
bad = 0


def check(what, ok):
    global bad
    print('  %s  %s' % ('ok  ' if ok else 'FAIL', what))
    if not ok:
        bad += 1


queued = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'backend', 'queued.cpp'), encoding='utf-8').read()
rt = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'backend', 'render_thread.cpp'), encoding='utf-8').read()

# the guards in the code
before = rt[rt.index('inline void BeforePush() {'):]
before = before[:before.index('\n}\n')]
check('BeforePush runs the held clears\' hook first, never on the render thread',
      before.index('g_before_push3') < before.index('g_before_push2') and '!Rendering()' in before[:before.index('g_before_push2')])
flush = queued[queued.index('void FlushHeldClears() {'):]
flush = flush[:flush.index('\n}\n', flush.index('void FlushHeldLocked() {'))]
check('FlushHeldClears returns at once unless armed or while this thread pushes, and pushes with the flag set',
      't_held_clears_push)' in flush.split('\n')[1] and 't_held_clears_push = true;' in flush and 't_held_clears_push = false;' in flush)
held = queued[queued.index('static void QueueResolveHeld('):]  # (port 1887: a resolve that may be held, by itself)
held = held[:held.index('\n}\n')]
qr = queued[queued.index('void QueueResolve(u32'):]
qr = qr[:qr.index('\n}\n')]
lock = 'const ChainMutex::Hold lock(g_held_clears_mutex, true);'
check('QueueResolve: no rect, an empty one or one not apart flushes the held clears first',
      re.search(r'source_rect && source_rect->x2 > source_rect->x1 &&\s+source_rect->y2 > source_rect->y1', qr) is not None and 'g_ab_off_plain != 620' in qr and
      0 < qr.index('return QueueResolveHeld(') < qr.index('\n  render_thread::QueueHeld();') < qr.index('FlushHeldLocked();') < qr.index('WriteResolve(') and
      'if (!passes) {\n      if (h.count | h.copies)\n        FlushHeldLocked();' in held)
check('port 1634: what is held is looked at and changed under one hold of the lock; the read-back claim, which has a lock of its own, before it',
      qr.count(lock) == 1 and held.count(lock) == 1 and qr.index('ClaimResolveReadback(') < qr.index('return QueueResolveHeld(') < qr.index(lock) and
      'ClaimResolveReadback' not in held and
      flush.index(lock) < flush.index('void FlushHeldLocked() {') and flush.index('g_held_clears_armed.store(false') < flush.index('PushResolve('))
check('a resolve that cannot be joined or held never passes a held one; a full hold flushes first',
      '(joins || h.copies)' in held and 'FlushHeldLocked();\n      PushResolve(*next);' in held)
check('no resolve and no clear takes a pooled capture', 'g_capture_pool' not in qr + held + flush and 'g_capture_pool' not in
      queued[queued.index('void QueueClear('):queued.index('void QueueResolve(')])
check('the held resolves go before the held clears, in their order',
      flush.index('PushResolve(h.copy[i])') < flush.index('PushResolve(h.args[i], rects'))  # (port 979: the pushes; port 797's join
      # loop reads h.args[i] before them, banjo-nx's sync)
check('a held clear keeps the targets, rect, values and stack headers of its resolve, and copies nothing',
      all(k in held for k in ('CopyArgs(held, *next);', 'held.flags = flags;\n      held.dest_x = held.dest_y = 0;\n      held.dest_texture_va = held.dest_level = held.dest_slice = 0;',
                              'held.readback_claim = {};', 'next->flags = flags & ~0x300u;')))

cxx = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
apart = queued[queued.index('bool RectsApart('):]
apart = apart[:apart.index('\n}\n') + 3]
if cxx:
    code = r'''#include <cstdio>
#include <cstdint>
typedef int32_t i32;
struct ClearRect { i32 x1, y1, x2, y2; };
%s
int main() {
  ClearRect strip[4] = {{0, 0, 320, 720}, {320, 0, 640, 720}, {640, 0, 960, 720}, {960, 0, 1280, 720}}, whole{0, 0, 1280, 720};
  int bad = 0;
  for (int i = 0; i < 4; ++i)
    for (int j = 0; j < 4; ++j)
      bad += RectsApart(strip[i], strip[j]) != (i != j);
  for (int i = 0; i < 4; ++i) bad += RectsApart(strip[i], whole) || RectsApart(whole, strip[i]);
  ClearRect a{0, 0, 10, 10}, touch{10, 0, 20, 10}, share{9, 9, 20, 20}, below{0, 10, 10, 20};
  bad += !RectsApart(a, touch) + !RectsApart(a, below) + RectsApart(a, share) + RectsApart(share, a);
  std::printf("%%d", bad);
}
''' % apart
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 'r.cpp'), os.path.join(d, 'r.exe')
        open(src, 'w').write(code)
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        p = subprocess.run([cxx, '-std=c++20', '-O1', '-o', exe, src], capture_output=True, text=True, env=env)
        check('RectsApart compiles', p.returncode == 0 or print(p.stderr[:1500]))
        if not p.returncode:
            got = subprocess.run([exe], capture_output=True, text=True, env=env).stdout
            check('strips apart from one another, not from the whole target; touching apart, sharing not: ' + got, got == '0')
    args_text = queued[queued.index('struct ResolveArgs {'):queued.index('\n// Port 797', queued.index('struct ResolveArgs {'))]
    join = queued[queued.index('bool JoinResolve('):]
    join = join[:join.index('\n}\n') + 3]
    join_clear = queued[queued.index('bool JoinClear(ResolveArgs &held, const ResolveArgs &next) {'):]
    join_clear = join_clear[:join_clear.index('\n}\n') + 3]
    surfaces_h = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render', 'surfaces.h'), encoding='utf-8').read()
    same = surfaces_h[surfaces_h.index('struct StackHeaderSet {'):]
    same = same[:same.index('\n}\n', same.index('inline bool SameStackHeaders(')) + 3]
    same = same.replace('void CaptureStackHeaders(const u8 *device, StackHeaderSet &out);', '')
    code2 = r'''#include <cstdio>
#include <cstdint>
#include <cstddef>
#include <cstring>
#include <type_traits>
typedef int32_t i32; typedef uint32_t u32; typedef uint8_t u8;
struct ClearRect { i32 x1, y1, x2, y2; };
namespace d3d { struct SurfaceDesc { u32 w[6]; }; struct TextureFetchConstant { u32 w[6]; }; }
constexpr u32 kResolveTargetWords = 8;
struct ReadbackClaim { uint64_t number = 0; bool referenced = false; };
%s
%s
%s
%s
ResolveArgs strip(i32 x) { ResolveArgs c; c.has_rect = 1; for (u32 i = 0; i < 8; ++i) c.resolve_targets[i] = i + 1; c.dest_texture_va = 0x1000; c.rect = {x, 0, x + 320, 720}; c.dest_x = x; return c; }
int main() {
  int bad = 0;
  ResolveArgs held = strip(0);
  for (i32 x = 320; x < 1280; x += 320) { ResolveArgs n = strip(x); bad += !JoinResolve(held, n); }
  bad += held.rect.x1 != 0 || held.rect.x2 != 1280 || held.rect.y2 != 720;
  ResolveArgs a = strip(0), gap = strip(640); bad += JoinResolve(a, gap);           // not next to it
  ResolveArgs b = strip(0), shifted = strip(320); shifted.dest_x = 0; bad += JoinResolve(b, shifted);  // another offset
  ResolveArgs c = strip(0), other = strip(320); other.dest_texture_va = 0x2000; bad += JoinResolve(c, other);
  ResolveArgs d = strip(0), flags = strip(320); flags.flags = 4; bad += JoinResolve(d, flags);
  ResolveArgs e = strip(0), src = strip(320); src.resolve_targets[0] = 9; bad += JoinResolve(e, src);
  ResolveArgs f = strip(0), level = strip(320); level.dest_level = 1; bad += JoinResolve(f, level);
  ResolveArgs g = strip(0); g.rect = {0, 0, 1280, 360};
  ResolveArgs down = strip(0); down.rect = {0, 360, 1280, 720}; down.dest_y = 360;
  bad += !JoinResolve(g, down) || g.rect.y2 != 720;
  ResolveArgs z = strip(0); z.dest_texture_va = 0; ResolveArgs z2 = strip(320); z2.dest_texture_va = 0; bad += JoinResolve(z, z2);  // no destination
  // port 1060: the captured headers in use decide, what a pooled capture holds past them does not
  for (int clear = 0; clear < 2; ++clear) {
    const auto pair = [&](u32 count, u32 va_b, u32 word_b, u32 junk) {
      ResolveArgs p = strip(0), q = strip(320);
      if (clear) p.dest_texture_va = q.dest_texture_va = 0, p.dest_x = q.dest_x = 0;
      p.stack_headers.count = q.stack_headers.count = count;
      p.stack_headers.va[0] = 0x70001000; q.stack_headers.va[0] = va_b;
      p.stack_headers.desc[0].w[3] = 7; q.stack_headers.desc[0].w[3] = word_b;
      q.stack_headers.va[4] = junk; q.stack_headers.desc[4].w[2] = junk;  // (another operation's, past 'count')
      const bool joined = clear ? JoinClear(p, q) : JoinResolve(p, q);
      return joined && p.rect.x2 == 640;
    };
    bad += !pair(1, 0x70001000, 7, 0) + !pair(1, 0x70001000, 7, 0xDEAD);   // the same header, junk past it or not
    bad += pair(1, 0x70002000, 7, 0) + pair(1, 0x70001000, 8, 0);          // another address, another surface there
    bad += !pair(0, 0x70002000, 8, 0xDEAD);                                // none in use: all of it is junk
  }
  // halves (gracemeria-nx's case): the left and the right of a texture twice as wide, whole after the join
  ResolveArgs left = strip(0), right = strip(0);
  left.rect = {0, 0, 640, 360}; right.rect = {640, 0, 1280, 360}; right.dest_x = 640;
  bad += !JoinResolve(left, right) || left.rect.x1 != 0 || left.rect.x2 != 1280 || left.dest_x != 0;
  std::printf("%%d", bad);
}
''' % (same, args_text, join_clear, join)
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 'j.cpp'), os.path.join(d, 'j.exe')
        open(src, 'w').write(code2)
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        p = subprocess.run([cxx, '-std=c++20', '-O1', '-o', exe, src], capture_output=True, text=True, env=env)
        check('JoinResolve compiles', p.returncode == 0 or print(p.stderr[:1500]))
        if not p.returncode:
            got = subprocess.run([exe], capture_output=True, text=True, env=env).stdout
            check('four strips join into the whole width; a gap, another offset, texture, flags, source, level or no destination '
                  'does not; strips down join too: ' + got, got == '0')
else:
    print('        (no host compiler: RectsApart and JoinResolve not run)')


# port 1061: the waits and pushes that let what is held go first (render_thread.cpp), and the re-hold after a flush (queued.cpp)
def body(text, head):
    b = text[text.index(head):]
    return b[:b.index('\n}\n')]


for name, head in (('Push', 'void Push(std::function<void()> work, bool locked,'), ('Drain', 'void Drain() {'),
                   ('the fence wait', 'bool WaitForFenceProgressFrom(const uint64_t *seen_before'),
                   ('a draw\'s push', '[[gnu::noinline]] void QueuePlainOther(')):
    check('render_thread: %s runs BeforePush, so nothing held is waited past' % name, 'BeforePush();' in body(rt, head))
# port 1413: the usual push leaves BeforePush out where one word says that nothing is held and no other hook is set
usual = body(rt, '[[gnu::hot]] void QueuePrefetchedPlain(')
check('render_thread: a draw\'s push goes past BeforePush only with nothing held (UsualPush), else through QueuePlainOther',
      re.search(r'if \(UsualPush\(look\) && prefetch0 == arg\) \[\[likely\]\] \{.*?return;\n  \}\n  QueuePlainOther\(', usual, re.S) is not None)
rh = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'backend', 'push_look.h'), encoding='utf-8').read()  # (port 1637)
look = rh[rh.index('struct alignas(64) PushLook {'):]
look = look[:look.index('}  // namespace render_thread')]
check('render_thread: UsualPush looks at all three held flags, in the one word and flag by flag',
      re.findall(r'std::atomic<bool> (\w+)\{false\};', look) == ['usual', 'twin_held', 'clears_held', 'run_held', 'direct', 'hold_both'] and '== 1u;' in look and
      all(part.count('!look.%s.load(' % f) == 1 for f in ('twin_held', 'clears_held', 'run_held') for part in look.split('inline bool NothingHeldBack(')))
check('render_thread: UsualDirect (port 1811, no render thread) too', '& 0xFFFFFF00u);' in look and
      'if (!NothingHeldBack(look)) [[unlikely]]\n    return false;\n  return look.direct.load(' in look)
refresh = body(rt, 'void RefreshPushHot() {')
check('render_thread: the usual push is allowed only while the hooks set are those whose flags are in that word',
      '(!h.hook1 || h.hook1_armed == &look.run_held)' in refresh and '(!h.hook2 || h.hook2_armed == &look.twin_held)' in refresh and
      '(!h.hook3 || g_before_push3_armed == &look.clears_held)' in refresh and ' && flags_say,\n                   std::memory_order_seq_cst);' in refresh and
      'look.direct.store(flags_say && ' in refresh)
cb = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'guest', 'command_buffers.cpp'), encoding='utf-8').read()
take, hold = body(cb, 'HeldTileRun TakeHeldRunLocked() {'), body(cb, 'void HoldRunLocked(HeldTileRun run) {')
others = cb.replace(take, '').replace(hold, '')
check('command_buffers: the held run and its flag change together, in two functions, and the hook is set with that flag (port 1582)',
      'run_held.store(false' in take and 'std::move(g_held)' in take and 'run_held.store(true' in hold and 'g_held = std::move(run)' in hold and
      not re.search(r'std::move\(g_held\)|\bg_held = |\bg_held\.(run|command_buffer|device_va) = |run_held\.store', others) and
      'SetBeforePushHook(&FlushHeldTileRun, &render_thread::g_push_look.run_held)' in cb)
before = body(rt, 'inline void BeforePush() {')
check('render_thread: hook 1 is left out only with its flag down (port 1582)',
      'if (!(ph.hook1 && (!ph.hook1_armed || ph.hook1_armed->load(std::memory_order_relaxed))) &&' in before)
check('render_thread: every change of a hook takes the usual push back',
      all('DropUsualPush();' in body(rt, 'void %s(' % f) for f in ('SetBeforePushHook', 'SetBeforePushHook2', 'SetBeforePushHook3', 'Stop')))
check('a resolve that did not pass starts a group of its own once the held ones went, under the key',
      'const bool starts = ResolveStripsWholeOn();' in held and
      re.search(r'FlushHeldLocked\(\);\s+if \(!starts\) \{\s+PushResolve\(\*next\);\s+return;\s+\}\s+if \(next != h\.copy\)[^\n]*\s+'
                r'CopyArgs\(h\.copy\[0\], \*next\), next = h\.copy;\s+\}\s+CountHeld\(g_resolve_clears_passed\);', held) is not None)
check('a joined clear goes with its strips, one clear as before without them',
      'const u32 strips = first[i + 1] - first[i];\n    PushResolve(h.args[i], rects + first[i], strips > 1 ? strips : 0);' in flush)
draw = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render', 'draw.cpp'), encoding='utf-8').read()
check('what a joined clear wipes in the EDRAM is asked strip by strip', 'ClearWipedLocked(c, rect, found);' in draw and
      draw.count('ColorEdramWipedLocked(c, ') == 2)


def held_model(ops, rehold):
    """ops: (target, texture, rect); each resolve clears its rect after. The items the render thread gets, joined."""
    out, copies, clears = [], [], []

    def flush():
        out.extend(('resolve',) + tuple(c) for c in copies)
        joined = []
        for t, r in clears:
            if joined and joined[-1][0] == t and joined[-1][1][3] == r[1] and joined[-1][1][0::2] == r[0::2]:
                joined[-1][1] = (r[0], joined[-1][1][1], r[2], r[3])
            else:
                joined.append([t, r])
        out.extend(('clear', t, r) for t, r in joined)
        copies.clear()
        clears.clear()

    for target, texture, r in ops:
        passes = all(apart(r, c) for _, c in clears)
        if not passes:
            flush()
            passes = rehold
        if not passes:
            out.extend([('resolve', target, texture, r), ('clear', target, r)])
            continue
        if copies and copies[-1][1] == texture and copies[-1][2][3] == r[1] and copies[-1][2][0::2] == r[0::2]:
            copies[-1][2] = (r[0], copies[-1][2][1], r[2], r[3])
        else:
            copies.append([target, texture, r])
        clears.append((target, r))
    flush()
    return out


# the queue's rule on Katamari's strip frame (the game's order: per strip, the depth read, then the colour read with its clear)
def apart(a, b):
    return a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def run(ops, rule):
    """ops: ('read', rect) or ('readclear', rect) or ('other', None). The renderer's order: list of ('read'|'clear', rect)."""
    out, held = [], []
    for kind, rect in ops:
        passes = rule and rect is not None and all(apart(rect, h) for h in held)
        if not passes:
            out += [('clear', h) for h in held]
            held = []
        if kind == 'other':
            out.append(('other', None))
            continue
        out.append(('read', rect))
        if kind == 'readclear':
            if passes:
                held.append(rect)
            else:
                out.append(('clear', rect))
    out += [('clear', h) for h in held]
    return out


strips = [(x, 0, x + 320, 720) for x in (0, 320, 640, 960)]
frame = []
for _ in range(2):
    for s in strips:
        frame += [('read', s), ('readclear', s)]
    frame += [('other', None)]  # the next pass's first draw, or the whole 1x resolve
old, new = run(frame, False), run(frame, True)


def reads_after_clear(order):
    """how many reads follow a clear of their own rect within one pass (each such needs the depth decompressed again)"""
    n, cleared = 0, []
    for kind, r in order:
        if kind == 'other':
            cleared = []
        elif kind == 'clear':
            cleared.append(r)
        elif kind == 'read' and cleared:
            n += 1
    return n


def same_values(order_a, order_b, ops):
    """every read sees, for its rect, the same set of earlier clears of that rect in both orders"""
    def seen(order):
        out, cleared = [], []
        for kind, r in order:
            if kind == 'clear':
                cleared.append(r)
            elif kind == 'read':
                out.append(tuple(c for c in cleared if not apart(c, r)))
        return out
    return seen(order_a) == seen(order_b)


check('the model: before, 6 reads come after a clear in each pass (a decompress each); with the rule none (%d against %d)'
      % (reads_after_clear(old), reads_after_clear(new)), reads_after_clear(old) == 12 and reads_after_clear(new) == 0)
check('the model: every read sees the clears of its own rect the game issued before it, in both orders', same_values(old, new, frame))
check('the model: the clears are all still made, each once, in the game\'s order',
      [r for k, r in old if k == 'clear'] == [r for k, r in new if k == 'clear'])
tiled = [('t%d' % t, 'x%d' % t, r) for t in range(4) for r in ((0, 0, 1024, 384), (0, 384, 1024, 720))]
whole_rect = (0, 0, 1024, 720)
before, after = held_model(tiled, False), held_model(tiled, True)
check('the model, four targets in two strips: every second target was whole before (%d of 4), every one now' %
      sum(1 for i in before if i[0] == 'resolve' and i[3] == whole_rect),
      sum(1 for i in before if i[0] == 'resolve' and i[3] == whole_rect) == 2 and
      after == [k for t in range(4) for k in (('resolve', 't%d' % t, 'x%d' % t, whole_rect), ('clear', 't%d' % t, whole_rect))])
print('ALL OK' if not bad else 'FAILED: %d' % bad)
sys.exit(1 if bad else 0)
