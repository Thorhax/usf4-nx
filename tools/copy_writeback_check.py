#!/usr/bin/env python3
"""Port 1240 (2026-12-26): every register a machine copy changes is in the context again at each of its returns.

kanelynch-nx (iqbalriz) met a copy (its sub_82309D78) that returned another r3 than the original: the value it had put in its C++ local
was not written back, and the caller got a callee's. The PC's guard found it only because that function was reached; the Switch has no
guard. This reads the generated copies (app/generated/hot/n_*.h) and checks it for all of them, on every path, without running anything:
a forward data flow over the text of each root copy, a register being either in its local only (after an assignment, or a call of a
member that takes it by reference and assigns it) or in the context too (after `ctx.r = l_r` or `l_r = ctx.r`). At a return only the
registers the guard does not compare (the copy's own kSkip) may be in their local only, and r1 and r13 (they come back to the value they
had). Port 1291's rule 602g (tools/batch9/p602.py) leaves a store out where the context has the value already, often because a member of
the copy has stored it: so a member is followed too (tabletennis-nx, 2026-12-28; before, every register a member assigns counted as
lost behind it, and 175 of Table Tennis' 1,313 copies were named). For each register it takes by reference under its own name: is it in
the context at the member's returns, when it was so on entry and when it was not? Where a member stores to a context register it was not
handed (ctx.r7.u64 = ..), the caller's local of that name is no longer what the context has. Beautiful Katamari: 1,588 copies, 0 (kanelynch-nx's own extra pass, inline_save_rest.py,
which is not in the base, is the suspect there).

  python tools/copy_writeback_check.py [--hot app/generated/hot] [--show N]        exit 1 when a copy leaves a register behind
"""
import argparse
import glob
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
FN = re.compile(r'^(?:\[\[[^\]]*\]\] |BANJO_HOT_\w+ |static |inline )*(?:static )?(?:inline )?void f_(\w+)\((.*)\) \{$')
STOP = re.compile(r'(?:else )?if \(s\.(?:Stopped|Open)\(\)\) return(?:;|(?=\)))')  # (port 2096, rr6-nx: handed to a macro, REX_SKIP_STRCPY(.., if (s.Stopped()) return))
LAB = re.compile(r'^(\w+):')
TOK = re.compile(r'ctx\.(?P<so>\w+)(?:\.u64)? = (?:l_(?P=so)(?:\.u64)?;|x_(?P=so)_;|REX_FRAME_ARG\()'                    # store out
                 r'|l_(?P<si>\w+) = ctx\.(?P=si);'                    # load back
                 r'|\bf_(?P<call>\w+)\(ctx, base, s(?P<args>[^()]*)\)'
                 r'|\bl_(?P<asg>\w+?)(?:\.\w+(?:\[[^\]]*\])?)? (?:[-+|&^]|<<|>>)?=(?!=)'
                 r'|\bgoto (?P<goto>\w+);|\breturn\b[^;]*;|simde_mm_store_\w+\((?:\([^()]*\))?l_(?P<vst>\w+)\.'
                 r'|\bl_(?P<cmp>c?r?\w+)\.compare'
                 r'|\bctx\.(?P<cw>[rfv]\d+)(?:\.\w+(?:\[[^\]]*\])?)? (?:[-+|&^]|<<|>>)?=(?!=)')
KSKIP = re.compile(r'RegSkip kSkip = \{0x(\w+?)u, 0x(\w+?)u, \{0x(\w+?)ull, 0x(\w+?)ull\}, 0x(\w+?)u, (true|false), (true|false)\}')
def parse(path):
    s = open(path, encoding='utf-8', errors='replace').read(); L = s.split('\n'); fns = {}; i = 0
    while i < len(L):
        m = FN.match(L[i])
        if m:
            j = i + 1
            while j < len(L) and L[j] != '}': j += 1
            fns[m.group(1)] = (m.group(2), i + 1, L[i + 1:j]); i = j
        i += 1
    m = KSKIP.search(s); sk = set()
    if m:
        g, f, v0, v1, cr = (int(m.group(k), 16) for k in range(1, 6))
        sk = {'r%d' % n for n in range(32) if g >> n & 1} | {'f%d' % n for n in range(32) if f >> n & 1}
        sk |= {'v%d' % n for n in range(128) if (v0 | v1 << 64) >> n & 1} | {'cr%d' % n for n in range(8) if cr >> n & 1}
        if m.group(6) == 'true': sk.add('ctr')
        if m.group(7) == 'true': sk.add('xer')
    return s, fns, sk
