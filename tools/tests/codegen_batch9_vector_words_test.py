"""tests/codegen_batch9_vector_words_test.py: i5484 and i5485 (batch 10).

    python tools/tests/codegen_batch9_vector_words_test.py          the two rules on a small header and small functions, then this tree's own header if the rules stand in it
    ... --gen A B --header H                                        generated folders, a header
--gen A B: the generated folders without and behind the two rules: REX_SHUF_DONE( ) taken out of B's hot copies gives A's, byte for byte, and the header differs by the two blocks alone.
--header H: the macros out of a header behind the rules, compiled: a word of a vector is the four bytes at four times its number, as a float, as a double and as a word; REX_SHUF_DONE makes no instruction.
RENUT_B9_RULES=<folder>: other rules than tools/batch9."""
import argparse, atexit, contextlib, glob, io, os, re, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.dont_write_bytecode = True
RULES = next((d for d in (os.environ.get('RENUT_B9_RULES'), os.path.join(HERE, '..', 'batch9'), os.path.join(HERE, '..', 'tools', 'batch9'), HERE) if d and os.path.isfile(os.path.join(d, 'q5483.py'))), None)
OWN = os.path.join(HERE, '..', '..', 'app', 'generated')      # this test's own tree, if it stands in tools/tests of one
def rules(root):
    """the ideas of q5483.py, as the runner loads them"""
    G = {'IDEAS': {}, 'HOT': lambda r: sorted(glob.glob(r + '/app/generated/hot/n_*.h')), '__name__': 'rules'}
    with open(os.path.join(RULES, 'q5483.py'), encoding='utf-8') as f: exec(compile(f.read(), 'q5483.py', 'exec'), G)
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
rd = lambda p: open(p, encoding='utf-8', newline='').read()
def out(s):
    n = 0
    while True:
        i = s.find('REX_SHUF_DONE(')
        if i < 0: return s, n
        j = i + 14; d = 1
        while d: d += {'(': 1, ')': -1}.get(s[j], 0); j += 1
        s = s[:i] + s[i + 14:j - 1] + s[j:]; n += 1
def block(s, idea):
    i = s.find('batch 10, idea %s:' % idea)
    if i < 0: return s
    i = s.rfind('\n', 0, i) + 1; d = 0; j = i
    while True:
        k = s.index('\n', j) + 1; l = s[j:k]; d += l.startswith('#if'); d -= l.startswith('#endif'); j = k
        if d == 0: return s[:i] + s[j:]
def compare(A, B):
    """the text behind the rules against the text in front of them: how many faults"""
    bad = 0; n = f = 0; x = sorted(os.path.basename(p) for p in glob.glob(A + '/hot/*')); y = sorted(os.path.basename(p) for p in glob.glob(B + '/hot/*'))
    if x != y: bad += 1; print('FAIL: not the same files')
    for p in x:
        s, k = out(rd(B + '/hot/' + p)); n += k; f += k > 0
        if s != rd(A + '/hot/' + p): bad += 1; print('FAIL: %s is not the old text' % p)
    if block(block(rd(B + '/renut_pch.h'), '5484'), '5485') != rd(A + '/renut_pch.h'): bad += 1; print('FAIL: the header')
    print('%d copies, %d shuffles closed in %d of them, the rest of the text as before: %d wrong' % (len(x), n, f, bad))
    return bad
