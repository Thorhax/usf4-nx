#!/usr/bin/env python3
"""Swap sinking census (2026-12-01; the user: "swap sinking pass that keeps values in raw big-endian form through bitwise
operations, compares and copies across loops and joins"): how many 32-bit guest loads could keep their value in the
memory's byte order (no swap at the load) because every use of it, through copies, joins and loops, is one that works
the same on the swapped bits, and how many of those reach past the load's own block (the compiler folds a load's
swap into a store's within one block already, not across joins and loop edges).

Per function and register: reaching definitions over the function's guest instructions (tools/leaf_dead_stores.py's
parse), the defs that reach a common use joined into webs. A web is raw when:
  - its defs are lwz / lwzx / lwzu / lwzux (the loaded register; lwzu's base register is a separate value), or a copy
    (mr rD,rS / or rD,rS,rS) or a bitwise result (and / or / xor / andc / nor / eqv of raw webs; ori / oris / xori /
    xoris of one: the constant swapped) whose inputs are raw webs;
  - its uses are: stw / stwx / stwu / stwux of it as the value (not as the address), the copies and bitwise forms
    above into raw webs, rlwinm rD,rS,0,mb,me (a mask, no rotation) into a raw web;
  - it is not live into a call, out of the function, or from its entry (no unknown def or use).
Compares are counted apart: a cmpw / cmplw / cmpwi / cmplwi whose only other operand is a raw web or a constant would
need the condition field's later reads to be equality tests only (beq / bne): "eq-only compare" candidates.

  python tools/swap_sink_census.py --gen app/generated [--hot app/config/hot_functions.txt] [--json out/x.json]
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import leaf_dead_stores as lds  # noqa: E402

LOAD32 = {'lwz', 'lwzx', 'lwzu', 'lwzux'}
STORE32 = {'stw', 'stwx', 'stwu', 'stwux'}
BITWISE = {'and', 'or', 'xor', 'andc', 'nor', 'eqv', 'orc', 'nand'}
BITWISE_IMM = {'ori', 'oris', 'xori', 'xoris'}
CMP = {'cmpw', 'cmplw', 'cmpwi', 'cmplwi'}
VOLATILE = [0] + list(range(3, 13))
ARGS = list(range(3, 11))
TAIL = re.compile(r'^(\t+)REX_MUSTTAIL return (\S+)\(ctx, base\);$')
REG = re.compile(r'^r(\d+)$')


def reg(op):
    m = REG.match(op.strip())
    return int(m.group(1)) if m else None


def analyse(lines):
    lines = [TAIL.sub(lambda m: f'{m.group(1)}{m.group(2)}(ctx, base);\n{m.group(1)}return;', l) for l in lines]
    lines = '\n'.join(lines).split('\n')
    nodes = lds.parse_function(lines)
    insts = [lds.COMMENT.match(l).groups() for l in lds.resolve_stubs(lines) if lds.COMMENT.match(l)]
    if len(insts) != len(nodes):
        return None
    n = len(nodes)
    preds = [[] for _ in range(n)]
    for i, nd in enumerate(nodes):
        for s in nd.succ:
            preds[s].append(i)
    block = [0] * n
    b = 0
    for i in range(n):
        if i and (preds[i] != [i - 1] or nodes[i - 1].succ != [i] or nodes[i - 1].call):
            b += 1
        block[i] = b
    ops = [[o.strip() for o in o_.split(',')] if o_.strip() else [] for _, o_ in insts]
    mns = [m.rstrip('.') for m, _ in insts]
    record = [m.endswith('.') for m, _ in insts]
    loaded = {reg(ops[i][0]) for i in range(n) if mns[i] in LOAD32 and ops[i]}
    loaded.discard(None)
    webs = {}      # (reg, frozenset defs) -> info
    res = {'loads': sum(1 for i in range(n) if mns[i] in LOAD32), 'raw_webs': 0, 'raw_loads': 0, 'cross_webs': 0,
           'cross_loads': 0, 'cross_stores': 0, 'local_webs': 0, 'eq_cmp': 0}
    # reaching definitions of each loaded register; def ids: node index, -1 = unknown (entry or a call)
    per_reg = {}
    for r in loaded:
        bit = 1 << r
        gen = [None] * n     # the def at node i, if it writes r
        for i, nd in enumerate(nodes):
            if nd.defn & bit:
                gen[i] = i
            elif nd.call and r in VOLATILE:
                gen[i] = -1
        IN = [None] * n
        OUT = [None] * n
        work = list(range(n))
        while work:
            i = work.pop()
            s = {-1} if i == 0 else set()
            for p in preds[i]:
                if OUT[p]:
                    s |= OUT[p]
            IN[i] = s
            out = {gen[i]} if gen[i] is not None else s
            if out != OUT[i]:
                OUT[i] = out
                work.extend(nodes[i].succ)
        per_reg[r] = (IN, gen)
    # webs: union of defs reaching a common use
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    uses = []   # (reg, node, defs)
    for r, (IN, gen) in per_reg.items():
        bit = 1 << r
        for i, nd in enumerate(nodes):
            read = bool(nd.use & bit) or (nd.call and r in ARGS) or (nd.exit and IN[i] is not None)
            if read and IN[i]:
                d = sorted(IN[i])
                for x in d[1:]:
                    union((r, d[0]), (r, x))
                uses.append((r, i, d))
    EQ_BRANCH = re.compile(r'^b(?:eq|ne)(?:lr|ctr)?[+-]?$')

    def eq_only(i, o):
        """The compare's condition field is read only by beq / bne (and their lr / ctr forms) until written again."""
        field = o[0] if len(o) == 3 else 'cr0'
        if not re.match(r'^cr[0-7]$', field):
            return False
        seen, todo = set(), list(nodes[i].succ)
        while todo:
            j = todo.pop()
            if j in seen:
                continue
            seen.add(j)
            mj, oj = insts[j][0].rstrip('.'), insts[j][1]
            reads_field = field in oj or (field == 'cr0' and mj.startswith('b') and 'cr' not in oj and mj not in ('b', 'bl'))
            if mj.startswith('b') and reads_field:
                if not EQ_BRANCH.match(insts[j][0]):
                    return False
            elif field in oj or mj in ('mfcr', 'mfocrf') or mj.startswith('cr'):
                if re.match(r'^cmp', mj) and oj.split(',')[0].strip() == field:
                    continue          # written again: this path ends
                return False
            if nodes[j].exit or nodes[j].call:
                return False if nodes[j].exit else False
            if re.match(r'^cmp', mj) and (oj.split(',')[0].strip() == field or (field == 'cr0' and len(oj.split(',')) == 2)):
                continue
            if record[j] and field == 'cr0':
                continue
            todo.extend(nodes[j].succ)
        return True

    # a web is raw unless something rules it out
    native = set()
    defs_of = {}
    for r, (IN, gen) in per_reg.items():
        for i in range(n):
            if gen[i] is not None:
                defs_of.setdefault(find((r, gen[i])), []).append((r, gen[i]))
    for key, ds in defs_of.items():
        for r, i in ds:
            if i == -1:
                native.add(key)
                continue
            mn = mns[i]
            if mn in LOAD32 and reg(ops[i][0]) == r:
                continue
            if mn in ('mr',) or (mn in BITWISE | BITWISE_IMM | {'rlwinm'}):
                continue      # checked through its inputs below
            native.add(key)
    links = []   # (dest web, source web): both raw or both native
    use_list = {}
    for r, i, d in uses:
        key = find((r, d[0]))
        use_list.setdefault(key, []).append(i)
        nd = nodes[i]
        mn = mns[i]
        o = ops[i]
        if nd.exit or nd.call or record[i]:
            native.add(key)
            continue
        if mn in STORE32 and reg(o[0]) == r and not any(reg(x.split('(')[-1].rstrip(')')) == r for x in o[1:]):
            continue
        dest = reg(o[0]) if o else None
        if dest is not None and dest in per_reg and per_reg[dest][1][i] == i:
            dkey = find((dest, i))
            if mn == 'mr' or (mn == 'or' and len(o) == 3 and o[1] == o[2]):
                links.append((dkey, key))
                continue
            if mn in BITWISE and len(o) == 3:
                links.append((dkey, key))
                continue
            if mn in BITWISE_IMM:
                links.append((dkey, key))
                continue
            if mn == 'rlwinm' and len(o) == 5 and o[2] == '0':
                links.append((dkey, key))
                continue
        if mn in CMP and eq_only(i, o):
            res['eq_cmp'] += 1
            other = o[2] if len(o) == 3 else None
            orr = reg(other) if other else None
            if orr is not None and orr != r and orr in per_reg and per_reg[orr][0][i]:
                links.append((key, find((orr, sorted(per_reg[orr][0][i])[0]))))
            if orr is None or orr in per_reg:
                continue
        native.add(key)
    changed = True
    while changed:
        changed = False
        for a, b2 in links:
            if (a in native) != (b2 in native):
                native.add(a)
                native.add(b2)
                changed = True
    hot_cross = 0
    for key, ds in defs_of.items():
        if key in native or not any(mns[i] in LOAD32 for _, i in ds if i >= 0):
            continue
        res['raw_webs'] += 1
        lds_ = [i for _, i in ds if i >= 0 and mns[i] in LOAD32]
        res['raw_loads'] += len(lds_)
        us = use_list.get(key, [])
        blocks = {block[i] for _, i in ds if i >= 0} | {block[i] for i in us}
        if len(ds) == 1 and len(blocks) == 1:
            res['local_webs'] += 1
        else:
            res['cross_webs'] += 1
            res['cross_loads'] += len(lds_)
            res['cross_stores'] += sum(1 for i in us if mns[i] in STORE32)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--gen', required=True)
    ap.add_argument('--hot', default=None)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    hot = set()
    if a.hot and os.path.exists(a.hot):
        for line in open(a.hot, encoding='utf-8'):
            m = re.search(r'([0-9A-Fa-f]{8})', line)
            if m:
                hot.add(int(m.group(1), 16))
    total = {}
    total_hot = {}
    per_fn = {}
    for addr, (path, body) in lds.functions(a.gen).items():
        r = analyse(body)
        if not r:
            continue
        for k, v in r.items():
            total[k] = total.get(k, 0) + v
            if addr in hot:
                total_hot[k] = total_hot.get(k, 0) + v
        if r['cross_webs']:
            per_fn[f'{addr:08X}'] = r
    print('swap sinking census (all functions):', total)
    if hot:
        print('swap sinking census (hot functions):', total_hot)
    top = sorted(per_fn.items(), key=lambda kv: -kv[1]['cross_loads'])[:15]
    for name, r in top:
        print(f'  sub_{name}: {r["cross_webs"]} cross-block raw webs, {r["cross_loads"]} loads, {r["cross_stores"]} stores')
    if a.json:
        json.dump({'total': total, 'hot': total_hot, 'functions': per_fn}, open(a.json, 'w'), indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