def one(path):
    s, fns, skip = parse(path); root = 'sub_' + os.path.basename(path)[2:-2]; bad = []
    if root not in fns: return path, ['no root'], 0
    refs = {f: re.findall(r'& ?(?:__restrict )?l_(\w+)', a) for f, (a, _, _) in fns.items()}
    # (by their places in the whole list: an argument may be l_, t_ or m_ (a member's own r1) or the context's own register, ctx.r4)
    place = {f: [(m.group(1) if (m := re.search(r'& ?(?:__restrict )?l_(\w+)$', p.strip())) else None) for p in a.split(',')[3:]] for f, (a, _, _) in fns.items()}
    pairs = lambda t: [(p, a.strip()) for p, a in zip(place[t.group('call')], t.group('args').split(',')[1:]) if p]
    asg = {f: set() for f in fns}
    for f, (_, _, b) in fns.items():
        for l in b:
            for t in TOK.finditer(l):
                x = t.group('asg') or t.group('vst') or t.group('cmp') or t.group('si')
                if x: asg[f].add(x)
    ch = True
    while ch:
        ch = False
        for f, (_, _, b) in fns.items():
            for l in b:
                for t in TOK.finditer(l):
                    c = t.group('call')
                    if c in refs and refs[c]:
                        new = {a[2:] for p, a in pairs(t) if p in asg[c] and a.startswith('l_')} - asg[f]
                        if new: asg[f] |= new; ch = True
    memo = {}

    def member(c):
        """(lost at a return when all was in the context on entry, lost when nothing was, context registers it writes itself)"""
        if c not in memo:
            memo[c] = (set(refs[c]), set(refs[c]), set())  # (a member that calls itself: nothing is known)
            memo[c] = (walk(c, frozenset())[0], walk(c, frozenset(refs[c]))[0], writes(c))
        return memo[c]

    def writes(c):
        w = set()
        for l in fns[c][2]:
            for t in TOK.finditer(l):
                if t.group('cw'): w.add(t.group('cw'))
                elif t.group('call') in fns: w |= member(t.group('call'))[2]
        return w - set(refs[c])

    def walk(name, first):
        """(what is in its local only at some return, [(line, registers, text)], returns seen) of one function of the copy"""
        _, at0, b = fns[name]; found = []; rets = 0; gone = set()
        own = set(refs[name]) | {x for l in b for x in re.findall(r'^\s*PPC\w+ l_(\w+)\b', l)}
        lab = {LAB.match(l.strip()).group(1): i for i, l in enumerate(b) if LAB.match(l.strip()) and not l.strip().startswith('default')}
        ins = [None] * (len(b) + 1); ins[0] = first; work = [0]
        while work:
            i = work.pop()
            if i >= len(b):
                if i == len(b) and ins[i]: gone |= ins[i]
                continue
            cur = set(ins[i]); l = STOP.sub('', b[i]); out = []; term = False
            cond = bool(re.match(r'\s*(?:if \(|case |default|\} else|switch)', l))
            for t in TOK.finditer(l):
                g = t.group(0)
                if t.group('so'): cur.discard(t.group('so'))
                elif t.group('si'): cur.discard(t.group('si'))
                elif t.group('goto'):
                    out.append((lab.get(t.group('goto')), frozenset(cur)))
                    if not cond: term = True; break
                    # what follows on the line belongs to the branch taken or not: go on with the state before the block
                    cur = set(ins[i])
                elif g.startswith('return'):
                    rets += 1; gone |= cur; left = {r for r in cur if r not in skip}
                    if left: found.append((at0 + i + 1, tuple(sorted(left)), l.strip()[:150]))
                    if not cond: term = True; break
                    cur = set(ins[i])
                elif t.group('cw'):
                    if t.group('cw') in own: cur.add(t.group('cw'))
                elif t.group('call'):
                    c = t.group('call')
                    if c in fns:
                        lost, kept, wr = member(c)
                        for p, a in pairs(t):
                            if not a.startswith('l_'): continue
                            a = a[2:]
                            if a != p:
                                if p in asg[c]: cur.add(a)
                            elif p in lost or a in cur and p in kept: cur.add(a)
                            else: cur.discard(a)
                        cur |= wr & own
                else: cur.add((t.group('asg') or t.group('vst') or t.group('cmp')))
            if not term: out.append((i + 1, frozenset(cur)))
            for j, st in out:
                if j is None: continue
                n = st if ins[j] is None else ins[j] | st
                if n != ins[j]: ins[j] = n; work.append(j)
        return gone, found, rets

    _, bad, rets = walk(root, frozenset())
    d = {}
    for ln, r, t in bad: d.setdefault(ln, (r, t))
    return path, [(ln, *v) for ln, v in sorted(d.items())], rets
def left(path):
    """[(line, registers, text)] of the root copy's returns that leave a register in its local (r1, r13 aside)."""
    out = []
    for b in one(path)[1]:
        if b != 'no root' and 'REX_SKIP_COPY(' not in b[2]:  # (a macro with a guard's `return` in its arguments)
            r = tuple(x for x in b[1] if x not in ('r1', 'r13'))
            if r:
                out.append((b[0], r, b[2]))
    return path, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hot', default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app', 'generated', 'hot'))
    ap.add_argument('--show', type=int, default=10)
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(a.hot, 'n_*.h')))
    if not files:
        print('copy_writeback_check: no copies in ' + a.hot)
        return 0
    with ProcessPoolExecutor(max(1, min(10, (os.cpu_count() or 2) - 1))) as pool:
        bad = [(p, b) for p, b in pool.map(left, files, chunksize=40) if b]
    print('copy_writeback_check: %d copies, %d leave a register in its local at a return' % (len(files), len(bad)))
    for p, b in bad[:a.show]:
        print('  %s:%d %s: %s' % (os.path.basename(p), b[0][0], ' '.join(b[0][1]), b[0][2]))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
