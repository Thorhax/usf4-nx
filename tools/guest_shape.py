"""guest_shape.py (2026-12-17/18, the redesign table's census; port 908): the shape of a guest load's address, from the guest
instructions of its function as the generated code's comments give them. Used by tools/runahead_rules.py (the run-ahead helper's
rules). Kinds of a register's value:
  chase   a loop-carried value that goes through a load (p = p->next)
  ind     a loop-carried value made of adds / shifts only (an induction variable), or arithmetic with one
  arrptr  a value loaded through an address made of an induction variable (a[i])
  loaded  a value loaded through some other pointer
  callret the result of a call;  arg  the function's argument registers at its entry;  stack  r1;  ctx  r13
  const   an immediate or a global's address;  unknown
"""
import re, json, collections, sys

REG = re.compile(r'^r(\d+)$')
MEM = re.compile(r'^(-?\d+|-?0x[0-9a-fA-F]+)\((r\d+)\)$')
LOADRE = re.compile(r'^l(?:wz|bz|hz|ha|wa|d|fs|fd|v(?:x|lx|rx|ewx|ebx|ehx)(?:128)?|wbrx|hbrx|warx|darx|fiwax)(?:u)?(?:x)?\.?$')
GPRLOAD = re.compile(r'^l(?:wz|bz|hz|ha|wa|d|wbrx|hbrx|warx|darx)(?:u)?(?:x)?\.?$')
NODEST = ('b', 'cmp', 'mt', 'tw', 'td', 'dcb', 'icbi', 'sync', 'lwsync', 'eieio', 'isync', 'nop', 'st')
STU = {'stwu', 'stbu', 'sthu', 'stdu', 'stfsu', 'stfdu', 'stwux', 'stbux', 'sthux', 'stdux', 'stfsux', 'stfdux'}
VOL = [0] + list(range(3, 13))
PRIO = ['chase', 'ind', 'arrptr', 'loaded', 'callret', 'arg', 'stack', 'ctx', 'const', 'unknown']


class Insn:
    __slots__ = ('pc', 'text', 'mn', 'ops', 'kind', 'defs', 'uses', 'target', 'mem')

    def __init__(s, pc, text):
        s.pc, s.text = pc, text
        mn, _, rest = text.partition(' ')
        s.mn = mn
        s.ops = [o.strip() for o in rest.split(',')] if rest.strip() else []
        s.defs, s.uses, s.target, s.mem = [], [], None, None   # mem: (form, base reg or None, disp, index reg or None)
        s.kind = 'op'
        ops = s.ops
        regs = lambda xs: [int(REG.match(o).group(1)) for o in xs if REG.match(o)]
        if mn in ('bl', 'bctrl', 'blrl'):
            s.kind = 'call'
            if mn == 'bl' and ops and ops[0].startswith('0x'): s.target = int(ops[0], 16)
        elif mn in ('blr', 'bctr'):
            s.kind = 'exit'
        elif mn == 'b':
            s.kind = 'jump'; s.target = int(ops[-1], 16) if ops and ops[-1].startswith('0x') else None
        elif mn.startswith('b') and mn not in ('bl',):
            s.kind = 'cond'
            if ops and ops[-1].startswith('0x'): s.target = int(ops[-1], 16)
        elif mn.startswith('st'):
            s.kind = 'store'
            s.mem = parse_mem(ops, mn)
            s.uses = regs(ops)
            if mn in STU and s.mem and s.mem[1] is not None: s.defs = [s.mem[1]]
        elif LOADRE.match(mn):
            s.kind = 'load'
            s.mem = parse_mem(ops, mn)
            if GPRLOAD.match(mn) and ops and REG.match(ops[0]): s.defs = [int(REG.match(ops[0]).group(1))]
            if (mn.endswith('u') or mn.endswith('ux')) and s.mem and s.mem[1] is not None and not mn.startswith('lv'):
                s.defs.append(s.mem[1])
            s.uses = [r for r in (s.mem[1], s.mem[3]) if r is not None] if s.mem else []
        else:
            if not mn.startswith(NODEST) and ops and REG.match(ops[0]):
                s.defs = [int(REG.match(ops[0]).group(1))]
            s.uses = regs(ops[1:])
            if mn.startswith(('rlwimi', 'rldimi')) and s.defs: s.uses.append(s.defs[0])
            if mn.startswith(('mt', 'cmp', 'tw', 'td', 'dcb', 'icbi')): s.uses = regs(ops)
            if mn in ('li', 'lis'): s.uses = []
            if mn in ('addi', 'addis') and len(ops) > 1 and ops[1] == 'r0': s.uses = []


