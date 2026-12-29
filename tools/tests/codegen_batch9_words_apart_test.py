#!/usr/bin/env python3
"""Test of i5490 (tools/batch9/q5490.py): two word loads stay two where one of the words was stored alone a moment ago.

  python tools/tests/codegen_batch9_words_apart_test.py            made-up functions; with devkitA64 also what GCC makes of the two forms
  python tools/tests/codegen_batch9_words_apart_test.py --gen A B  two whole texts, A without and B with the rule: only such lines differ, and each changed statement reads the same words into the same registers

The statements before and after are run on random memory; the places are asked of a second, plain walk over the text's own jumps."""
import collections, glob, importlib.util, os, random, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
def rules():
    for p in (os.environ.get('RENUT_B9_RULES', ''), HERE + '/../batch9', HERE + '/../tools/batch9', HERE):
        if p and os.path.isfile(p + '/q5490.py'): return p + '/q5490.py'
    sys.exit('q5490.py not found')
def module(root):
    sp = importlib.util.spec_from_file_location('q5490', rules()); m = importlib.util.module_from_spec(sp); m.IDEAS = {}
    m.HOT = lambda r: sorted(glob.glob(r + '/app/generated/hot/n_*.h')); m.EVERY = m.HOT; sp.loader.exec_module(m); return m
BAD = []
def check(ok, what):
    if not ok: BAD.append(what); print('FAIL', what)
W2 = '\t{ const u64 rex_w2_ = REX_LOAD_D_U64(REX_RQ(%s), %d); %s.u64 = rex_w2_ >> 32; %s.u64 = (u32)rex_w2_; }  // batch 9: two words'
WW = '\t{ const u32 rex_wa_ = REX_LOAD_D_U32(REX_RQ(%s), %d), rex_wb_ = REX_LOAD_D_U32(REX_RQ(%s), %d); %s.u64 = rex_wa_; %s.u64 = REX_VALUE_LOAD(rex_wb_); }'
w2 = lambda b='r31', d=8, x='l_r4', y='l_r5': W2 % (b, d, x, y)
ww = lambda b='r31', d=8, x='l_r4', y='l_r5': WW % (b, d, b, d + 4, x, y)
st = lambda d, k='U32', b='r31', c='': '\tBANJO_HOT_STORE_D_%s%s(REX_RQ(%s), %d, r11.u32);' % (k, c, b, d)
idle = lambda n: ['\tr%d.u64 = r11.u64 + %d;' % (20 + k % 4, k) for k in range(n)]
jump = lambda l, c='cr6.eq': '\tif (%s) goto %s;' % (c, l)
# name, the lines, how many statements must change
CASES = [
 ('the first word stored', [st(8), w2()], 1), ('the second word stored', [st(12), ww()], 1), ('a store with a card', [st(8, c='_C'), ww()], 1), ('a single stored', [st(12, 'F32BE'), w2()], 1),
 ('a half of a word stored', [st(10, 'U16'), ww()], 1), ('a byte stored', [st(15, 'U8'), ww()], 1), ('nothing stored', idle(3) + [ww()], 0), ('another object', [st(8, b='r30'), ww()], 0),
 ('the word in front', [st(4), ww()], 0), ('the word behind', [st(16), ww()], 0), ('a doubleword over both', [st(8, 'U64'), ww()], 0), ('a word, then a doubleword over both', [st(8), st(8, 'F64BE'), ww()], 0),
 ('a doubleword over the first and what lies in front', [st(4, 'U64'), ww()], 1), ('both words, side by side', [st(8), st(12), ww()], 0), ('both words, the other way', [st(12), st(8), w2()], 0),
 ('both words, far apart', [st(8)] + idle(6) + [st(12), ww()], 1), ('the same word twice', [st(8), st(8), ww()], 1), ('at the end of the window', [st(8)] + idle(13) + [ww()], 1), ('behind the window', [st(8)] + idle(14) + [ww()], 0),
 ('lines that do nothing do not count', [st(8)] + ['\t// (batch 9: gone)', '', '\ts.Hit(4);', '\tif (s.Stopped()) return;'] * 5 + idle(10) + [ww()], 1),
 ('the pointer changes', [st(8), '\tr31.u64 = r31.u32 + 8;', ww()], 0), ('the pointer changes in front', ['\tr31.u64 = r31.u32 + 8;', st(8), ww()], 1), ('a call between', [st(8), '\t{ f_sub_82000100(ctx, base, s); if (s.Stopped()) return; }', ww()], 0),
 ('round the loop', ['loc_1:', '\ts.Hit(2);', ww(), st(8), jump('loc_1')], 1), ('round the loop, too long', ['loc_1:', ww()] + idle(14) + [st(8)] + idle(1) + [jump('loc_1')], 1),
 ('round the loop, really too long', ['loc_1:', ww(), st(8)] + idle(15) + [jump('loc_1')], 0), ('on one of two ways', [jump('loc_2'), st(12), 'loc_2:', ww()], 1), ('on the way that leaves', [jump('loc_2'), st(12), '\treturn;', 'loc_2:', ww()], 0),
 ('one word before the fork, one on an arm', [st(8), jump('loc_2')] + idle(3) + [st(12), 'loc_2:', ww()], 1), ('two statements', [st(8), ww(), st(24), w2(d=20)], 2), ('without a pointer in a register', [st(8), '\t{ const u32 rex_wa_ = REX_LOAD_D_U32(REX_RQ(r31), 8), rex_wb_ = REX_LOAD_D_U32(REX_RQ(r31), 16); l_r4.u64 = rex_wa_; l_r5.u64 = rex_wb_; }'], 0),
 ('the loaded word is the pointer', [st(8), ww(x='r31', y='l_r4')], 1), ('r1 of the frame', [st(80, b='ll_r1'), ww(b='ll_r1', d=80)], 1)]
