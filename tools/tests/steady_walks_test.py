#!/usr/bin/env python3
"""tools/steady_walks.py (port 1511) on a recording made here: a walk over objects 1,840 bytes apart by their link, a second load that
walks with it, entries 328 bytes apart, and what must not be found: an array of words, a list in no order, another thread's walk."""
import os, random, struct, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, '..', 'steady_walks.py')
bad = []


def check(ok, what):
    print('%-90s %s' % (what, 'ok' if ok else 'WRONG'))
    if not ok:
        bad.append(what)


def main():
    rng = random.Random(3)
    out = []

    def put(site, ea, thread=2, flag=0):
        out.append(struct.pack('<III', ea, 0, site | flag << 20 | thread << 24))
    nodes = [0xA9000000 + 64 * rng.randrange(1 << 16) for _ in range(1500)]
    for frame in range(3):
        for k in range(1500):
            ob = 0xA1000000 + 1840 * k + 1500
            put(10, ob)                                 # the link
            put(11, ob + 8)                             # another field of the same object, the same line or the next
            put(12, ob - 1196, flag=1)                  # a store three lines and more before it
            if k % 10 == 0:
                put(13, ob + 288)                       # one object in ten
            put(10, 0xB8000000 + 4 * rng.randrange(1 << 20), thread=3)  # the same load in another thread, anywhere
            put(19, ob + 5 * 1840 + 900, flag=1)        # a line written five objects early,
            put(20, ob + 900)                           # so that it is there when the walk comes
            put(21, 0xAE000000 + 128 * k)               # a small step, every entry a new line
            put(14, 0xA8000000 + 328 * k)
            put(15, 0xAA000000 + 4 * k)                 # words side by side
            put(16, nodes[k])                           # no order
            put(17, 0xAC000000 + 512 * k, thread=3)     # another thread's
        for k in range(20000):
            put(18, 0xB0000000 + 64 * rng.randrange(1 << 18))  # (what else the thread reads: the walk's lines go cold)
    with tempfile.TemporaryDirectory() as tmp:
        t, table = os.path.join(tmp, 't.bin'), os.path.join(tmp, 'table.txt')
        open(t, 'wb').write(b''.join(out))
        open(table, 'w').write(''.join('%d %08X\n' % (s, 0x82000000 + 4 * s) for s in range(10, 22)))

        def run(*more):
            r = subprocess.run([sys.executable, TOOL, t, '--table', table, '--visits', '1000', '--warm', '20000', *more], capture_output=True, text=True)
            check(r.returncode == 0, 'the tool runs ' + ' '.join(more) + r.stderr[-300:])
            return [l for l in r.stdout.split('\n') if ' run ' in l]
        l = run()
        by = {x.split()[0]: x for x in l}
        walk = by.get('82000028', '') or by.get('8200002C', '')
        check(walk.split()[1:6] == ['run', '1840', '128', '48', '0'], 'the walk by its link, its step the object\'s size: ' + walk[:70])
        off = [int(x) for x in walk.split('#')[0].split()[6:]]
        first = 1500 + (0 if '82000028' in by else 8)
        check(any(abs(first + o - 1504) <= 16 for o in off), 'the line of the link: %s' % off)
        check(any(abs((first + o - 304) % 1840) <= 16 or abs((first + o - 304) % 1840 - 1840) <= 16 for o in off), 'the store\'s line, a whole object on or not')
        check(not any(abs((first + o - 1788) % 1840) <= 16 for o in off), 'not the line of one object in ten')
        check(('82000028' in by) + ('8200002C' in by) == 1 and 'with 82000' in walk, 'the two loads of one walk are one rule')
        check('82000028' in walk, 'the link is of the walk, whatever another thread does with the same load')
        check(by.get('82000038', '').split()[1:3] == ['run', '328'], 'the entries 328 bytes apart')
        check(not any(abs((first + o - 2400) % 1840) <= 16 for o in off), 'not the line that is there already')
        check('82000054' not in by, 'steps of 128 bytes: the processor sees those itself')
        check('82000054' in [x.split()[0] for x in run('--least', '100')], 'unless asked for')
        check('8200003C' not in by, 'words side by side: not a walk over objects')
        check('82000040' not in by, 'a list in no order: none')
        check('82000044' not in by, 'another thread\'s: none')
        check([x.split()[0] for x in run('--thread', '3')] == ['82000044'], 'that thread asked for: its own')
        sys.path.insert(0, os.path.join(HERE, '..'))
        import prefetch_ahead
        rules = os.path.join(tmp, 'rules.txt')
        open(rules, 'w').write('\n'.join(l) + '\n')
        got = prefetch_ahead.load_rules(rules)
        check(sum(len(v) for v in got.values()) == len(l) == 2, 'its lines are rules as they stand: %s %s' % (got, l))
    print('steady_walks_test: ' + ('FAILED: ' + '; '.join(bad) if bad else 'OK'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
