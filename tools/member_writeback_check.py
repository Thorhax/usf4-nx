"""Port 941 (mua2-nx d16a208d, github.com/FurryLilManChild/MUA2-nx, GPL-3.0): an opt-in checker, nothing runs it by itself.

mua2-nx (2026-12-14, after run E's boot crash): a static check of the copies' member write-backs.

A member copy in the context form (`static void f_sub_X(PPCContext& ctx, uint8_t* base, S& s)`) keeps the guest
registers in locals and writes back, at each return, only what localize_native.py decided its callers read (LiveOut,
narrowed by game-code idea 119 to what is live after its call sites in the header). Run E crashed because that
narrowing skipped a member's call of itself. This check does not trust the tool's reasoning: for every call site of a
context-form member in every function of a header (the member itself included), it reads the caller's own C++ lines,
finds the registers the caller reloads from ctx after the call and then reads before writing them (a line-level
liveness over the labels and gotos), and reports each one some return of the member does not write back although the
member changes it.

Conservative by design: a register handed to a by-reference member, read in a line with a branch inside it, or read
by a hand-over before another call counts as read; a write on a line with a branch inside it does not count as a write.
Reports are candidates to read, not proof.

python tools/member_writeback_check.py --guest [app/generated/hot] [out/reg_liveness.json]   (the exact form: use this)
python tools/member_writeback_check.py [app/generated/hot]   (the C++ liveness form: conservative, for reading)

The --guest form takes what is live after each call from the base's guest analysis (the rows idea 119 itself reads),
the member's own calls included, and what differs from ctx at each return from a forward pass over the copy (write-
backs on a branch's edge, by-reference members' own writes). Run it after every post_codegen.py: 0 returns flagged.
2026-12-14, run E's tree: 46 returns in 17 copies (7 members), every one a member that calls itself.
"""
import glob
import os
import re
import sys

SIG = re.compile(r'^(?:BANJO_HOT_ROOT_SPEC |\[\[gnu::always_inline\]\] )?static (?:inline )?void (f_sub_[0-9A-F]{8})'
                 r'\(PPCContext& __restrict ctx, uint8_t\* base, \[\[maybe_unused\]\] S& s(.*)\) \{\s*$')
LOCAL = re.compile(r'\bl_([rfv]\d+)\b')
DECL = re.compile(r'^\t\w+ l_([rfv]\d+) = ctx\.\1;\s*$')
LABEL = re.compile(r'^(loc_[0-9A-F]+):')
GOTO = re.compile(r'\bgoto (loc_[0-9A-F]+);')
STOP = re.compile(r'if \(s\.(?:Stopped|Open)\(\)\) return;')
WB = re.compile(r'\bctx\.([rfv]\d+) = l_\1;')
RELOAD = re.compile(r'\bl_([rfv]\d+) = ctx\.\1;')
DEF = re.compile(r'\bl_([rfv]\d+)(?:\.\w+)?(?:\[[^\]]*\])?\s*(?:[-+*/|&^%]|<<|>>)?=(?!=)')
VSTORE = re.compile(r'simde_mm_store\w*\(\s*\([^)]*\)\s*l_(v\d+)')


def functions(lines):
    out = []
    i = 0
    while i < len(lines):
        m = SIG.match(lines[i])
        if m:
            name, rest = m.group(1), m.group(2)
            j = i + 1
            while j < len(lines) and lines[j] != '}':
                j += 1
            byref = re.findall(r'PPC\w*Register& l_([rfv]\d+)', rest)
            params = re.findall(r'&\s*(\w+)', rest)
            kind = 'root' if lines[i].startswith('BANJO_HOT_ROOT_SPEC') else ('byref' if byref else 'ctx')
            out.append({'name': name, 'kind': kind, 'byref': set(byref), 'params': params, 'start': i + 1, 'body': lines[i + 1:j]})
            i = j
        i += 1
    return out


def use_def(text):
    """(uses, kills): registers read before written in the line; registers the line surely writes."""
    t = STOP.sub('', text)
    uses, defined = set(), set()
    defs_at = {m.start(): m.group(1) for m in DEF.finditer(t)}
    for m in VSTORE.finditer(t):
        defs_at[m.start(1) - 2] = m.group(1)
    for m in LOCAL.finditer(t):
        r = m.group(1)
        if m.start() in defs_at:
            # a compound assignment (l_r3.u64 += ...) reads too
            after = t[m.end():m.end() + 40]
            if re.match(r'(?:\.\w+)?\s*(?:[-+*/|&^%]|<<|>>)=', after) and r not in defined:
                uses.add(r)
            defined.add(r)
        elif r not in defined:
            uses.add(r)
    branchy = bool(re.search(r'\bif \(|\belse\b|\?|\bswitch\b|\bfor \(|\bwhile \(', t))
    return uses, (set() if branchy else defined), t