HEADER = '#define REX_LOAD_D_U32(r, d) __builtin_bswap32(*(u32*)REX_ADDR_D(r, d))\n#define REX_LOAD_D_U64(r, d) __builtin_bswap64(*(u64*)REX_ADDR_D(r, d))\n'
def tree(root, bodies, crlf=False):
    os.makedirs(root + '/app/generated/hot'); nl = '\r\n' if crlf else '\n'
    for n, L in bodies: open(root + '/app/generated/hot/n_%08X.h' % n, 'w', encoding='utf-8', newline='').write(nl.join(['template <class S> static void f_sub_%08X(PPCContext& __restrict ctx, u8* base, S& s, PPCRegister& r11) {' % n] + L + ['\treturn;', '}', '']))
    open(root + '/app/generated/renut_pch.h', 'w', encoding='utf-8', newline='').write(HEADER.replace('\n', nl))
def text(root): return {os.path.basename(p): open(p, encoding='utf-8', newline='').read() for p in glob.glob(root + '/app/generated/hot/n_*.h') + [root + '/app/generated/renut_pch.h']}
REG = r'(?:l_|ll_|m_|t_|ctx\.)?r\d+'
def effect(l, mem, regs):
    """runs one merged statement: the registers afterwards, or None when the line is none"""
    m = re.match(r'^\t\{ const u(?:32|64) (.*?); (.*;) \}', l)
    if not m or ('rex_w2_' not in l and 'rex_wa_' not in l): return None
    v = {}
    for n, z, _, b, d in re.findall(r'(rex_w\w_) = REX_LOAD_D_U(32|64)(_APART)?\((?:REX_\w+\()?(%s)(?:\.u32)?\)?, (-?\d+)\)' % REG, m.group(1)):
        a = (regs[b] + int(d)) & 0xFFFFFFFF; v[n] = int.from_bytes(bytes(mem(a + k) for k in range(int(z) // 8)), 'big')
    out = dict(regs)
    for r, e in re.findall(r'(%s)\.u64 = ([^;]*);' % REG, m.group(2)):
        e = re.sub(r'^REX_VALUE_LOAD\((.*)\)$', r'\1', e); out[r] = v['rex_w2_'] >> 32 if e == 'rex_w2_ >> 32' else v['rex_w2_'] & 0xFFFFFFFF if e == '(u32)rex_w2_' else v[e]
    return out
def same(a, b, dice):
    for _ in range(20):
        seed = dice.random(); names = sorted(set(re.findall(r'\b' + REG + r'(?=[.),])', a + b))); regs = {n: dice.getrandbits(64) for n in names}
        for n in names: regs[n] &= 0xFFFFFFFF
        mem = lambda x: random.Random(hash((seed, x))).getrandbits(8); x, y = effect(a, mem, regs), effect(b, mem, regs)
        if x is None or x != y: return False
    return True
def compare(A, B, dice, say):
    n = 0
    if set(A) != set(B): print('  only the %d files that both have' % len(set(A) & set(B)))
    for f in sorted(set(A) & set(B)):
        if f == 'renut_pch.h':
            t = re.sub(r'// \(batch 10, idea 5490\)[^\n]*\n#define REX_LOAD_D_U32_APART[^\n]*\n', '', B[f]); check(t == A[f], 'the header changes in the new macro only'); continue
        x, y = A[f].split('\n'), B[f].split('\n'); check(len(x) == len(y), f + ': as many lines')
        for k, (p, q) in enumerate(zip(x, y)):
            if p != q: n += 1; check('_APART' in q and same(p, q, dice), '%s:%d reads something else: %s' % (f, k + 1, q[:120]))
    say(n); return n
def made_up():
    dice = random.Random(5490)
    with tempfile.TemporaryDirectory() as t:
        for crlf in (False, True):
            r = t + ('/c' if crlf else '/l'); tree(r, [(0x82000000 + 4 * k, c[1]) for k, c in enumerate(CASES)], crlf); A = text(r); m = module(r); m.IDEAS['i5490_words_apart_behind_a_store'](r); B = text(r)
            for k, (name, L, want) in enumerate(CASES):
                f = 'n_%08X.h' % (0x82000000 + 4 * k); n = sum(p != q for p, q in zip(A[f].split('\n'), B[f].split('\n'))); check(n == want, '%s: %d statements changed, not %d' % (name, n, want))
            compare(A, B, dice, lambda n: None); check(B['renut_pch.h'].count('define REX_LOAD_D_U32_APART') == 1, 'the macro stands in the header once'); h = B['renut_pch.h']; check(h.count('\r\n') == (h.count('\n') if crlf else 0), 'line ends')
            m.IDEAS['i5490_words_apart_behind_a_store'](r); check(text(r) == B, 'a second run changes nothing')
        r = t + '/n'; tree(r, [(0x82000000, [ww()])]); A = text(r); module(r).IDEAS['i5490_words_apart_behind_a_store'](r); check(text(r) == A, 'no place, no macro')
def compiled():
    g = next((p for p in (os.environ.get('DEVKITPRO_WIN', 'C:/devkitPro') + '/devkitA64/bin/aarch64-none-elf-g++' + e for e in ('.exe', '')) if os.path.isfile(p)), None)
    if not g: print('left out: what GCC makes of it (no devkitA64)'); return
    src = '''#include <stdint.h>
typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64;
#define REX_ADDR_D(r, d) ({ u8* p_; __asm__("add %x0, %x1, %w2, uxtw" : "=r"(p_) : "r"(base), "r"((u32)(r))); p_ + (d); })
#define REX_LOAD_D_U32(r, d) __builtin_bswap32(*(u32*)REX_ADDR_D(r, d))
''' + module(None)._AP90 + '''#define F(N, B) extern "C" u64 N(u8* base, u64 r, u64* o) { u64 a, n = 0; do { { const u32 x = REX_LOAD_D_U32(r, 80), y = B(r, 84); a = x; *o = y; } n += a; *(u32*)REX_ADDR_D(r, 80) = __builtin_bswap32((u32)a + 128); } while ((u32)a < 9999); return n; }
F(merged, REX_LOAD_D_U32) F(apart, REX_LOAD_D_U32_APART)
'''
    with tempfile.TemporaryDirectory() as t:
        open(t + '/a.cpp', 'w').write(src); r = subprocess.run([g, '-O3', '-mcpu=cortex-a57', '-std=c++23', '-S', '-o', t + '/a.s', t + '/a.cpp'], capture_output=True, text=True); check(r.returncode == 0, 'compiles: ' + r.stderr[:300])
        if r.returncode: return
        s = open(t + '/a.s').read(); part = {n: s[s.index('\n%s:' % n):].split('.size')[0] for n in ('merged', 'apart')}
        check('ldp\tw' in part['merged'], 'without the rule GCC pairs the two loads (else the rule has no reason here)'); check('ldp' not in part['apart'] and len(re.findall(r'\tldr\tw', part['apart'])) == 2, 'with it there are two loads')
def main():
    if '--gen' in sys.argv:
        k = sys.argv.index('--gen'); A, B = (x + ('' if os.path.isdir(x + '/app/generated') else '/../..') for x in sys.argv[k + 1:k + 3]); compare(text(A), text(B), random.Random(1), lambda n: print('%d statements changed' % n))
    else: made_up(); compiled()
    print('codegen_batch9_words_apart_test: ' + ('%d FAILED' % len(BAD) if BAD else 'OK')); sys.exit(bool(BAD))
main()