def compiled(header, cxx):
    """the macros out of a header behind the rules, by the assembly GCC makes of them: how many faults"""
    bad = 0; s = rd(header).replace('\r\n', '\n'); D = [l for l in s.split('\n') if re.match(r'#define (?:REX_LANE_[FU]32_|REX_STACK_(?:LANE|LANE_PLAIN|WORD)\(v, n, old\) \((?:RexSingleToDoubleSharedF|double|REX_LANE)\(REX_LANE_|REX_STACK_WORD\(v, n, old\) \(REX_LANE|REX_SHUF_DONE\(x\) \(\{)', l)]
    assert len(D) == 6, D
    D = [l for l in D]; src = '#include <arm_neon.h>\ntypedef unsigned u32; union V { float f32[4]; u32 u32_[4]; }; union W { float f32[4]; unsigned u32[4]; };\n#define RexSingleToDoubleSharedF(x) double(x)\n' + '\n'.join(D) + '\n'
    for n in range(4): src += 'extern "C" double l%d(const W& w) { return REX_STACK_LANE(w, %d, 0); }\nextern "C" double p%d(const W& w) { return REX_STACK_LANE_PLAIN(w, %d, 0); }\nextern "C" unsigned w%d(const W& w) { return REX_STACK_WORD(w, %d, 0); }\n' % ((n,) * 6)
    src += 'extern "C" float32x4_t same(float32x4_t v) { return REX_SHUF_DONE(v); }\n'
    d = tempfile.mkdtemp(prefix='b9_'); atexit.register(shutil.rmtree, d, True); t = os.path.join(d, 't.cpp'); open(t, 'w').write(src); r = subprocess.run([cxx, '-std=gnu++20', '-O3', '-mcpu=cortex-a57', '-S', '-o', '-', t], capture_output=True, text=True)
    if r.returncode: print(r.stderr[:2000]); return 1
    def body(f): b = r.stdout[r.stdout.index('\n' + f + ':') + 1:]; return [re.sub(r'\s+', ' ', l.strip()) for l in b[:b.index('.size\t' + f)].split('\n')[1:] if l.startswith('\t') and not l.startswith('\t.')]
    n = 0
    for k in range(4):
        at = '[x0]' if not k else '[x0, %d]' % (4 * k)
        for f in 'lpw':
            b = body('%s%d' % (f, k)); n += 1; q = None; lane = None      # the word by its place in memory, or by its lane of the whole vector
            for l in b:
                if re.match(r'ldr [sw]0, ' + re.escape(at) + r'$', l) or k and re.match(r'ldur? [sw]0, ' + re.escape(at) + r'$', l): lane = k
                m = re.match(r'ldr (q\d+), \[x0\]', l); q = m[1][1:] if m else q
                m = re.match(r'(?:mov|dup|umov) [swv]\d+(?:\.4s)?, v(\d+)\.s\[(\d)\]', l)
                if m and m[1] == q: lane = int(m[2])
                if q and re.match(r'fmov w0, s%s' % q, l): lane = 0
                if q and lane is None and re.match(r'fcvt d0, s%s' % q, l): lane = 0
            if lane != k: bad += 1; print('FAIL: %s%d: %s' % (f, k, b))
    if [l for l in body('same') if l] != ['ret']: bad += 1; print('FAIL: REX_SHUF_DONE:', body('same'))
    print('%d reads of a word, REX_SHUF_DONE: %d wrong' % (n, bad))
    return bad
