#!/usr/bin/env python3
"""renut-ultimate (2026-12-15): what a game's prefetches cost it on the console, from a sampled profile.

A prefetch is not free on the Cortex-A57: a core has few buffers for lines on their way in, and a prefetch that finds none free waits for
one, with everything behind it. On the console 6.9 % of the samples of Beautiful Katamari's main thread were at the prefetches themselves and
another 3.7 % at loads made only to find the next one.

READ IT AS A PLACE TO LOOK, NOT AS A GAIN TO HAVE (port 790): giving these prefetches to a helper thread took them away and made that thread 11.7 %
slower, as its loads then waited instead. A sample at a prefetch is also the wait of what stands before it. Only two timed builds say whether a
rule earns its place.

Take a profile of the game at the clocks the players have, with the stack sampler on (docs/hand-and-machine-optimising-guide.md: the file
logs/rex/stacks_profile.flag; `switch_profile_stacks_thread = "Main"` for one thread alone, far more samples), in a busy place, and keep the ELF of
that very build.

  python tools/prefetch_price.py logs/rex/rex_profile.log --elf app/out/switch/renut [--thread Main] [--from-report 3] [--top 15]

Over some 2 %: are the rules of the functions at the top worth it? Leave them out of one build and time both (tools/console_scenes.py).
"""
import argparse
import bisect
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-'
THREAD = re.compile(r'^-- thread (\d+) "([^"]*)": CPU ([\d.]+)%')
PC = re.compile(r'^\s+[\d.]+%\s+pc image\+0x([0-9a-f]+) x(\d+)')
LINE = re.compile(r'^\s*([0-9a-f]+):\t(?:[0-9a-f]{8} \t)?(\S+)(?:\t(.*))?$')


def samples(path, thread, skip):
    """{pc: samples} of the threads whose name has `thread`, without the first `skip` reports"""
    out, now, report = collections.Counter(), False, -1
    for l in open(path, encoding='utf-8', errors='replace'):
        if l.startswith('==== '):
            report, now = report + 1, False
            continue
        m = THREAD.match(l)
        if m:
            now = thread in m.group(2)
            continue
        m = PC.match(l)
        if m and now and report >= skip:
            out[int(m.group(1), 16)] += int(m.group(2))
    return out


def price(code, hits):
    """code: [(pc, mnemonic, operands)] of one function; hits: {pc: samples}. (into the L1, into the L2, at loads made only for a prefetch)"""
    near = far = hop = 0
    for i, (pc, op, args) in enumerate(code):
        n = hits.get(pc, 0)
        if not n:
            continue
        if op in ('prfm', 'prfum'):
            if 'l2' in args:
                far += n
            else:
                near += n
        elif op in ('ldr', 'ldur'):
            m = re.match(r'[wx](\d+),', args)
            if not m:
                continue
            reg, only = {m.group(1)}, False
            for _, op2, args2 in code[i + 1:i + 14]:
                used = set(re.findall(r'(?<![\w#])[wx](\d+)', args2))
                if op2 in ('prfm', 'prfum'):
                    if used & reg:
                        only = True
                    continue
                d = re.match(r'[wx](\d+),', args2)
                rest = set(re.findall(r'(?<![\w#])[wx](\d+)', args2[args2.find(',') + 1:])) if d else used
                if rest & reg:
                    if op2 not in ('rev', 'add', 'mov', 'and'):      # the pointer's own use: not only a prefetch's
                        only = False
                        break
                    reg = reg | {d.group(1)}
                elif d and d.group(1) in reg and op2[0] != 's' and not op2.startswith(('cmp', 'cb', 'tb')):
                    reg = reg - {d.group(1)}
                if op2 in ('b', 'bl', 'blr', 'br', 'ret') or not reg:
                    break
            if only:
                hop += n
    return near, far, hop


def functions(elf, hits, names=''):
    """[(name, code)] of the functions with samples"""
    starts = []
    for l in open(names, errors='replace') if names else subprocess.run([BIN + 'nm', elf], capture_output=True, text=True, errors='replace').stdout.split('\n'):
        m = re.match(r'([0-9a-f]+) (?:[0-9a-f]+ )?[tTwW] (\S+)', l)
        if m:
            starts.append((int(m.group(1), 16), m.group(2)))
    if not starts:
        sys.exit('prefetch_price: %s has no names: the ELF before it is stripped, or --symbols with the output of nm on that one' % (names or elf))
    starts.sort()
    at = [a for a, _ in starts]
    groups = []
    for k in sorted({bisect.bisect_right(at, pc) - 1 for pc in hits}):
        if k < 0:
            continue
        a, b = at[k], next((x for x in at[k + 1:k + 64] if x > at[k]), at[k] + 65536)
        if groups and a - groups[-1][1] < 65536:
            groups[-1][1] = b
            groups[-1][2].append((a, b, starts[k][1]))
        else:
            groups.append([a, b, [(a, b, starts[k][1])]])
    for a, b, inside in groups:
        text = subprocess.run([BIN + 'objdump', '-d', '--start-address=%d' % a, '--stop-address=%d' % b, elf], capture_output=True, text=True, errors='replace').stdout
        code = {}
        for l in text.split('\n'):
            m = LINE.match(l)
            if m:
                code[int(m.group(1), 16)] = (m.group(2), (m.group(3) or '').split('//')[0].strip())
        for x, y, name in inside:
            yield name, [(p,) + code[p] for p in range(x, y, 4) if p in code]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('profile')
    ap.add_argument('--elf', default=os.path.join(ROOT, 'app', 'out', 'switch', 'renut'), help='of the build that ran')
    ap.add_argument('--symbols', default='', help="nm's output, for an ELF that is stripped")
    ap.add_argument('--thread', default='Main', help='a part of its name')
    ap.add_argument('--from-report', type=int, default=3, help='skip the first N ten-second reports (boot, menus)')
    ap.add_argument('--top', type=int, default=15)
    a = ap.parse_args()
    if not os.path.isfile(a.elf):
        sys.exit('prefetch_price: no ELF at %s' % a.elf)
    hits = samples(a.profile, a.thread, a.from_report)
    all_ = sum(hits.values())
    if not all_:
        sys.exit('prefetch_price: no samples of a thread "%s" in %s: was the stack sampler on?' % (a.thread, a.profile))
    rows = sorted(((sum(p), p, name) for name, code in functions(a.elf, hits, a.symbols) for p in [price(code, hits)]), reverse=True)
    near, far, hop = (sum(r[1][k] for r in rows) for k in range(3))
    print('%s: %d samples; at prefetches %.2f %% (into the L1 %.2f, into the L2 %.2f), at loads made only for one %.2f %%' % (
        a.thread, all_, 100 * (near + far) / all_, 100 * near / all_, 100 * far / all_, 100 * hop / all_))
    for total, (n, f, h), name in rows[:a.top]:
        if total * 2000 > all_:
            print('  %5.2f %%  (into the L1 %.2f, into the L2 %.2f, loads %.2f)  %s' % (100 * total / all_, 100 * n / all_, 100 * f / all_, 100 * h / all_, name))
    return 0


if __name__ == '__main__':
    sys.exit(main())
