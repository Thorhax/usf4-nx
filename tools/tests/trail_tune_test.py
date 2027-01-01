#!/usr/bin/env python3
"""tools/trail_tune.py with the real replay (tools/miss_replay.cpp) on a made-up recording: a thread that walks 3,000 objects, anywhere in
memory, by their links, in the same order round after round, and reads five places of each. The plain trail has to find the waiting loads;
--fans (port 787) has to find that one load gets the objects and which places to ask for, turn a rule through that pointer into the fan, keep
a rule it cannot turn, and do better than without.
  python tools/tests/trail_tune_test.py      (devkitPro's clang++)"""
import os
import random
import re
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import prefetch_ahead as pa  # noqa: E402

CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
PLACES = (16, 400, 816, 1200, 1392)
INSNS = ['lwz r31,1500(r31)'] + ['lwz r%d,%d(r31)' % (4 + k, p) for k, p in enumerate(PLACES)] + ['lwz r3,0(r7)', 'lwz r9,0(r8)']
CODE = 'DEFINE_REX_FUNC(sub_82000000) {\n' + ''.join('\t// %s\n\t%s.u64 = REX_LOAD_D_U32(%s.u32, %s);\n' % (
    (i,) + re.match(r'lwz (r\d+),(\d+)\((r\d+)\)', i).group(1, 3, 2)) for i in INSNS) + '}\n'
NAMES = ''.join('%d C:/x/app/generated/a_recomp.0.cpp %d\n' % (k + 1, 2 * k + 3) for k in range(len(INSNS)))
bad = []


def check(name, ok, seen=''):
    print('%-92s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


def recording(path, seed):
    rnd, out = random.Random(seed), []
    objects = [0xA0000000 + 4096 * p + 16 * rnd.randrange(100) for p in rnd.sample(range(90000), 3000)]
    rec = lambda ea, value, site: out.append(struct.pack('<III', ea, value, site | 1 << 24))  # noqa: E731
    for _ in range(5):
        for i, o in enumerate(objects):
            rec(o + 1500, objects[(i + 1) % len(objects)], 1)
            o = objects[(i + 1) % len(objects)]
            for k, p in enumerate(PLACES):
                rec(o + p, 0, 2 + k)
                for q in range(9):
                    rec(0x7000 + 4 * q, 0, 7)
            rec(0xB8000000 + 4 * (i % 64), 0, 8)
    open(path, 'wb').write(b''.join(out))


with tempfile.TemporaryDirectory(prefix='a b') as d:
    env = dict(os.environ, PATH=os.path.dirname(CLANG) + ';' + os.environ['PATH'])
    at = lambda *x: os.path.join(d, *x)  # noqa: E731
    r = subprocess.run([CLANG, '-std=c++23', '-O2', '-static', '-I' + os.path.join(ROOT, 'app', 'src'), '-I' + os.path.join(ROOT, 'sdk', 'include'),
                        os.path.join(ROOT, 'tools', 'miss_replay.cpp'), '-o', at('replay.exe')], capture_output=True, text=True, env=env)
    if r.returncode:
        sys.exit('miss_replay does not compile\n' + r.stderr[:2000])
    recording(at('a.bin'), 1)
    recording(at('b.bin'), 2)
    for sub in ('gen', 'raw'):
        os.mkdir(at(sub))
        open(at(sub, 'a_recomp.0.cpp'), 'w', newline='\n').write(CODE)
    open(at('sites.txt'), 'w').write(NAMES)
    open(at('rules.txt'), 'w').write('# kept\n82000000 lines 16 400f    # by hand\n8200001C ahead 64\n82000004 trail\n82000000 entry 3 64    # port 1520\n')

    def tune(out, *more):
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'trail_tune.py'), at('a.bin'), at('b.bin'), '--sites', at('sites.txt'), '--gen', at('gen'),
                            '--raw', at('raw'), '--replay', at('replay.exe'), '--out', at(out), '--rounds', '1', *more], capture_output=True, text=True)
        check('runs: ' + ' '.join(x for x in more if x.startswith('--')), r.returncode == 0, (r.stdout + r.stderr)[-900:])
        m = re.search(r'thread 1: .*?([+-][\d.]+) % with the trail', r.stdout)
        return (pa.load_rules(at(out)) if r.returncode == 0 else {}), float(m.group(1)) if m else 0.0

    plain, gain = tune('plain.txt')
    check('the trail: loads of the objects', plain and all(k == 'trail' for v in plain.values() for k, _ in v) and set(plain) <= {0x82000000 + 4 * k for k in range(6)}, plain)
    fans, more = tune('fans.txt', '--fans', '2')
    got = [n for v in fans.values() for k, n in v if k == 'fan']
    check('a fan at the load that gets the objects, and nowhere else', [a for a, v in fans.items() if any(k == 'fan' for k, _ in v)] == [0x82000000], fans)
    lines = lambda o, p: {(x + 16 * p) // 64 for x in o}  # noqa: E731
    trails = {a for a, v in fans.items() if any(k == 'trail' for k, _ in v)}
    alone = [PLACES[(a - 0x82000004) // 4] for a in trails if a > 0x82000000]
    check('its places and the trail loads left are the ones that are read', got and all(lines(PLACES, p) <= lines(list(got[0]) + alone, p) for p in range(4)) and
          lines(got[0], 0) <= lines(PLACES + (1500,), 0), (got, alone))
    check('%d trail loads before, %d beside the fan, and no worse: %.1f %% and %.1f %% off the thread' % (len(plain), len(trails), -gain, -more),
          len(trails) < len(plain) - 1 and more <= gain, (gain, more))
    both, _ = tune('both.txt', '--fans', '2', '--rules', at('rules.txt'))
    kinds = {a: sorted(k for k, _ in v) for a, v in both.items()}
    check('an entry rule stays as it stands', '82000000 entry 3 64    # port 1520\n' in open(at('both.txt')).read() if both else False, kinds)
    check('a rule through the pointer became part of the fan', 'fan' in kinds.get(0x82000000, []) and 'lines' not in kinds.get(0x82000000, []), kinds)
    check('a rule that wins nothing is gone, and the file reads back', 0x8200001C not in kinds and open(at('both.txt')).read().startswith('# kept\n'), kinds)
print('FAIL: ' + ', '.join(bad) if bad else 'PASS')
sys.exit(bool(bad))
