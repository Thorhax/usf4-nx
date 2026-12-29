"""The text routines of sdk/src/core/quiet_calls_switch.cpp (game-code ideas 233 and 264), run from their source: the assembly is read
out of the file and each instruction carried out here, on random texts at every distance from a page's end, against what
rex/ppc/byte_loops.h's plain functions give (SkipEqualTextOnPlain, SkipTextPlain, SkipEqualBytesPlain). Every load has to lie on
one of the two texts' own pages. No Switch needed.   python tools/tests/quiet_text_test.py [ROUNDS]"""
import os
import random
import re
import sys

M64, M32 = (1 << 64) - 1, (1 << 32) - 1
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'sdk', 'src', 'core', 'quiet_calls_switch.cpp')


def routine(name):
    text = open(SRC, encoding='utf-8').read()
    body = text[text.index('REX_QUIET_BEGIN("%s")' % name):text.index('REX_QUIET_END("%s")' % name)]
    page = re.search(r'#define REX_QUIET_PAGE\(w, out\)(.*)', text).group(1)
    out = []
    for line in body.split('\n')[1:]:
        m = re.match(r'\s*REX_QUIET_PAGE\("(w\d+)", "(\w+)"\)', line)
        if m:
            line = ''.join(re.findall(r'"([^"]*)"|\b(w|out)\b', page) and
                           [a or {'w': m.group(1), 'out': m.group(2)}[b] for a, b in re.findall(r'"([^"]*)"|\b(w|out)\b', page)])
        else:
            line = ''.join(re.findall(r'"([^"]*)"', line.split('//')[0] if line.strip().startswith('//') else line))
        out += [x.strip() for x in line.split('\\n') if x.strip()]
    return out


def run(code, regs, load):
    """the instructions from the first on; returns the registers and how many ran"""
    r = dict(regs)
    flags = (0, 0)  # what was compared, unsigned
    pc = steps = 0
    val = lambda o: int(o[1:], 0) if o[0] == '#' else r[int(o[1:])] & (M32 if o[0] == 'w' else M64)

    def put(o, v):
        r[int(o[1:])] = v & (M32 if o[0] == 'w' else M64)

    def to(label):
        n, way = label[:-1], label[-1]
        look = range(pc + 1, len(code)) if way == 'f' else range(pc, -1, -1)
        return next(k for k in look if code[k] == n + ':')
    while True:
        c = code[pc]
        steps += not c.endswith(':')
        assert steps < 10000, 'does not end'
        if c.endswith(':'):
            pc += 1
            continue
        mn, _, rest = c.partition(' ')
        o = [x.strip() for x in re.split(r',(?![^\[]*\])', rest)]
        if mn == 'ret':
            return r, steps
        if mn == 'mov':
            put(o[0], val(o[1]))
        elif mn in ('add', 'sub', 'and', 'orr', 'eor', 'bic', 'ands'):
            b = val(o[2])
            if len(o) > 3:
                kind, n = o[3].split()
                b = {'lsr': b >> int(n[1:]), 'lsl': b << int(n[1:])}[kind]
            a = val(o[1])
            v = {'add': a + b, 'sub': a - b, 'and': a & b, 'ands': a & b, 'orr': a | b, 'eor': a ^ b, 'bic': a & ~b}[mn]
            put(o[0], v)
            if mn == 'ands':
                flags = (v & M64, 0)
        elif mn == 'lsr':
            put(o[0], val(o[1]) >> val(o[2]))
        elif mn == 'rbit':
            put(o[0], int(format(val(o[1]), '064b')[::-1], 2))
        elif mn == 'clz':
            put(o[0], 64 - val(o[1]).bit_length())
        elif mn == 'cmp':
            flags = (val(o[0]), val(o[1]))
        elif mn == 'csel':
            assert o[3] == 'lo'
            put(o[0], val(o[1]) if flags[0] < flags[1] else val(o[2]))
        elif mn == 'ldr':
            m = re.fullmatch(r'\[(x\d+)\]', o[1])
            put(o[0], load(val(m.group(1))))
            if len(o) > 2:
                put(m.group(1), val(m.group(1)) + val(o[2]))
        elif mn in ('cbz', 'cbnz'):
            if (val(o[0]) == 0) == (mn == 'cbz'):
                pc = to(o[1])
                continue
        elif mn == 'b' or mn.startswith('b.'):
            a, b = flags
            if mn == 'b' or {'eq': a == b, 'ne': a != b, 'hi': a > b, 'hs': a >= b}[mn[2:]]:
                pc = to(o[0])
                continue
        else:
            raise SystemExit('quiet_text_test: an instruction this test does not know: ' + c)
        pc += 1


def main():
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 30000
    rnd = random.Random(264)
    equal, text, many = routine('RexQuietSkipEqualText'), routine('RexQuietSkipText'), routine('RexQuietSkipEqualBytes')
    base = 0x1800000000
    on_page = lambda p: (p & 0xFFF) <= 0xFF8
    first = [0, 0]
    for k in range(rounds):
        mem = {}
        n = rnd.choice((0, 1, 2, 3, 5, 7, 8, 9, 15, 16, 17, 40))
        same = bytes(rnd.choice(b'abAB\x80\xff\x01') for _ in range(n))
        tail = lambda: bytes(rnd.choice(b'\0\0abz\x80\xff\x01') for _ in range(24)) + b'\0'
        a = base + 0x5000 * rnd.randrange(1, 9) + rnd.choice((rnd.randrange(0x1000), 0xFE0 + rnd.randrange(32)))
        b = base + 0x100000 + 0x5000 * rnd.randrange(1, 9) + rnd.choice((rnd.randrange(0x1000), 0xFE0 + rnd.randrange(32)))
        for p, s in ((a, same + tail()), (b, same + tail())):
            for i, c in enumerate(s):
                mem[p + i] = c
        pages = {p >> 12 for p in mem}

        def load(p):
            assert p >> 12 in pages and (p + 7) >> 12 == p >> 12, 'a load off the texts\' pages: %x' % p
            return int.from_bytes(bytes(mem.get(p + i, 0x55) for i in range(8)), 'little')
        eight = lambda p: [mem.get(p + i, 0x55) for i in range(8)]

        def plain(stop, more=lambda n_: True, two=True):
            n_ = 0
            while more(n_) and on_page(a + n_) and (not two or on_page(b + n_)):
                x, y = eight(a + n_), eight(b + n_)
                hit = next((i for i in range(8) if stop(x[i], y[i])), None)
                if hit is not None:
                    return n_ + hit
                n_ += 8
            return n_
        want = plain(lambda x, y: x != y or x == 0)
        got, steps = run(equal, {0: a, 1: b}, load)
        assert got[0] == want, ('SkipEqualText', k, want, got[0])
        if want < 8 and ((a | b) & 0xFF8) != 0xFF8:
            first[0] += 1
            first[1] += steps
        want = plain(lambda x, y: x == 0, two=False)
        assert run(text, {0: a}, load)[0][0] == want, ('SkipText', k, want)
        most = rnd.choice((0, 1, 3, 7, 8, 9, 20, 64))
        want = min(most, plain(lambda x, y: x != y, lambda n_: n_ < most))
        assert run(many, {0: a, 1: b, 2: most}, load)[0][0] == want, ('SkipEqualBytes', k, want)
    print('quiet_text_test: %d rounds of three routines as the plain functions; a compare away from a page\'s end that stops in the first eight bytes: %.1f '
          'instructions' % (rounds, first[1] / first[0]))


if __name__ == '__main__':
    main()
