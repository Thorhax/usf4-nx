"""tests/codegen_batch9_silent_looks_test.py: i5489 (batch 10).

    python tools/tests/codegen_batch9_silent_looks_test.py          the rule on small functions: where the question of a silent store goes and where it has to stay
    ... --gen A B [--min N]                                         two generated folders
--gen A B: the generated folders without and behind the rule: the only lines that differ are `if (REX_SILENT_D_..(r, d, v)) STORE(r, d, v);` in A and the same store without its question in B: the same register,
displacement and value in question and store (the guest makes that store always). --min N: at least N such lines (default 1).
RENUT_B9_RULES=<folder>: other rules than tools/batch9."""
import argparse, atexit, contextlib, glob, io, os, re, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.dont_write_bytecode = True
RULES = next((d for d in (os.environ.get('RENUT_B9_RULES'), os.path.join(HERE, '..', 'batch9'), os.path.join(HERE, '..', 'tools', 'batch9'), HERE) if d and os.path.isfile(os.path.join(d, 'q5489.py'))), None)
OWN = os.path.join(HERE, '..', '..', 'app', 'generated')      # this test's own tree, if it stands in tools/tests of one
def rules(root):
    """the ideas of q5489.py, as the runner loads them"""
    G = {'IDEAS': {}, 'HOT': lambda r: sorted(glob.glob(r + '/app/generated/hot/n_*.h')), '__name__': 'rules'}
    with open(os.path.join(RULES, 'q5489.py'), encoding='utf-8') as f: exec(compile(f.read(), 'q5489.py', 'exec'), G)
    return G['IDEAS'], G
def tree(header, copies):
    """a made-up tree: its header and its hot copies"""
    r = tempfile.mkdtemp(prefix='b9_'); atexit.register(shutil.rmtree, r, True); os.makedirs(r + '/app/generated/hot')
    for p, t in [('renut_pch.h', header)] + [('hot/' + k, v) for k, v in copies.items()]:
        with open(r + '/app/generated/' + p, 'w', encoding='utf-8', newline='') as f: f.write(t)
    return r
def quiet(f, root):
    """the idea's own line, not printed"""
    o = io.StringIO()
    with contextlib.redirect_stdout(o): f(root)
    return int(re.search(r': (\d+) places', o.getvalue())[1])
rd = lambda p: open(p, encoding='utf-8', newline='').read().split('\n')
Q = re.compile(r'^\tif \(REX_SILENT_D_U(8|16|32|64)\((.*)\)\) (BANJO_HOT_STORE_D_U(8|16|32|64)(?:_C)?\((.*)\);.*)$', re.S)
def compare(A, B, least):
    """the lines that differ are silent stores without their question: how many faults"""
    bad = n = f = 0
    x = sorted(os.path.basename(p) for p in glob.glob(A + '/hot/*')); y = sorted(os.path.basename(p) for p in glob.glob(B + '/hot/*'))
    if x != y: bad += 1; print('FAIL: not the same files')
    for p in x:
        if p not in y: continue
        s, t = rd(A + '/hot/' + p), rd(B + '/hot/' + p)
        if s == t: continue
        f += 1
        if len(s) != len(t): bad += 1; print('FAIL: %s has another number of lines' % p); continue
        for i, (l, m) in enumerate(zip(s, t), 1):
            if l == m: continue
            q = Q.match(l.rstrip('\r')); ok = q and q[1] == q[4] and q[2] == q[5] and m.rstrip('\r') == '\t' + q[3]; n += bool(ok)
            if not ok: bad += 1; print('FAIL: %s:%d\n  %s\n  %s' % (p, i, l[:200], m[:200]))
    h = 'renut_pch.h'
    if os.path.isfile(A + '/' + h) and rd(A + '/' + h) != rd(B + '/' + h): bad += 1; print('FAIL: the header differs')
    if n < least: bad += 1; print('FAIL: only %d places' % n)
    print('%d copies differ, %d stores without their question, %d wrong' % (f, n, bad)); return bad
