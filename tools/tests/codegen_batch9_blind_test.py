"""Does a rule of tools/codegen_batch9.py rewrite a line so that a later rule of the order can no longer read it? (batch 9/10, idea 5521, 27 December 2026: i631b, line 11 of the order, turned
REX_R1( into REX_R1P( in the copies that call nothing; the patterns of i1703, line 29, know REX_R1( only: it found nothing from then on, and nothing said so.)

    python tools/tests/codegen_batch9_blind_test.py                                 small cases (seconds, no tree)
    python tools/tests/codegen_batch9_blind_test.py --tree DIR --copies 12          the order on the text of a tree the step has not run on (DIR/app/generated/hot), its first N copies by size
                                       [--only 8276C9E8,..] [--deep] [--known FILE] [--rules DIR]

What it does. The rules run one after the other, as in the driver (one process, in memory, nothing is written). Behind each rule E the lines it only rewrote are paired, old with new: the same
statement apart from macro names, brackets and .u32 (a rename, or a macro put round something). Then every later rule R is asked: the regular expressions it can reach (its own, its module's, those
in the functions it calls) that find something in the old line and nothing in the new one are blind for E's form.
Not every one of them is a fault: often E has done R's work. --deep settles it by counting: the order is run again without E, and R is named only where it then finds more places.
Exit 1: with --deep, when a pair is found that --known (lines `E R`, # starts a remark) does not hold."""
import argparse
import collections
import importlib.util
import io
import os
import re
import sys
import types

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
NAME = re.compile(r'\b(?:REX|BANJO_HOT|Rex|rex)_?\w*(?=\()')
REG = re.compile(r'(?<![\w.])(?:l_|ll_|t_|m_|rex_fw)?(?:r|f|v|fb)?\d+(?!\w)')


def key(l):
    """the statement without macro names, brackets, .u32 and blanks"""
    l = re.sub(r'\s*//.*$', '', l)
    return re.sub(r'\.u32\b|[()\s]', '', NAME.sub('', l))


def shape(l):
    return re.sub(r'0x[0-9A-Fa-f]+', '0x', REG.sub('#', re.sub(r'\s*//.*$', '', l).strip()))


def rewritten(old, new):
    """[(old line, new line)] of the lines a rule only wrote in another form"""
    a, b = collections.Counter(old.split('\n')), collections.Counter(new.split('\n'))
    gone, come = a - b, b - a
    by = collections.defaultdict(list)
    for l in come:
        if '(' in l and not l.startswith('//'):
            by[key(l)].append(l)
    out = []
    for l in gone:
        k = key(l)
        for m in by.get(k, ())[:1]:
            if k and collections.Counter(NAME.findall(l)) != collections.Counter(NAME.findall(m)):
                out.append((l, m))
    return out


def patterns(fn, seen=None):
    """the regular expressions a function can reach: compiled ones among its globals, and string constants that read like one"""
    seen = set() if seen is None else seen
    if id(fn) in seen or not isinstance(fn, types.FunctionType):
        return {}
    seen.add(id(fn)); P = {}
    codes = [fn.__code__]; names = set(); doc = fn.__doc__
    while codes:
        c = codes.pop(); names |= set(c.co_names)
        for k in c.co_consts:
            if isinstance(k, types.CodeType):
                codes.append(k)
            elif isinstance(k, str) and k != doc and '\\(' in k and re.search(r'REX|BANJO|STORE|LOAD', k):
                try:
                    P[k] = re.compile(k.replace('%s', r'[\w.]+').replace('%d', r'\d+'))
                except (re.error, OverflowError):
                    pass
    for n in names:
        v = fn.__globals__.get(n)
        if isinstance(v, re.Pattern) and re.search(r'REX|BANJO|STORE|LOAD', v.pattern):
            P[v.pattern] = v
        elif isinstance(v, types.FunctionType) and v.__globals__ is fn.__globals__:
            P.update(patterns(v, seen))
        elif isinstance(v, (list, tuple, dict)):
            for x in (v.values() if isinstance(v, dict) else v):
                for y in (x if isinstance(x, (list, tuple)) else (x,)):
                    if isinstance(y, re.Pattern) and re.search(r'REX|BANJO|STORE|LOAD', y.pattern):
                        P[y.pattern] = y
    return P


def blind(P, pairs):
    """[(pattern, old, new)] of the expressions that read the old line and not the new one"""
    out = []
    for t, p in P.items():
        for a, b in pairs:
            if p.search(a) and not p.search(b) and (a.endswith('\r') or not p.search(b + '\r')):
                out.append((t, a, b)); break
    return out


# ------------------------------------------------------------------------------------------------------------------------- on a tree
def driver(tools, rules):
    os.environ['RENUT_CODEGEN_BATCH9_RULES'] = rules
    spec = importlib.util.spec_from_file_location('codegen_batch9', os.path.join(tools, 'codegen_batch9.py')); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def order(st, root, mine, without=(), watch=None):
    """the order in one process, in memory: {rule: places}; watch(rule, module, function, tree) behind each"""
    sys.setrecursionlimit(10000); t = st.Tree(root, mine); mods = {}; guard = st.Guard(); C = {}
    for rule, module, *_ in st.ORDER:
        if rule in without:
            continue
        text, shared, error, files = st._run_rule(t, mods, rule, module, guard)
        if error:
            print('  %s: %s' % (rule, error))
        C[rule] = st.numbers(text)
        if watch:
            watch(rule, mods.get(module), t)
    return C


