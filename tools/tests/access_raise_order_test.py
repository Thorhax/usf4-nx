"""A readable answer never outlives the memory it is about (tabletennis-nx, 2026-12-29; the base's port 2092).

    python tools/tests/access_raise_order_test.py

PageAccessChange (sdk/src/system/xmemory.cpp) raises the chunk's and the process's generation around every operation that can take read access;
GuestBytesReadable (draw.cpp) keeps its answers twice: by the chunk's (ReadableMemo) and, over it, by the process's (tt_readable_blocks). The order of
the two raises and of the two reads is taken from the source, and every way the two threads can meet is walked: once the operation is over, no
new question may be answered "readable" for memory that is gone. The other order of the raises must be found wrong."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
src = lambda p: re.sub(r'//[^\n]*', '', open(os.path.join(ROOT, p), encoding='utf-8', errors='replace').read())


def raises():
    t = src('sdk/src/system/xmemory.cpp')
    t = t[t.index('struct PageAccessChange'):]
    t = t[t.index('void Raise()'):]
    t = t[:t.index('~PageAccessChange')]
    at = {'chunk': t.index('RaiseAccessGenerations('), 'process': t.index('g_page_access_generation.fetch_add(')}
    return tuple(sorted(at, key=at.get))


def reads():
    t = src('app/src/renut_engine/gpu/render/draw.cpp')
    t = t[t.index('static bool GuestBytesReadable(const u8 *p, size_t len, bool memo = true) {'):]
    t = t[:t.index('static size_t GuestReadablePrefix')]
    at = {'process': t.index('g_page_access_generation.load('), 'chunk': t.index('access_generation_for(')}
    return tuple(sorted(at, key=at.get))


def walk(raise_order, read_order, asks=3):
    """the number of states seen, and a way to a wrong answer or None"""
    op = [*raise_order, 'change', *raise_order]
    # op's step; reader's asks left, its step, did it begin after the end; generations; is it readable; the two kept answers; the reader's two values
    start = (0, asks, 0, False, 1, 1, True, 0, 0, 0, 0)
    seen, todo = {start: None}, [start]
    while todo:
        s = todo.pop()
        o, left, r, late, process, chunk, there, block, memo, rp, rc = s
        out = []
        if o < len(op):
            w = op[o]
            out.append((w, (o + 1, left, r, late, process + (w == 'process'), chunk + (w == 'chunk'), there and w != 'change', block, memo, rp, rc)))
        if left:
            if r < 2:  # the two generations, in the source's order ('late': the question began when the operation was over)
                w = read_order[r]
                late2 = o == len(op) if r == 0 else late
                out.append(('read ' + w, (o, left, r + 1, late2, process, chunk, there, block, memo, process if w == 'process' else rp, chunk if w == 'chunk' else rc)))
            else:  # the kept answers, then the heap's own (under its mutex: one step)
                yes = block == rp or memo == rc or there
                if yes and late and not there:
                    way = ['WRONG: "readable" after it is gone']
                    while s:
                        if seen[s] is None: break
                        w, s = seen[s]
                        way.append(w)
                    return len(seen), way[::-1]
                keeps = (rp, memo if block == rp else rc) if yes else (block, memo)
                out.append(('answer %s' % yes, (o, left - 1, 0, False, process, chunk, there, *keeps, 0, 0)))
        for w, n in out:
            if n not in seen:
                seen[n] = (w, s)
                todo.append(n)
    return len(seen), None


if __name__ == '__main__':
    a, b = raises(), reads()
    states, wrong = walk(a, b)
    print('raised: %s; read: %s; %d states' % (' then '.join(a), ' then '.join(b), states))
    bad = 0
    if wrong:
        print('WRONG', ' -> '.join(wrong)); bad += 1
    if walk(('process', 'chunk'), ('process', 'chunk'))[1] is None:
        print('WRONG the old order of the raises is not found wrong'); bad += 1
    print('access_raise_order_test: %s' % ('FAIL' if bad else 'ok'))
    sys.exit(bool(bad))