def terminal(t):
    return bool(re.match(r'^\t(?:\{.*\breturn;\s*\}|return;)\s*$', t))


BYREF_CALL = re.compile(r'\b(f_sub_[0-9A-F]{8})\(ctx, base, s, ([^)]*)\)')


def liveness(fn, entry_live, exit_need):
    """live_out per line. entry_live: {by-reference member: registers it reads on entry}; exit_need: {by-reference
    member: registers live after its call sites} (both grow to a fixpoint in check())."""
    body = fn['body']
    n = len(body)
    labels = {}
    for k, l in enumerate(body):
        m = LABEL.match(l)
        if m:
            labels[m.group(1)] = k
    info = []
    end_uses = exit_need.get(fn['name'], set()) if fn['kind'] == 'byref' else set()
    for k, l in enumerate(body):
        uses, kills, t = use_def(l)
        # a call of a by-reference member reads, of what it is handed, only what it reads on entry
        for m in BYREF_CALL.finditer(t):
            passed = set(LOCAL.findall(m.group(2)))
            if m.group(1) in entry_live:
                uses -= passed - set(LOCAL.findall(BYREF_CALL.sub('', t)))
                uses |= passed & entry_live[m.group(1)]
            kills -= passed
        succ = []
        if terminal(t):
            uses |= end_uses
        else:
            targets = [labels[g] for g in GOTO.findall(t) if g in labels]
            succ.extend(targets)
            unconditional = bool(GOTO.search(t)) and not re.search(r'\bif \(|\belse\b|\?|\bswitch\b', t)
            if not unconditional and k + 1 < n:
                succ.append(k + 1)
            if k + 1 >= n:
                uses |= end_uses
        info.append((uses, kills, succ))
    live_in = [set() for _ in range(n)]
    live_out = [set() for _ in range(n)]
    changed = True
    while changed:
        changed = False
        for k in range(n - 1, -1, -1):
            uses, kills, succ = info[k]
            out = set()
            for s_ in succ:
                out |= live_in[s_]
            new_in = uses | (out - kills)
            if out != live_out[k] or new_in != live_in[k]:
                live_out[k], live_in[k] = out, new_in
                changed = True
    fn['_info'] = info
    return live_out, (live_in[0] if n else set())


def witness(fn, k, reg):
    """The first line (number, text) after line k that reads reg along some path before writing it."""
    info = fn['_info']
    seen = set()
    work = list(info[k][2])
    while work:
        j = work.pop(0)
        if j in seen:
            continue
        seen.add(j)
        uses, kills, succ = info[j]
        if reg in uses:
            return fn['start'] + j + 1, fn['body'][j].strip()
        if reg in kills:
            continue
        work.extend(succ)
    return None, ''


BYREF_WRITES = {}  # {by-reference member: argument positions it may write}, per header (set by set_byref_writes)


def set_byref_writes(fns):
    BYREF_WRITES.clear()
    by = {f['name']: f for f in fns if f['kind'] == 'byref'}
    w = {name: set() for name in by}
    changed = True
    while changed:
        changed = False
        for name, f in by.items():
            pos = {p: i for i, p in enumerate(f['params'])}
            for l in f['body']:
                t = STOP.sub('', l)
                names = set()
                for m in DEF.finditer(t):
                    names.add('l_' + m.group(1))
                for m in VSTORE.finditer(t):
                    names.add('l_' + m.group(1))
                for m in re.finditer(r'\b(t_\w+)(?:\.\w+)?\s*=(?!=)', t):
                    names.add(m.group(1))
                for m in BYREF_CALL.finditer(t):
                    args = [a.strip() for a in m.group(2).split(',')]
                    ww = w.get(m.group(1))
                    for i, a in enumerate(args):
                        if ww is None or i in ww:
                            names.add(a)
                for nm in names:
                    if nm in pos and pos[nm] not in w[name]:
                        w[name].add(pos[nm])
                        changed = True
    BYREF_WRITES.update(w)


SYNC = re.compile(r'\bctx\.([rfv]\d+) = l_\1;|\bl_([rfv]\d+) = ctx\.\2;')


