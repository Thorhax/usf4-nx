#!/usr/bin/env python3
"""runahead_rules.py (2026-12-18, port 908): the run-ahead helper's `run` rules for a game (the redesign table's T14;
docs/memory-predictor.md, "The run-ahead helper"), from the shape of its generated code.

A candidate is a guest word load whose address advances by a fixed step a loop round (an array walked by an induction variable)
and whose value is then the base of further loads (an array of pointers): the rule asks for the entries ahead of the loop, read
as pointers, and the lines behind them at the offsets those later loads read. Agent G's T1 finder (Beautiful Katamari's 39 rules
came from it; tools/guest_shape.py is its dataflow).

The helper takes 64 rules at most. With --waits (the output of tools/miss_left.py on the game's miss recordings: the memory
predictor's census, docs/memory-predictor.md "Making a game's rules"), a candidate is ranked by the waits of the loads behind
it; without it, by its loop's size (small loops first). Then on the console: the helper's per-rule lines ("[runahead] rule N ...:
X % found an object") and memory_runahead_auto_drop leave out the rules whose entries are no pointers; time the whole with the
in-run A/B 660 in a build with CMake RENUT_RUNAHEAD_AB_POSTS.

  python tools/runahead_rules.py --gen app/generated [--waits miss_left.txt] [--most 64] [--skip 2] [--count 8] > run_rules.txt
Append its lines to app/src/cpu/hot/prefetch_ahead.txt (one `run` an address; an address may have other rules too).
"""
import argparse, collections, glob, math, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guest_count  # port 1221
import guest_shape as shape
sys.setrecursionlimit(10000)

DEF = re.compile(r'^(?:DEFINE_REX_FUNC\w*|REX_WEAK_FUNC|PPC_FUNC_IMPL)\((?:__imp__)?(\w+)\)|^\[\[[^\]]*\]\].*\b(?:inl_)?(sub_[0-9A-F]{8})\(|^static inline \w+ inl_(sub_[0-9A-F]{8})\(')
LOC = re.compile(r'^loc_([0-9A-F]{8}):')
NOTE = re.compile(r'^\s*// ([a-z][a-z0-9_.]*)(?: (.*))?$')


