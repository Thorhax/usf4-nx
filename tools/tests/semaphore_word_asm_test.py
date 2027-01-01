#!/usr/bin/env python3
"""Port 1462: the exclusive pairs of rex/thread/semaphore_word.h (SemaphoreWord::TryTake and TryGive on the Switch) run
instruction by instruction from the header's own text and compared with the plain form, at every edge of the count, the
maximum and the slow sections; also with the first store-exclusive failing and another thread changing the word meanwhile.

    python tools/tests/semaphore_word_asm_test.py
"""
import itertools
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEXT = open(os.path.join(ROOT, 'sdk/include/rex/thread/semaphore_word.h'), encoding='utf-8').read()
M64 = (1 << 64) - 1
MOST = 0x7FFFFFFF


def lines_of(function):
    body = TEXT[TEXT.index(function):]
    body = body[body.index('asm goto('):body.index(': none);' if 'TryTake' in function else ': refused);')]
    return [s.strip() for s in re.findall(r'"([^"\n]*)\\n"', body)]


def run(code, regs, word, between):
    """The word after it and whether it fell off the end (True) or left by its label. between: the word another thread stores
    before each store-exclusive (None: nothing), used up in order."""
    between = list(between)
    labels, ops = {}, []
    for line in code:
        m = re.match(r'(\d+):\s*(.*)', line)
        if m:
            labels[m[1]] = len(ops)
            line = m[2]
        ops.append(line)
    pc, flags, steps = 0, None, 0

    def value(x):
        x = x.strip()
        if x.startswith('#'):
            return int(x[1:], 0)
        return regs[re.match(r'%[xw]\[(\w+)\]', x)[1]]

    def name(x):
        return re.match(r'%[xw]\[(\w+)\]', x.strip())[1]

    while pc < len(ops):
        steps += 1
        assert steps < 200, 'does not end'
        op, _, rest = ops[pc].partition(' ')
        a = [x.strip() for x in re.split(r',(?![^\[]*\])', rest)]
        pc += 1
        if op == 'ldaxr':
            assert a[1] == '[%[word]]'
            regs[name(a[0])] = word
        elif op == 'stlxr':
            assert a[0].startswith('%w') and a[2] == '[%[word]]'
            change = between.pop(0) if between else None
            if change is None:
                word = regs[name(a[1])]
                regs[name(a[0])] = 0
            else:
                word = change
                regs[name(a[0])] = 1
        elif op == 'add':
            regs[name(a[0])] = (value(a[1]) + value(a[2])) & M64
        elif op == 'sub':
            regs[name(a[0])] = (value(a[1]) - value(a[2])) & M64
        elif op == 'tst':
            flags = ('and', value(a[0]) & value(a[1]))
        elif op == 'cmp':
            flags = ('cmp', value(a[0]), value(a[1]))
        elif op in ('b.ne', 'b.hi'):
            taken = (flags[1] != 0 if flags[0] == 'and' else flags[1] != flags[2]) if op == 'b.ne' else flags[1] > flags[2]
            assert op == 'b.ne' or flags[0] == 'cmp'
            if taken:
                assert a[0].startswith('%l[')
                return word, False
        elif op == 'cbnz':
            if value(a[0]) != 0:
                pc = labels[a[1].rstrip('b')]
        else:
            sys.exit('an instruction this test does not know: ' + op)
    return word, True


def plain_take(word):
    # (port 1677: bits 32..42 slow sections, 43 retired; 44..63 are the blocked threads', who do not keep a unit from anybody)
    if (word & 0xFFFFFFFF) != 0 and (word >> 32) & 0xFFF == 0:
        return word - 1, True
    return word, False


def plain_give(word, n, most):
    if word >> 32:
        return word, 'slow'
    if n > most - (word & 0xFFFFFFFF):
        return word, 'limit'
    return word + n, 'done'


def main():
    take, give = lines_of('inline bool TryTake()'), lines_of('inline Give TryGive(')
    assert len(take) == 6 and len(give) == 6, (take, give)
    counts = [0, 1, 2, 63, 64, MOST - 1, MOST]
    words = counts + [(w << 32) | c for w in (1, 2, 0x7FF, 0x800, 0x801, 0x1000, 0x1800, 0x1FF000, 0x200000, 0x201000, 0xFFFFF000,
                                                             0xFFFFFFFF) for c in counts]
    ways = [[], [None]] + [[w] for w in words] + [[w, v] for w in (0, 1, 1 << 32) for v in (0, 3, (1 << 32) | 1)]
    n_checked = 0
    for word, between in itertools.product(words, ways):
        # Another thread's store counts as the word the pair starts again from, when the first pair got as far as its store.
        want, start = None, word
        for change in between + [None]:
            want = plain_take(start)
            if change is None or not want[1]:
                break
            start = change
        got = run(take, {}, word, between)
        assert got == want, ('take', hex(word), between, got, want)
        n_checked += 1
    for word, most, n, between in itertools.product(words, (1, 2, 64, MOST), (1, 2, 63, MOST - 1, MOST), ways):
        if (word & 0xFFFFFFFF) > most or any(b is not None and (b & 0xFFFFFFFF) > most for b in between):
            continue  # (a count is never above the maximum)
        start = word
        for change in between + [None]:
            want = plain_give(start, n, most)
            if change is None or want[1] != 'done':
                break
            start = change
        regs = {'n': n, 'most': most}
        after, done = run(give, regs, word, between)
        answer = 'done' if done else 'slow' if regs['seen'] >> 32 else 'limit'
        assert (after, answer) == want, ('give', hex(word), n, most, between, after, answer, want)
        if done:
            assert regs['seen'] == start  # *previous
        n_checked += 1
    print('semaphore_word_asm_test: %d cases ok' % n_checked)


if __name__ == '__main__':
    main()