def on_tree(a):
    st = driver(a.tools, a.rules); root = os.path.abspath(a.tree).replace('\\', '/'); H = st.Tree(root).every()
    want = a.only.split(',') if a.only else None
    H = [p for p in H if want is None or os.path.basename(p)[2:10] in want]; H = sorted(sorted(H, key=lambda p: -os.path.getsize(p))[:a.copies])
    pairs = {}; fns = {}

    def watch(rule, m, t):
        if m is not None:
            f = [v for n, v in vars(m).items() if callable(v) and re.match(r'%s(?:_|$)' % re.escape(rule), n)]
            if f:
                g = f[0]
                fns[rule] = getattr(g, '__wrapped__', g)
        S = {}
        for k, b in t.changed.items():
            if '/generated/hot/' in k and b is not None and t.now[k] != b:
                for x, y in rewritten(b.decode('utf-8'), t.now[k].decode('utf-8')):
                    S.setdefault((shape(x), shape(y)), (x, y))
        if S:
            pairs[rule] = list(S.values())
    full = order(st, root, H, watch=watch)
    names = [l[0] for l in st.ORDER]; found = collections.defaultdict(list); P = {r: patterns(fns[r]) for r in fns}
    for i, e in enumerate(names):
        for r in names[i + 1:]:
            if e in pairs and r in P:
                for x in blind(P[r], pairs[e]):
                    found[e, r].append(x)
    print('%d copies, %d rules; %d rules rewrite lines; %d pairs of rules where the later one reads the old form only' % (len(H), len(names), len(pairs), len(found)))
    known = set()
    if a.known:
        known = {tuple(l.split('#')[0].split()[:2]) for l in open(a.known, encoding='utf-8') if l.split('#')[0].strip()}
    bad = 0
    for e in names:
        R = [r for (x, r) in found if x == e]
        if not R:
            continue
        less = order(st, root, H, without=(e,)) if a.deep else {}
        for r in R:
            if a.deep and less.get(r, 0) <= full.get(r, 0):
                continue
            new = (e, r) not in known; bad += new and a.deep; t, x, y = found[e, r][0]
            print('%s %s -> %s%s\n      reads  %s\n      not    %s\n      by     %s' % ('   ' if new else 'known', e, r, ': %d places, %d without %s' % (full.get(r, 0), less.get(r, 0), e) if a.deep else '', x.strip()[:170], y.strip()[:170], t[:170]), flush=True)
    print('%d pairs that are not known' % bad if a.deep else 'without --deep this only says where to look')
    return 1 if bad else 0


# ------------------------------------------------------------------------------------------------------------------------- small cases
FRAME = re.compile(r'BANJO_HOT_STORE_D_U32\((?:REX_R1\()?(r\d+)\.u32\)?, (-?\d+)')


def _helper(l):
    return FRAME.search(l)


def _reader(l):
    """reads BANJO_HOT_STORE_D_U64\\( only in its docstring"""
    return _helper(l) or re.search(r'^\tr1\.u64 = REX_LOAD_U32\(', l)


def small():
    ok = n = 0

    def say(what, is_):
        nonlocal ok, n
        n += 1; ok += bool(is_)
        if not is_:
            print('  WRONG: ' + what)
    a = '\tBANJO_HOT_STORE_D_U32(REX_R1(r1.u32), -96, r3.u32);'; b = a.replace('REX_R1(', 'REX_R1P('); c = '\tr1.u64 = REX_LOAD_U32(r3.u32);'; d = '\tr1.u64 = REX_VALUE_LOAD(REX_LOAD_U32(r3.u32));'
    P = patterns(_reader); W = rewritten('\n'.join(('x', a, c, 'y')), '\n'.join(('x', b, d, 'y')))
    say('a rename and a macro put round something are pairs', sorted(W) == sorted([(a, b), (c, d)]))
    say('a statement that is another one is no pair', not rewritten(a, a.replace('REX_R1(', 'REX_R1P(').replace('-96', '-92')))
    say('a line that only moved is no pair', not rewritten(a + '\n' + c, c + '\n' + a))
    say('a member\'s and the function\'s own expressions are found, the docstring is not', len(P) == 2)
    say('both are blind for the new forms', len(blind(P, W)) == 2)
    say('an expression that knows both names is not', not blind({'x': re.compile(r'\((?:REX_R1P?\()?r1\.u32')}, [(a, b)]))
    print('small cases: %d of %d' % (ok, n))
    return ok != n


if __name__ == '__main__':
    A = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); T = os.path.dirname(HERE)
    A.add_argument('--tree'); A.add_argument('--copies', type=int, default=12); A.add_argument('--only', default=''); A.add_argument('--deep', action='store_true'); A.add_argument('--known')
    A.add_argument('--tools', default=T); A.add_argument('--rules', default=os.path.join(T, 'batch9'))
    a = A.parse_args(); r = small()
    if a.tree:
        r = on_tree(a) or r
    sys.exit(1 if r else 0)