def line_dirty(t, dirty, locals_):
    """The registers whose local differs from ctx after the line, from those before it (in the line's order)."""
    branchy = bool(re.search(r'\bif \(|\belse\b|\?|\bswitch\b', t))
    events = []
    for m in SYNC.finditer(t):
        events.append((m.start(), 'sync', m.group(1) or m.group(2), m.end()))
    sync_spans = [(a, e) for a, _, _, e in events]
    for m in DEF.finditer(t):
        if any(a <= m.start() < e for a, e in sync_spans):
            continue
        events.append((m.start(), 'def', m.group(1), 0))
    for m in VSTORE.finditer(t):
        events.append((m.start(), 'def', m.group(1), 0))
    for m in BYREF_CALL.finditer(t):
        args = [a.strip() for a in m.group(2).split(',')]
        w = BYREF_WRITES.get(m.group(1))
        for i, a in enumerate(args):
            am = re.match(r'^l_([rfv]\d+)$', a)
            if am and (w is None or i in w):
                events.append((m.start(), 'def', am.group(1), 0))
    out = set(dirty)
    for _, kind, r, _ in sorted(events):
        if r not in locals_:
            continue
        if kind == 'def':
            out.add(r)
        elif not branchy:
            out.discard(r)
    return out


def member_drops(fn):
    """[(line, registers whose local differs from ctx on some path to this return and that it does not write back)]."""
    body = fn['body']
    n = len(body)
    locals_ = set()
    for l in body:
        m = DECL.match(l)
        if m:
            locals_.add(m.group(1))
    labels = {}
    for k, l in enumerate(body):
        m = LABEL.match(l)
        if m:
            labels[m.group(1)] = k
    texts = [STOP.sub('', l) for l in body]
    succ = []
    for k, t in enumerate(texts):
        if terminal(t):
            succ.append([])
            continue
        sc = [labels[g] for g in GOTO.findall(t) if g in labels]
        unconditional = bool(GOTO.search(t)) and not re.search(r'\bif \(|\belse\b|\?|\bswitch\b', t)
        if not unconditional and k + 1 < n:
            sc.append(k + 1)
        succ.append(sc)
    din = [None] * n
    din[0] = set()
    work = [0]
    while work:
        k = work.pop()
        out = line_dirty(texts[k], din[k], locals_)
        # `if (cond) { write-backs; goto L; }`: the write-backs are on the edge to L only
        eb = re.match(r'^\tif \(.*?\) \{ (.*)goto (loc_[0-9A-F]+); \}\s*$', texts[k])
        for j in succ[k]:
            o = out
            if eb and j == labels.get(eb.group(2)) and not re.search(r'\bif \(|\belse\b|\?', eb.group(1)):
                o = line_dirty('\t' + eb.group(1), din[k], locals_)
            out_j = o
            if din[j] is None or not out_j <= din[j]:
                din[j] = (din[j] or set()) | out_j
                work.append(j)
    drops = []
    for k, t in enumerate(texts):
        if din[k] is None:
            continue
        if terminal(t) or (re.search(r'\breturn;', t) and not re.search(r'\bf_sub_\w+\(ctx, base, s\)', t)):
            # the line's own statements before its return (its write-backs sync)
            dirty = line_dirty(t, din[k], locals_)
            if dirty:
                drops.append((fn['start'] + k + 1, dirty))
    return drops