def parse_mem(ops, mn):
    """(form, base reg or None, disp, index reg or None) of a load or store: D form 'v,12(r3)'; X form 'v,r3,r4' (r0 = none)."""
    if len(ops) < 2: return None
    m = MEM.match(ops[1])
    if m:
        b = int(m.group(2)[1:])
        return ('D', None if b == 0 else b, int(m.group(1), 0), None)
    if len(ops) >= 3 and (REG.match(ops[1]) or ops[1] == '0') and REG.match(ops[2]):
        a, b = int(ops[1][1:]) if ops[1] != '0' else 0, int(REG.match(ops[2]).group(1))
        return ('X', None if a == 0 else a, 0, None if b == 0 else b)
    return None


class Func:
    def __init__(s, name, rows, db):
        s.name, s.db = name, db
        s.ins = [Insn(pc, t) for pc, t in rows]
        s.at = {i.pc: k for k, i in enumerate(s.ins)}
        n = len(s.ins)
        s.succ = [[] for _ in range(n)]
        s.pred = [[] for _ in range(n)]
        for k, i in enumerate(s.ins):
            nxt = [k + 1] if k + 1 < n and s.ins[k + 1].pc == i.pc + 4 or (k + 1 < n and i.kind not in ('exit', 'jump')) else []
            if i.kind in ('exit',): nxt = []
            if i.kind == 'jump':
                nxt = []
                if i.target in s.at: nxt = [s.at[i.target]]
            elif i.kind == 'cond':
                nxt = [k + 1] if k + 1 < n else []
                if i.target in s.at: nxt.append(s.at[i.target])
            elif k + 1 < n:
                nxt = [k + 1]
            s.succ[k] = nxt
            for t in nxt: s.pred[t].append(k)
        s.memo = {}

    # --- what a call defines -------------------------------------------------------------------------------
    def call_defs(s, i):
        if i.target is not None and (0x827E5FB0 <= i.target <= 0x827E5FEF or 0x827E6930 <= i.target <= 0x827E699F):
            return set(), set()        # the XDK's register save helpers (__savegprlr_N, __savefpr_N): no register changes
        if i.target is not None:
            f = s.db.get('sub_%08X' % i.target)
            if f and len(f) <= 80 and not any(x[1].startswith(('bl', 'bctrl')) for x in f):
                d = set()
                for pc, t in f:
                    ii = Insn(pc, t); d.update(ii.defs)
                return {r for r in d if r in VOL}, d
        return set(VOL), set(VOL)

    def defines(s, k, reg):
        i = s.ins[k]
        if i.kind == 'call':
            return reg in s.call_defs(i)[0] or (reg in s.call_defs(i)[1] and reg >= 14)
        return reg in i.defs

    def reaching(s, k, reg):
        """The defs of reg that reach instruction k: instruction indexes, -1 = the function's entry, -2 = unknown."""
        key = (k, reg)
        if key in s.memo: return s.memo[key]
        out, seen, stack = set(), set(), list(s.pred[k])
        if not s.pred[k]: out.add(-1 if k == 0 else -2)
        while stack:
            p = stack.pop()
            if p in seen: continue
            seen.add(p)
            if s.defines(p, reg): out.add(p); continue
            if not s.pred[p]: out.add(-1 if p == 0 else -2)
            stack.extend(s.pred[p])
        s.memo[key] = out
        return out

    # --- the sources of a def node ----------------------------------------------------------------------------
    def sources(s, node):
        k, reg = node
        i = s.ins[k]
        if i.kind == 'call': return []
        if i.kind == 'load':
            if i.mem and i.mem[1] is not None and reg == i.mem[1] and not GPRLOAD.match(i.mn) is None and i.defs and reg != i.defs[0]:
                return [(k, i.mem[1], 'self')] if False else s.srcs_of(k, [i.mem[1]])        # an update form's new base
            return s.srcs_of(k, [r for r in (i.mem[1], i.mem[3]) if r is not None] if i.mem else [])
        if i.kind == 'op':
            if i.mn in ('li', 'lis'): return []
            if i.mn in ('addi', 'addis', 'ori', 'oris') and len(i.ops) > 1 and i.ops[1] == 'r0' and i.mn in ('addi', 'addis'): return []
            return s.srcs_of(k, i.uses)
        if i.kind == 'store':
            return s.srcs_of(k, [i.mem[1]] if i.mem and i.mem[1] is not None else [])
        return []

    def srcs_of(s, k, regs):
        out = []
        for r in regs:
            for d in s.reaching(k, r):
                out.append((d, r))
        return out

    # --- kinds ---------------------------------------------------------------------------------------------------
    def kind_of_value(s, k, reg):
        """The kind of the value register reg has when instruction k reads it (set of defs combined by priority)."""
        defs = s.reaching(k, reg)
        kinds = [s.node_kind(d, reg) for d in defs]
        return best(kinds) if kinds else 'unknown'

    def node_kind(s, d, reg):
        if d == -1:
            return 'stack' if reg == 1 else 'ctx' if reg == 13 else 'arg' if (3 <= reg <= 10 or reg >= 14 or reg == 2) else 'arg'
        if d == -2: return 'unknown'
        s.solve((d, reg))
        return s.memo2[(d, reg)]

    memo2 = None

    def solve(s, node):
        if s.memo2 is None: s.memo2 = {}
        if node in s.memo2: return
        # collect the dependency graph reachable from node (bounded)
        graph, order, stack = {}, [], [node]
        while stack:
            n = stack.pop()
            if n in graph: continue
            if n in s.memo2: graph[n] = None; continue
            if len(graph) > 400:
                s.memo2[node] = 'unknown'; return
            srcs = [(d, r) for d, r in s.sources(n) if d >= 0]
            graph[n] = srcs
            stack.extend(x for x in srcs)
        # Tarjan
        idx, low, onst, st, comps, c = {}, {}, set(), [], [], [0]

        def sc(v):
            idx[v] = low[v] = c[0]; c[0] += 1; st.append(v); onst.add(v)
            for w in (graph.get(v) or []):
                if w in s.memo2 and graph.get(w) is None: continue
                if w not in idx: sc(w); low[v] = min(low[v], low[w])
                elif w in onst: low[v] = min(low[v], idx[w])
            if low[v] == idx[v]:
                comp = []
                while True:
                    w = st.pop(); onst.discard(w); comp.append(w)
                    if w == v: break
                comps.append(comp)
        sys.setrecursionlimit(10000)
        for v in list(graph):
            if graph[v] is not None and v not in idx: sc(v)
        for comp in comps:   # dependencies first
            cyc = len(comp) > 1 or comp[0] in (graph[comp[0]] or [])
            if cyc:
                hasload = any(s.ins[n[0]].kind == 'load' for n in comp)
                kd = 'chase' if hasload else 'ind'
                # a cycle through a load whose address is not itself changed by the cycle's other nodes is still a chase
                for n in comp: s.memo2[n] = kd
                continue
            n = comp[0]
            s.memo2[n] = s.eval_node(n)

    def eval_node(s, n):
        k, reg = n
        i = s.ins[k]
        if i.kind == 'call':
            return 'callret' if reg == 3 else 'unknown'
        srcs = s.sources(n)
        kinds = []
        for d, r in srcs:
            kinds.append(s.node_kind(d, r) if d != -2 else 'unknown')
        if i.kind == 'load':
            ba = kinds
            if not ba: return 'loaded'
            b = best(ba)
            if b in ('ind', 'chase') or (i.mem and i.mem[3] is not None and 'ind' in ba): return 'arrptr' if b != 'chase' else 'loaded'
            return 'loaded'
        if not kinds: return 'const'
        return best(kinds)