def insns(gen):
    """{function: [(pc, text)]} of the guest instructions in the generated code's comments (agent G's build_insns.py)."""
    out = {}
    for path in sorted(glob.glob(os.path.join(gen, '*_recomp.*.cpp'))):
        cur, pc, start = None, 0, 0
        for l in open(path, encoding='utf-8', errors='replace'):
            m = DEF.match(l)
            if m:
                f = m.group(1) or m.group(2) or m.group(3)
                if re.search(r'^sub_[0-9A-F]{8}$', f or ''):
                    cur = out.setdefault(f, {})
                    pc = start = int(f[-8:], 16)
                else:
                    cur = None
                continue
            if LOC.match(l):
                pc = start + 4 * guest_count.at_label(l, start, (pc - start) // 4)  # (not our own passes' labels)
                continue
            m = NOTE.match(l)
            if m and cur is not None and m.group(1) not in ('banjo', 'banjo-nx'):
                cur.setdefault(pc, (m.group(1) + ' ' + (m.group(2) or '')).strip())
                pc += 4
    return {k: sorted(v.items()) for k, v in out.items()}


def stab(offs, reach=16, most=6):
    """offsets to ask for so that every footprint offset lies within `reach` bytes of one asked offset (an object lies anywhere in its line)."""
    offs = sorted(set(offs)); out = []
    i = 0
    while i < len(offs) and len(out) < most:
        o = offs[i] + reach
        out.append(o)
        while i < len(offs) and offs[i] <= o + reach: i += 1
    return out


def users(f, k, reg):
    """The memory instructions j that use as base the value defined by instruction k in reg (directly or through mr / addi copies): [(j, disp)]"""
    # forward closure over copies
    defs = {(k, reg): 0}      # (def instruction, reg): added displacement
    frontier = [(k, reg)]
    out = []
    n = len(f.ins)
    for _ in range(3):
        new = []
        for j in range(n):
            ins = f.ins[j]
            if ins.kind in ('load', 'store') and ins.mem and ins.mem[3] is None and ins.mem[1] is not None:
                ds = f.reaching(j, ins.mem[1])
                for (dk, dr), add in defs.items():
                    if dr == ins.mem[1] and dk in ds and len(ds) >= 1:
                        out.append((j, ins.mem[2] + add))
            elif ins.kind == 'op' and ins.mn in ('mr', 'addi') and ins.defs and len(ins.uses) == 1:
                ds = f.reaching(j, ins.uses[0])
                for (dk, dr), add in list(defs.items()):
                    if dr == ins.uses[0] and dk in ds and len(ds) == 1 and (j, ins.defs[0]) not in defs:
                        a = add + (int(ins.ops[2], 0) if ins.mn == 'addi' and len(ins.ops) > 2 else 0)
                        new.append(((j, ins.defs[0]), a))
        for key, a in new: defs[key] = a
        if not new: break
    return sorted(set(out))


def loop_size(f, k):
    """Instructions on the cycles through k (the body of the loop it is in): the instructions that can reach k and be reached from it."""
    fw, st = set(), list(f.succ[k])
    while st:
        p = st.pop()
        if p in fw: continue
        fw.add(p); st.extend(f.succ[p])
    bw, st = set(), list(f.pred[k])
    while st:
        p = st.pop()
        if p in bw: continue
        bw.add(p); st.extend(f.pred[p])
    return len(fw & bw)


def stride_of(f, k, reg, depth=0, memo=None):
    """bytes the value of reg (as read at instruction k) changes by per iteration of its loop, or None."""
    if depth > 6: return None
    defs = f.reaching(k, reg)
    outs = set()
    for d in defs:
        if d < 0: outs.add(0); continue
        i = f.ins[d]
        if f.node_kind(d, reg) not in ('ind', 'const', 'arg', 'loaded', 'stack', 'callret', 'arrptr'): return None
        if i.kind != 'op': outs.add(0 if f.node_kind(d, reg) != 'ind' else None); continue
        mn = i.mn.rstrip('.')
        if mn == 'addi' and i.ops[1] == 'r' + str(reg):
            outs.add(int(i.ops[2], 0)); continue
        if mn in ('mr', 'extsw', 'clrlwi', 'extsh', 'extsb', 'clrldi'):
            outs.add(stride_of(f, d, i.uses[0], depth + 1)); continue
        if mn == 'addi' or mn == 'addis':
            outs.add(stride_of(f, d, i.uses[0], depth + 1) if i.uses else 0); continue
        if mn == 'rlwinm' and len(i.ops) >= 5:
            s_, sh, mb, me = i.uses[0], int(i.ops[2]), int(i.ops[3]), int(i.ops[4])
            if mb == 0 and me == 31 - sh:       # slwi
                v = stride_of(f, d, s_, depth + 1)
                outs.add(None if v is None else v << sh); continue
            outs.add(None); continue
        if mn in ('add', 'subf'):
            a, b = (stride_of(f, d, u, depth + 1) for u in i.uses[:2])
            if a is None or b is None: outs.add(None)
            else: outs.add(a + b if mn == 'add' else b - a)
            continue
        if mn == 'mulli':
            v = stride_of(f, d, i.uses[0], depth + 1); outs.add(None if v is None else v * int(i.ops[2], 0)); continue
        outs.add(0 if f.node_kind(d, reg) in ('const', 'arg', 'loaded', 'stack', 'callret') else None)
    outs.discard(0) if len(outs) > 1 else None
    if len(outs) == 1:
        return outs.pop()
    return None


def t1(f):
    rules = []
    for k, i in enumerate(f.ins):
        if i.kind != 'load' or not i.mem or not i.defs or i.mn not in ('lwz', 'lwzx', 'lwzu') : continue
        r = i.defs[0]
        try:
            if f.node_kind(k, r) != 'arrptr': continue
        except RecursionError: continue
        form, b, disp, x = i.mem
        st = None
        if form == 'D' and b is not None:
            st = stride_of(f, k, b)
        elif form == 'X':
            for q in (b, x):
                if q is not None and f.kind_of_value(k, q) == 'ind':
                    st = stride_of(f, k, q)
        if not st or abs(st) > 256: continue
        us = users(f, k, r)
        offs = [d for j, d in us]
        if not offs: continue
        body = loop_size(f, k)
        D = max(1, min(8, math.ceil(500 / max(10, body))))
        rules.append(dict(kind='array', k=k, pc=i.pc, step=D * st, stride=st, D=D, offs=stab(offs), body=body, users=len(us)))
    return rules



def waits(path):
    """{guest address: % of the waits} from tools/miss_left.py's list "The loads that wait"."""
    out, on = {}, False
    for l in open(path, encoding='utf-8', errors='replace'):
        if l.startswith('The loads that wait'):
            on = True
            continue
        if on:
            m = re.match(r'^\s+([\d.]+)\s+[\d.]+\s+\S+\s+([0-9A-Fa-f]{8})\b', l)
            if m:
                out[int(m.group(2), 16)] = out.get(int(m.group(2), 16), 0.0) + float(m.group(1))
            elif l.strip() == '' and out:
                on = False
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--gen', required=True)
    ap.add_argument('--waits')
    ap.add_argument('--most', type=int, default=64)
    ap.add_argument('--skip', type=int, default=2)
    ap.add_argument('--count', type=int, default=8)
    a = ap.parse_args()
    db = insns(a.gen)
    w = waits(a.waits) if a.waits else {}
    cands = []
    for name, rows in db.items():
        try:
            f = shape.Func(name, rows, db)
            for r in t1(f):
                if r['body'] > 0:       # (0: the load is on no cycle of the function's graph: not in a loop)
                    cands.append((name, f, r))
        except RecursionError:
            continue
    def weight(c):
        name, f, r = c
        us = users(f, r['k'], f.ins[r['k']].defs[0])
        return sum(w.get(f.ins[j].pc, 0.0) for j, _ in us) + w.get(r['pc'], 0.0)
    ranked = sorted(cands, key=lambda c: (-weight(c), c[2]['body'])) if w else sorted(cands, key=lambda c: c[2]['body'])
    seen = set()
    print('# run rules (tools/runahead_rules.py): %d candidates in %d functions; the first %d%s' % (
        len(cands), len({c[0] for c in cands}), a.most, ' by the waits behind them' if w else ' by loop size'))
    n = 0
    for name, f, r in ranked:
        if r['pc'] in seen or n >= a.most:
            continue
        seen.add(r['pc'])
        n += 1
        offs = ' '.join(str(o) for o in r['offs'][:12])
        print('%08X run %d %d %d 1 %s    # %s: an array of pointers, stride %d, loop of %d instructions%s' % (
            r['pc'], r['stride'], a.count, a.skip, offs, name, r['stride'], r['body'],
            (', %.2f %% of the waits behind it' % weight((name, f, r))) if w else ''))


if __name__ == '__main__':
    main()