def check(path, verbose=False):
    lines = open(path, encoding='utf-8', errors='replace').read().split('\n')
    fns = functions(lines)
    set_byref_writes(fns)
    members = {f['name']: f for f in fns if f['kind'] == 'ctx'}
    found = []
    if not members:
        return found, 0
    drops = {name: member_drops(f) for name, f in members.items()}
    byref = {f['name']: f for f in fns if f['kind'] == 'byref'}
    entry_live = {name: set() for name in byref}
    exit_need = {name: set() for name in byref}
    lives = {}
    for _ in range(50):
        stable = True
        for f in fns:
            lives[f['name']] = liveness(f, entry_live, exit_need)
        for f in fns:
            lo, li = lives[f['name']]
            if f['name'] in byref:
                e = li & f['byref']
                if not e <= entry_live[f['name']]:
                    entry_live[f['name']] |= e
                    stable = False
            for k, l in enumerate(f['body']):
                for m in BYREF_CALL.finditer(l):
                    y = m.group(1)
                    if y in byref:
                        need = lo[k] & set(LOCAL.findall(m.group(2)))
                        if not need <= exit_need[y]:
                            exit_need[y] |= need
                            stable = False
        if stable:
            break
    sites = 0
    for f in fns:
        live_out = lives[f['name']][0]
        for k, l in enumerate(f['body']):
            for m in re.finditer(r'\b(f_sub_[0-9A-F]{8})\(ctx, base, s\)', l):
                x = m.group(1)
                if x not in members or not drops[x]:
                    continue
                sites += 1
                reloaded = set(RELOAD.findall(l[m.end():]))
                for ret_line, d in drops[x]:
                    bad = d & reloaded & live_out[k]
                    if bad:
                        for r in sorted(bad):
                            found.append((os.path.basename(path), x, f['name'], f['start'] + k + 1, ret_line, r,
                                          witness(f, k, r)))
    return found, sites


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    verbose = '--verbose' in sys.argv
    root = args[0] if args else os.path.join('app', 'generated', 'hot')
    total, sites, headers = [], 0, 0
    for p in sorted(glob.glob(os.path.join(root, 'n_*.h'))):
        headers += 1
        f, s = check(p, verbose)
        total += f
        sites += s
    seen = {}
    for h, x, caller, site, ret, r, w in total:
        seen.setdefault((h, x, caller, site, r), w)
    for (h, x, caller, site, r), (wl, wt) in sorted(seen.items()):
        print(f'{h}\t{x}\t{caller}\t{site}\t{r}\t{wl}\t{wt[:220]}')
    print(f'{headers} headers, {sites} call sites of context-form members that leave registers out, '
          f'{len({k[:4] for k in seen})} sites flagged ({len(seen)} registers)')
    return 1 if seen else 0




def bit(reg):
    k = re.match(r'^([rfv])(\d+)$', reg)
    n = int(k.group(2))
    return n if k.group(1) == 'r' else 32 + n if k.group(1) == 'f' else 64 + n


def guest_check(root, liveness_json):
    """The exact form: what the base's own guest analysis (out/reg_liveness.json, the rows localize_native.py's idea 119
    reads) says is live after each call of a context-form member from any function of its header, the member itself
    included, against what each of the member's returns leaves out. No C++ liveness of ours."""
    import json
    data = json.load(open(liveness_json))
    sites = {int(k, 16): [(row[0], int(row[1], 16), int(row[3], 16) if len(row) > 3 else None) for row in rows]
             for k, rows in data['sites'].items()}
    flagged = []
    headers = members_seen = 0
    for p in sorted(glob.glob(os.path.join(root, 'n_*.h'))):
        headers += 1
        lines = open(p, encoding='utf-8', errors='replace').read().split('\n')
        fns = functions(lines)
        set_byref_writes(fns)
        members = {f['name']: f for f in fns if f['kind'] == 'ctx'}
        for x, fx in members.items():
            drops = member_drops(fx)
            if not drops:
                continue
            members_seen += 1
            xa = int(x[6:], 16)
            need, unknown, callers = 0, False, []
            for f in fns:
                if not any(re.search(r'\b' + x + r'\(ctx, base, s\)', l) for l in f['body']):
                    continue
                callers.append(f['name'])
                rows = [r for r in sites.get(int(f['name'][6:], 16), []) if r[1] == xa]
                if not rows:
                    unknown = True
                for _, _, after in rows:
                    if after is None:
                        unknown = True
                    else:
                        need |= after
            if unknown:
                continue  # the tool keeps the member's whole LiveOut then
            for ret_line, d in drops:
                bad = sorted(r for r in d if need >> bit(r) & 1)
                if bad:
                    flagged.append((os.path.basename(p), x, ret_line, bad, callers))
    for h, x, ret, bad, callers in flagged:
        print(f'{h}\t{x}\treturn at line {ret}\tleft out but live after a call: {", ".join(bad)}\tcallers: {", ".join(callers)}')
    print(f'guest form: {headers} headers, {members_seen} narrowed members checked, {len(flagged)} returns flagged')
    return 1 if flagged else 0


if __name__ == '__main__':
    if '--guest' in sys.argv:
        a = [x for x in sys.argv[1:] if not x.startswith('--')]
        sys.exit(guest_check(a[0] if a else os.path.join('app', 'generated', 'hot'),
                             a[1] if len(a) > 1 else os.path.join('out', 'reg_liveness.json')))
    sys.exit(main())