PCH = '''#pragma once
#define REX_STACK_LANES_IN_REGISTER 1
#define REX_STACK_LANE(v, n, old) (RexSingleToDoubleSharedF((v).f32[n]))
#define REX_STACK_LANE_PLAIN(v, n, old) (double((v).f32[n]))
#define REX_STACK_WORD(v, n, old) ((v).u32[n])
#if defined(REX_STACK_LANES_IN_REGISTER)
#define REX_STACK_LANE_R(v, n, old) REX_STACK_LANE(v, n, old)
#define REX_STACK_LANE_PLAIN_R(v, n, old) REX_STACK_LANE_PLAIN(v, n, old)
#define REX_STACK_WORD_R(v, n, old) REX_STACK_WORD(v, n, old)
#else
#define REX_STACK_WORD_R(v, n, old) ((v).u32[n])
#endif
// behind it
'''
LD = lambda v: 'simde_mm_load_si128((simde__m128i*)%s.u8)' % v
SET = lambda v, e: '\tsimde_mm_store_si128((simde__m128i*)%s.u8, %s);\n' % (v, e)
LO = lambda a, b: 'simde_mm_unpacklo_epi32(%s, %s)' % (LD(a), LD(b))
TURN = lambda v, k: 'simde_mm_shuffle_epi32(%s, %s)' % (LD(v), k)
CASES = [      # name, text, shuffles closed
    ('a merge, then two of its words twice', SET('l_v3', LO('l_v1', 'l_v2')) + SET('l_v4', TURN('l_v3', '0x50')), 1),      # x0 x0 y0 y0 of two registers: no single instruction
    ('a merge, then its halves changed round', SET('l_v3', LO('l_v1', 'l_v2')) + SET('l_v4', TURN('l_v3', '0x4E')), 1),
    ('a merge, then a splat (one register is enough)', SET('l_v3', LO('l_v1', 'l_v2')) + SET('l_v4', TURN('l_v3', '0x00')), 0),
    ('a label between', SET('l_v3', LO('l_v1', 'l_v2')) + 'loc_82000010:\n' + SET('l_v4', TURN('l_v3', '0x50')), 0),
    ('another value in between', SET('l_v3', LO('l_v1', 'l_v2')) + '\tl_v3 = l_v5;\n' + SET('l_v4', TURN('l_v3', '0x50')), 0),
    ('read by no shuffle', SET('l_v3', LO('l_v1', 'l_v2')) + SET('l_v4', 'simde_mm_add_epi32(%s, %s)' % (LD('l_v3'), LD('l_v1'))), 0),
    ('two turns of one vector', SET('l_v3', TURN('l_v1', '0x1B')) + SET('l_v4', TURN('l_v3', '0x50')), 0),
]
def small(cxx):
    """the made-up tree: how many faults, and its header behind the rules"""
    C = {'n_820000%02X.h' % n: '// simde_mm_unpack\nvoid f_sub_820000%02X(S& s) {\n\ts.Hit(0);\n%s\tf0.f64 = REX_STACK_LANE(l_v4, 2, 0.0);\n}\n' % (n, t) for n, (_, t, _) in enumerate(CASES)}
    A = tree(PCH, C); B = tree(PCH, C); I = rules(B)[0]; bad = 0; n = quiet(I['i5484_lane_out_of_the_whole_vector'], B); k = quiet(I['i5485_shuffle_of_a_shuffle_kept_apart'], B); q = B + '/app/generated/renut_pch.h'; s = rd(q)
    for j, (name, _, w) in enumerate(CASES):
        x = rd(B + '/app/generated/hot/n_820000%02X.h' % j).count('REX_SHUF_DONE(')
        if x != w: bad += 1; print('FAIL: %s: %d shuffles closed, expected %d' % (name, x, w))
    if n != len(CASES) or k != sum(w for *_, w in CASES): bad += 1; print('FAIL: %d and %d places' % (n, k))
    quiet(I['i5484_lane_out_of_the_whole_vector'], B)
    if rd(q) != s: bad += 1; print('FAIL: the header changes a second time')
    bad += compare(A + '/app/generated', B + '/app/generated'); return bad + (compiled(q, cxx) if cxx else 0)
def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--gen', nargs=2); ap.add_argument('--header'); ap.add_argument('--cxx', default='C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe'); a = ap.parse_args(); bad = 0; left = []
    if a.gen: bad += compare(*a.gen)
    if a.header: bad += compiled(a.header, a.cxx)
    if not a.gen and not a.header:
        cxx = a.cxx if os.path.isfile(a.cxx) or shutil.which(a.cxx) else None; q = OWN + '/renut_pch.h'
        if RULES: bad += small(cxx)
        else: left.append('the made-up cases (no q5483.py)')
        if not cxx: left.append('the reading of the assembly (no devkitA64)')
        if cxx and os.path.isfile(q) and 'REX_LANE_OF_VECTOR' in rd(q) and 'REX_SHUF_DONE' in rd(q): bad += compiled(q, cxx)
        else: left.append("this tree's own header (not generated, or without the rules)")
    print('%s%s' % ('FAILED' if bad else 'OK', '; skipped: ' + '; '.join(left) if left else '')); return int(bool(bad))
if __name__ == '__main__': sys.exit(main())
