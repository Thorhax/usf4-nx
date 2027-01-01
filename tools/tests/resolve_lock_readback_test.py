#!/usr/bin/env python3
"""Port 1067 (Street12-NX, 2026-12-26): a CPU read-back of a resolve (port 618, f3_resolve_lock_readback) with the colour hand-over.

  - ReadResolvedTextureLocked draws a resolve left in a target's image out before it reads the texture's own image, before the
    bound state is synced, and reads nothing when that fails or the resolve was lost earlier;
  - a lost resolve marks its destination and clears its resolve signature at every place one is lost; every later colour resolve
    into it clears the mark; port 703's kept hand-over is not marked;
  - a model: the reads a game makes see the resolve they follow or nothing, never an older one.

    python tools/tests/resolve_lock_readback_test.py
"""
import itertools
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
draw = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render', 'draw.cpp'), encoding='utf-8').read()
bad = 0


def check(what, ok):
    global bad
    print('  %s  %s' % ('ok  ' if ok else 'FAIL', what))
    bad += not ok


def body(head):
    b = draw[draw.index(head):]
    return b[:b.index('\n}\n')]


read = body('bool ReadResolvedTextureLocked(u32 texture_va, u32 &width, u32 &height, std::vector<u32> &words) {')
out, lost, sync, view = (read.index(k) for k in ('MaterialiseLocked(*t, false)', 'if (t->resolve_lost)', 'SyncBound(s);', 'RawViewSlotLocked(*t)'))
check('drawn out, then the lost test, then the sync, then the read', out < lost < sync < view)
check('a failed draw-out reads nothing', re.search(r'if \(!drawn \|\| !Video::EnsureCommandListLocked\(\)\)\s+return false;', read) is not None)
check('16 bits a channel only for an 8_8_8_8 texture', 'R16G16B16A16_UNORM && t->guest_format == GpuTextureFormat::Fmt8_8_8_8' in read)
mat = body('bool MaterialiseLocked(HostTexture &d, bool words) {')
check('both ways a resolve is lost at a draw-out mark it', mat.count('d.resolve_lost = true;') == 2 and mat.count('d.resolve_signature = 0;') == 2)
check('a hand-over port 703 keeps for another try is not lost', 'if (!d.handed_from) {' in mat and 'if (retry) {\n      d.held_current = true;' in mat)
slot = body('uint32_t DepthHandOverSlotLocked(HostTexture &d,')
check('and the bind that finds the target changed', 'd.resolve_lost = true;' in slot)
res = body('static bool ResolveColourPartLocked(const ResolveCall &c) {')
usual = body('inline bool LeaveUsualLocked(HostSurface *s, HostTexture *d, const ClearRect *source_rect,\n'
             '                                                    const d3d::TextureFetchConstant *dest_format, i32 dest_x, i32 dest_y) {')
# (three ways: left in the target's image, into an image the target can take (port 1535), drawn; and the usual one left at once: port 1629)
check('a colour resolve left or drawn clears the mark', res.count('dest->resolve_signature = sig;\n    dest->resolve_lost = false;') == 3 and
      'd->resolve_signature = sig;\n  d->resolve_lost = false;' in usual)


# a model of one destination: 'r' a resolve left in the target, 'd' a resolve drawn, 'w' the target written unseen, 's' the texture
# sampled, 'l' the CPU's lock. own: the resolve the texture's own image holds; handed: the one in the target (None: none).
def run(ops):
    n = own = 0
    handed, stale, lost = None, False, False
    seen = []
    for op in ops:
        if op in 'rd':
            n += 1
            lost = False
            handed, stale = (n, False) if op == 'r' else (None, False)
            own = n if op == 'd' else own
        elif op == 'w':
            stale = handed is not None
        else:  # a use of the texture: drawn out, or found lost
            if handed is not None:
                if stale:
                    lost = True
                else:
                    own = handed
                handed = None
            if op == 'l':
                seen.append((n, None if lost else own))
    return seen


wrong = sum(1 for k in range(1, 8) for ops in itertools.product('rdwsl', repeat=k) for n, got in run(ops) if got not in (None, n))
check('the model: every read-back is its latest resolve or refused (%d wrong)' % wrong, wrong == 0)
print('ALL OK' if not bad else 'FAILED: %d' % bad)
sys.exit(1 if bad else 0)
