#!/usr/bin/env python3
"""Port 1671: the exclusive pairs of rex/thread/event_word.h (EventWord::Set, Reset and TryTake on the Switch) run instruction by
instruction from the header's own text and compared with the plain form beside them, at every state; also with the first
store-exclusive failing and another thread changing the word meanwhile. event_word_test.cpp has the rules and the threads.

    python tools/tests/event_word_asm_test.py
"""
import itertools
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEXT = open(os.path.join(ROOT, 'sdk/include/rex/thread/event_word.h'), encoding='utf-8').read()
M64 = (1 << 64) - 1
SIGNAL, MANUAL, CLOSED = 1 << 32, 1 << 33, 1 << 35


def lines_of(function):
    body = TEXT[TEXT.index(function):]
    body = body[body.index('asm goto('):]
    body = body[:body.index(');')]
    return [s.strip() for s in re.findall(r'"([^"\n]*)\\n"', body)]


def run(code, word, between):
    """The word after it and whether it fell off the end (True) or left by its label."""
    between, regs, labels, ops = list(between), {}, {}, []
    for line in code:
        m = re.match(r'(\d+):\s*(.*)', line)
        if m:
            labels[m[1]] = len(ops)
            line = m[2]
        ops.append(line)

    def name(x):
        return re.match(r'%[xw]\[(\w+)\]', x.strip())[1]

    def value(x):
        x = x.strip()
        return int(x[1:], 0) if x.startswith('#') else regs[name(x)]

    pc, zero, steps = 0, None, 0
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
            else:
                word = change
            regs[name(a[0])] = int(change is not None)
        elif op == 'tst':
            zero = (value(a[0]) & value(a[1])) == 0
        elif op == 'orr':
            regs[name(a[0])] = value(a[1]) | value(a[2])
        elif op == 'and':
            regs[name(a[0])] = value(a[1]) & value(a[2])
        elif op == 'lsr':
            regs[name(a[0])] = value(a[1]) >> value(a[2])
        elif op == 'bfi':
            at, n = value(a[2]), value(a[3])
            mask = ((1 << n) - 1) << at
            regs[name(a[0])] = (regs[name(a[0])] & ~mask & M64) | ((value(a[1]) << at) & mask)
        elif op == 'b.ne':
            if not zero:
                return word, False
        elif op in ('tbz', 'tbnz'):
            assert a[2].startswith('%l[')
            if (value(a[0]) >> value(a[1]) & 1) == (op == 'tbnz'):
                return word, False
        elif op == 'cbnz':
            if value(a[0]) != 0:
                pc = labels[a[1].rstrip('b')]
        else:
            sys.exit('an instruction this test does not know: ' + op)
    return word, True


def plain_set(s):  # nobody blocked and open: signalled; everything else is SetSlow's
    return (s, False) if s >> 35 else (s | SIGNAL, True)


def plain_reset(s):
    return (s, False) if s & CLOSED else (s & ~SIGNAL, True)


def plain_take(s):
    if s & (SIGNAL | CLOSED) != SIGNAL:
        return s, False
    return (s if s & MANUAL else s & ~SIGNAL), True


def main():
    words = []
    for gen, sig, man, closed, who in itertools.product((0, 1, 0x7FFFFFFF, 0xFFFFFFFF), (0, SIGNAL), (0, MANUAL), (0, CLOSED),
                                                        ((0, 0), (1, 0), (1, 1), (3, 1), (0x3FFF, 0x3FFF))):
        words.append(gen | sig | man | closed | who[0] << 36 | who[1] << 50)
    checked = 0
    for function, plain, count in (('bool Set(int32_t* wake)', plain_set, 6), ('bool Reset()', plain_reset, 5),
                                   ('bool TryTake()', plain_take, 7)):
        code = lines_of(function)
        assert len(code) == count, (function, code)
        for word in words:
            for between in [[], [None]] + [[w] for w in words] + [[w, v] for w in words[::17] for v in words[::23]]:
                start = word
                for change in between + [None]:
                    want = plain(start)
                    if change is None or not want[1]:
                        break
                    start = change
                got = run(code, word, between)
                assert got == want, (function, hex(word), [b and hex(b) for b in between], got, want)
                checked += 1
    # The plain forms above are the header's: the same tests there.
    for part in ('if (s & kClosed) return false;', 's & ~kSignal', '(s & (kSignal | kClosed)) != kSignal', 'AfterTake(s)',
                 'if (blocked <= grants) return s | kSignal;'):
        assert part in TEXT, part
    print('event_word_asm_test: %d cases ok' % checked)


if __name__ == '__main__':
    main()
