#!/usr/bin/env python3
"""tools/trail_posts.py (port 1515) on a recording made here: a load that repeats its neighbour's lines goes, the neighbour stays (never both); one that
comes back to a line within a few thousand words goes, one that comes back after more stays, and so does the only one to name its lines. Its counts
are held against rex::trail's own rule (a line is asked for again after 7 to 8 ticks of 1,024 words)."""
import os, random, struct, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import trail_posts  # noqa: E402
bad = []


def check(ok, what):
    print('%-100s %s' % (what, 'ok' if ok else 'WRONG'))
    if not ok:
        bad.append(what)


def main():
    rng = random.Random(5)
    out = []

    def put(site, line, thread=2, flag=0):
        out.append(struct.pack('<III', line * 64 + 4 * rng.randrange(16), 0, site | flag << 20 | thread << 24))
    for frame in range(3):
        for k in range(12000):
            put(10, 0x2800000 + k)                      # the object
            put(11, 0x2800000 + k)                      # another word of the same line: tells nothing
            put(12, 0x2900000 + k)                      # a line only it names
            if k % 3 == 0:
                put(13, 0x2800000 + max(0, k - 900))    # an object of a moment ago: it was asked for
            if k % 3 == 1:
                put(14, 0x2800000 + (k + 6000) % 12000)  # one of long ago or of later (more than 8,192 words): asked for again
            if k % 5 == 0:
                put(15, 0x2A00000 + k)                  # two loads that name the same lines, the later one alone would do;
                put(16, 0x2A00000 + k)
            put(17, 0x2B00000 + rng.randrange(1 << 18))  # no `trail` load
            put(18, 0x2800000 + k, flag=2)              # the game's own prefetch at a `trail` load's site
            if k % 10 == 0:
                put(12, 0x2C00000 + k, thread=5)        # a thread that is not among the busiest
        for k in range(300):
            put(19, 0x2D00000 + k)                      # a store: a `trail` rule may stand at one
    rules = ''.join('%08X trail    # f lwz r3\r\n' % (0x82000000 + 16 * s) for s in (10, 11, 12, 13, 14, 15, 16, 18, 19)) + '82000120 lines 64\r\n820000A0 ahead 64\r\n'
    with tempfile.TemporaryDirectory() as tmp:
        f = lambda n: os.path.join(tmp, n)  # noqa: E731
        open(f('t.bin'), 'wb').write(b''.join(out))
        open(f('table.txt'), 'w').write('\n'.join('%d %08X' % (s, 0x82000000 + 16 * s) for s in range(10, 20)))
        open(f('rules.txt'), 'w', newline='').write(rules)
        r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'trail_posts.py'), f('t.bin'), '--rules', f('rules.txt'), '--table', f('table.txt'), '--threads', '1',
                            '--out', f('new.txt')], capture_output=True, text=True)
        print(r.stdout.strip() or r.stderr[-600:])
        check(r.returncode == 0, 'it runs')
        new = open(f('new.txt'), newline='').read() if os.path.exists(f('new.txt')) else ''
    kept = {int(l.split()[0], 16) - 0x82000000 >> 4 for l in new.splitlines() if ' trail' in l}
    check(len(kept & {10, 11}) == 1, 'of two loads on one line one stays: %s' % sorted(kept & {10, 11}))
    check(len(kept & {15, 16}) == 1, 'and of the other two: %s' % sorted(kept & {15, 16}))
    check(12 in kept, 'the only load of its lines stays')
    check(13 not in kept, 'a load that comes back to a line at once goes')
    check(14 in kept, 'a load that comes back to a line after more than 8,192 words stays')
    check(19 in kept, 'a store stays')
    check('82000120 lines 64\r\n820000A0 ahead 64\r\n' in new and new.count('\n') == len(kept) + 2, 'the other rules and the line ends as they were')
    # against the follower's own rule, a word at a time
    lines = [rng.randrange(3000) if rng.random() < .7 else rng.randrange(100000) for _ in range(60000)]
    loads = [rng.randrange(4) for _ in lines]
    last, asked = {}, [0] * 4
    for i, (s, l) in enumerate(zip(loads, lines)):
        if l not in last or (i >> 10) - last[l] >= 8:
            last[l] = i >> 10
            asked[s] += 1
    n = trail_posts.count([(loads, lines)], 500)
    check([n[s][1] for s in range(4)] == asked, 'the lines asked for: %s' % asked)
    alone = [0] * 4
    last = {}
    for i, (s, l) in enumerate(zip(loads, lines)):
        if l not in last or (i >> 10) - last[l] >= 8:
            last[l] = i >> 10
            alone[s] += not any(lines[j] == l and loads[j] != s for j in range(i + 1, min(len(lines), i + 501)))
    check([n[s][2] for s in range(4)] == alone, 'and those no other load names within 500 words: %s' % alone)
    print('trail_posts_test: %s' % ('FAILED: ' + '; '.join(bad) if bad else 'OK'))
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
