#!/usr/bin/env python3
"""Port 1281, late depth resolves (renut_depth_resolve_late; render/draw.cpp "Late depth resolves", backend/queued.cpp).

1. The code has its guards (key off by default, the size limit, the read hook before any view of the image, the clears joined).
2. A model of the renderer's rules against "every resolve drawn at once": random frames of draws, reads, whole and strip clears
   and resolves over two targets and three textures. Every read must see the same content, and a resolve that nothing reads
   before the next one must not be drawn when its target's next write is a whole clear (Katamari's second one).
"""
import pathlib
import random
import re
import sys

ROOT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[2]
GPU = ROOT / 'app/src/renut_engine/gpu'


def code():
    draw = (GPU / 'render/draw.cpp').read_text(encoding='utf-8')
    queued = (GPU / 'backend/queued.cpp').read_text(encoding='utf-8')
    assert re.search(r'REXCVAR_DEFINE_BOOL\(renut_depth_resolve_late, true,', draw)
    slot = draw[draw.index('uint32_t DepthHandOverSlotLocked(HostTexture &d, const plume'):]
    assert slot.index('d.handed_late') < slot.index('DepthImageViewSlotLocked'), 'a late image must never be given out as a view'
    left = draw[draw.index('bool HandOverResolveLocked('):draw.index('bool TakeImageLocked(')]
    assert '!can && s->depth && kind_on' in left, 'the quarantine and the words rule (kind_on) hold for a late resolve too'
    assert left.index('can = late = true') < left.index('if (!can) {\n    if (d->handed_from')
    writes = draw[draw.index('inline void LeaveInTargetLocked('):draw.index('bool HandOverResolveLocked(')]  # port 1629
    assert 'd->handed_late = late;' in writes and 'LeaveInTargetLocked(s, d, late)' in left, 'every hand-over sets it, late or not'
    # Port 1622: the image a texture has not is found in HeldForTakeLocked, called unless it holds one of its own that fits (then none is
    # made, and no room is asked for); without room it is drawn before the clear.
    held = draw[draw.index('bool HeldForTakeLocked('):draw.index('bool TakeImageLocked(')]
    assert held.index('if (!d.held) {') < held.index('if (d.handed_late && !LateImageRoomLocked(s))\n      return false;') < held.index('MakeDepthImageLocked(s, *image)')
    take = draw[draw.index('bool TakeImageLocked('):]
    take = take[:take.index('\n}\n')]
    front = take[:take.index('return false;')]
    assert 'if ((!d.held || ' in front and '!ImageFitsLocked(*d.held, s))' in front and '!HeldForTakeLocked(d, s))' in front
    assert 'MakeDepthImageLocked' not in take and 'make_shared' not in take, 'an image made without asking for its room'
    assert draw.count('LateImageRoomLocked(') == 2
    assert 'else if (!take || !TakeImageLocked(*d, *surface))\n          MaterialiseLocked(*d, false);' in draw
    assert 'if (taker && !taken) {\n    MaterialiseLocked(*taker, false);' in draw
    assert re.search(r'late_depth \|= \(h\.copy\[i\]\.flags & 7u\) == 4u && h\.copy\[i\]\.dest_texture_va != 0;', queued)


class Model:
    def __init__(self, late, room=True):
        self.late, self.room, self.n = late, room, 0
        self.image = {}  # image id -> content
        self.target = {t: self.new(('start', t)) for t in 'AB'}
        self.tex = {d: dict(own=('none', d), handed=None, held=None, current=False) for d in 'xyz'}
        self.drawn = self.dropped = 0

    def new(self, content):
        self.n += 1
        self.image[self.n] = content
        return self.n

    def materialise(self, d):
        t = self.tex[d]
        if t['handed']:
            t['own'] = self.image[self.target[t['handed']]]
            t['handed'] = None
        elif t['current']:
            t['own'] = self.image[t['held']]
            t['current'] = False
        else:
            return
        self.drawn += 1

    def before_write(self, a, whole):
        holders = [d for d in 'xyz' if self.tex[d]['handed'] == a]
        taker = holders[-1] if whole and holders else None
        for d in holders:
            if d != taker:
                self.materialise(d)
        if taker:
            t = self.tex[taker]
            if t['held'] is None:
                if not self.room:
                    return self.materialise(taker)
                t['held'] = self.new(('never written',))
            self.target[a], t['held'] = t['held'], self.target[a]
            t['handed'], t['current'] = None, True

    def draw(self, a, k):
        self.before_write(a, False)
        self.image[self.target[a]] = ('draw', k, self.image[self.target[a]])

    def clear(self, a, k, whole=True):
        self.before_write(a, whole)
        self.image[self.target[a]] = ('clear', k) if whole else ('part', k, self.image[self.target[a]])

    def resolve(self, a, d):
        t = self.tex[d]
        if t['handed'] or t['current']:
            self.dropped += 1  # this resolve covers the texture: the one that waited is never drawn
        t['handed'], t['current'] = None, False
        if self.late:
            t['handed'] = a
        else:
            t['own'] = self.image[self.target[a]]
            self.drawn += 1

    def read(self, d):
        self.materialise(d)
        return self.tex[d]['own']


def model():
    rng = random.Random(796)
    for _ in range(3000):
        now, late = Model(False), Model(True, room=rng.random() < 0.8)
        for k in range(rng.randrange(5, 60)):
            op, a, d = rng.random(), rng.choice('AB'), rng.choice('xyz')
            if op < .3:
                now.draw(a, k), late.draw(a, k)
            elif op < .45:
                now.clear(a, k), late.clear(a, k)
            elif op < .5:
                now.clear(a, k, False), late.clear(a, k, False)
            elif op < .75:
                now.resolve(a, d), late.resolve(a, d)
            else:
                assert now.read(d) == late.read(d)
        for d in 'xyz':
            assert now.read(d) == late.read(d)
        assert late.drawn <= now.drawn
    # Katamari's frame: the scene's depth is read by the depth of field, the interface's never.
    now, late = Model(False), Model(True)
    for k in range(100):
        for m in (now, late):
            m.draw('A', k), m.resolve('A', 'x'), m.clear('A', k)
            m.read('x')
            m.draw('A', -k), m.resolve('A', 'x'), m.clear('A', -k)
    assert now.drawn == 200 and late.drawn == 100 and late.dropped == 99, (now.drawn, late.drawn, late.dropped)
    assert late.n == 3, 'one image more than the two targets have, whatever the frames'


code()
model()
print('ok')