def look(r, d, w=32): return '\tif (REX_SILENT_D_U%d(REX_RQ(%s), %d, r11.u32)) BANJO_HOT_STORE_D_U%d(REX_RQ(%s), %d, r11.u32);\n' % (w, r, d, w, r, d)
def store(r, d): return '\tBANJO_HOT_STORE_D_U32(REX_RQ(%s), %d, r10.u32);\n' % (r, d)
JMP = '\tcr6.compare<uint32_t>(r10.u32, 0, xer);\n\tif (cr6.eq) goto loc_82000040;\n'; J40 = 'loc_82000040:\n\ts.Hit(2);\n'
NEW = '\tr31.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\n'
CASES = [      # name, text, does the question go?
    ('a store right behind it', look('r31', 24) + store('r31', 28), 1),
    ('a store in front of it', store('r31', 8) + look('r31', 24), 1),
    ('nothing else', look('r31', 24), 0),
    ('another object', look('r31', 24) + store('r30', 28), 0),
    ('32 bytes on', look('r31', 24) + store('r31', 56), 1),
    ('36 bytes on', look('r31', 24) + store('r31', 60), 0),
    ('one on each side, 60 apart', store('r31', 0) + look('r31', 36) + store('r31', 60), 1),
    ('one on each side, 80 apart', store('r31', 0) + look('r31', 40) + store('r31', 80), 0),
    ('the register is loaded anew between them', look('r31', 24) + NEW + store('r31', 28), 0),
    ('the register is loaded anew in front', store('r31', 28) + NEW + look('r31', 24), 0),
    ('behind it on one way only', look('r31', 24) + JMP + store('r31', 28) + J40, 0),
    ('behind it on both ways', look('r31', 24) + JMP + store('r31', 28) + '\tgoto loc_82000050;\n' + J40 + store('r31', 20) + 'loc_82000050:\n\ts.Hit(3);\n', 0),      # (two stores: neither is on every way)
    ('the same store on both ways', look('r31', 24) + JMP + store('r31', 28) + '\tgoto loc_82000050;\n' + J40 + store('r31', 28) + 'loc_82000050:\n\ts.Hit(3);\n', 1),
    ('in front of a branch, the look on one way', store('r31', 28) + JMP + look('r31', 24) + J40, 1),
    ('in a loop, stored on every turn', 'loc_82000040:\n\ts.Hit(1);\n' + look('r31', 24) + store('r31', 20) + JMP, 1),
    ('the other store asks too', look('r31', 24) + look('r31', 28), 0),
    ('eight bytes', look('r31', 24, 64) + store('r31', 16), 1),
]
def small():
    """the made-up functions: how many faults"""
    H = 'namespace banjo::hot::n_%s {\ntemplate <class S>\n[[gnu::always_inline]] static inline void f_sub_%s(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s) {\n\ts.Hit(0);\n'
    C = {}
    for n, (_, t, _) in enumerate(CASES): a = '820000%02X' % n; C['n_%s.h' % a] = H % (a, a) + t + '\t{ ctx.r31 = r31; return; }\n}\n}\n'
    A = tree('', C); B = tree('', C); bad = 0; I = rules(B)[0]; f = I['i5489_no_look_where_the_line_is_written']; n = quiet(f, B); want = sum(w for *_, w in CASES)
    for k, (name, t, w) in enumerate(CASES):
        g = '/app/generated/hot/n_820000%02X.h' % k; x, y = '\n'.join(rd(A + g)), '\n'.join(rd(B + g)); d = x.count('REX_SILENT') - y.count('REX_SILENT')
        if d != w: bad += 1; print('FAIL: %s: %d questions gone, expected %d' % (name, d, w))
    bad += compare(A + '/app/generated', B + '/app/generated', want)
    if n != want or quiet(f, B): bad += 1; print('FAIL: %d places, expected %d, and none a second time' % (n, want))
    print('%d made-up functions: %d wrong' % (len(CASES), bad)); return bad
def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--gen', nargs=2); ap.add_argument('--min', type=int, default=1); a = ap.parse_args(); left = ''
    if a.gen: bad = compare(*a.gen, a.min)
    elif RULES: bad = small(); left = '; skipped: two whole generated folders (--gen A B)'
    else: bad = 0; left = '; skipped: everything (no q5489.py)'
    print(('FAILED' if bad else 'OK') + left); return int(bool(bad))
if __name__ == '__main__': sys.exit(main())