def best(kinds):
    return min(kinds, key=lambda k: PRIO.index(k))


def shape_of_load(f, k):
    """(shape letter, kind of base, kind of index, base reg, index reg)"""
    i = f.ins[k]
    if i.kind not in ('load', 'store') or not i.mem: return ('?', None, None, None, None)
    form, b, disp, x = i.mem
    kb = f.kind_of_value(k, b) if b is not None else 'const'
    kx = f.kind_of_value(k, x) if x is not None else 'const'
    kk = best([kb, kx])
    # an indexed address with an induction index is strided; chase wins over everything
    if kb == 'chase' or kx == 'chase': letter = 'a'
    elif 'ind' in (kb, kx): letter = 'd'
    elif kk == 'arrptr': letter = 'b'
    elif kk in ('loaded', 'callret', 'arg'): letter = 'c'
    elif kk in ('stack', 'ctx'): letter = 'e'
    else: letter = 'f'
    return (letter, kb, kx, b, x)


def roots(f, k, reg, depth=0, seen=None):
    """The entry registers a value comes from through moves / adds only (not loads): set of (reg) with 'E', plus other root kinds."""
    seen = seen if seen is not None else set()
    out = set()
    for d in f.reaching(k, reg):
        if d == -1: out.add(('E', reg)); continue
        if d == -2: out.add(('U', 0)); continue
        i = f.ins[d]
        if (d, reg) in seen: continue
        seen.add((d, reg))
        if i.kind == 'call': out.add(('call', 0)); continue
        if i.kind == 'load': out.add(('load', d)); continue
        if i.mn in ('mr', 'addi', 'addis', 'ori', 'oris', 'add', 'subf', 'or', 'clrlwi', 'rlwinm', 'extsw', 'mr.'):
            srcs = i.uses if not (i.mn in ('addi', 'addis') and i.ops[1] == 'r0') else []
            if not srcs: out.add(('const', 0))
            for r in srcs: out |= roots(f, d, r, depth + 1, seen)
            continue
        if i.mn in ('li', 'lis'): out.add(('const', 0)); continue
        out.add(('op', d))
    return out


def chain(f, k, reg, depth=0):
    """['loaded', 'loaded', 'arg'...] the kinds of the pointer chain behind a base register (first def of each)."""
    out = []
    seen = set()
    cur_k, cur_reg = k, reg
    while depth < 8:
        defs = f.reaching(cur_k, cur_reg)
        kinds = sorted(((PRIO.index(f.node_kind(d, cur_reg)), d) for d in defs))
        if not kinds: out.append('unknown'); break
        kd, d = kinds[0]
        kind = PRIO[kd]
        out.append(kind)
        if kind != 'loaded' or d < 0: break
        i = f.ins[d]
        if i.kind != 'load' or not i.mem or (d, cur_reg) in seen: break
        seen.add((d, cur_reg))
        nb = i.mem[1] if i.mem[1] is not None else i.mem[3]
        if nb is None: break
        cur_k, cur_reg = d, nb
        depth += 1
    return out


def in_loop(f, k):
    """Is instruction k on a cycle of the control flow graph?"""
    seen, stack = set(), list(f.succ[k])
    while stack:
        p = stack.pop()
        if p == k: return True
        if p in seen: continue
        seen.add(p); stack.extend(f.succ[p])
    return False
