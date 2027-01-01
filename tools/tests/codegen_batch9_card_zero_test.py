"""tests/codegen_batch9_card_zero_test.py: i5483b's macros (batch 10): the looks at the cards that GCC writes for REX_CARD, REX_CARDS2, 3 and 4 with each pattern of arguments that are `rex_card_run` = 0, an unknown `rex_card_run` or an address.
A look stays for every argument but a `rex_card_run` that is known to be 0, and it is a look at that argument's card. 
    python tools/tests/codegen_batch9_card_zero_test.py          the rule on two small headers (looks of one and two cards in an asm; of up to four, as 5399 writes them), then this tree's own header if the rule stands in it
    ... --header <app/generated/renut_pch.h behind the rule> [--cxx aarch64-none-elf-g++]
RENUT_B9_RULES=<folder>: other rules than tools/batch9."""
import argparse, atexit, contextlib, glob, io, itertools, os, re, shutil, subprocess, sys, tempfile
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
# the macros the rule finds in renut_pch.h, as batch 9 leaves them (FOUR: behind idea 5399)
ONE = r'''#define REX_CARD_ASM1(ea) __asm__(".subsection 1\n8:\tadr x17, 9f\n\tb RexQuietCardMark_%w1\n\t.previous\n\tlsr w16, %w1, #12\n\tldrb w16, [%x2, x16]\n\tcbnz w16, 8b\n9:" \
  : "+m"(*(unsigned char(*)[0x100000])base) : "r"((ea)), "r"(base), "m"(*(const unsigned char(*)[])base) : "x16", "x17")
#define REX_CARD(ea) ({ REX_CARD_ASM1(ea); (void)0; })
#define REX_CARD_ASM2(a, b) __asm__(".subsection 1\n8:\tadr x17, 7f\n\tb RexQuietCardMark_%w1\n7:\tadr x17, 9f\n\tb RexQuietCardMark_%w2\n\t.previous\n\tlsr w16, %w1, #12\n\tlsr w17, %w2, #12\n\tldrb w16, [%x3, x16]\n\tldrb w17, [%x3, x17]\n\torr w16, w16, w17\n\tcbnz w16, 8b\n9:" \
  : "+m"(*(unsigned char(*)[0x100000])base) : "r"((a)), "r"((b)), "r"(base), "m"(*(const unsigned char(*)[])base) : "x16", "x17")
#define REX_CARDS2(a, b) REX_CARD_ASM2(a, b)
'''
TWO = r'''#define REX_CARDS3(a, b, c) do { REX_CARD_ASM2(a, b); REX_CARD(c); } while (0)
#define REX_CARDS4(a, b, c, d) do { REX_CARD_ASM2(a, b); REX_CARD_ASM2(c, d); } while (0)
#endif
'''
FOUR = r'''#define REX_CARD_ASM3(a, b, c) __asm__(".subsection 1\n8:\tadr x17, 4f\n\tb RexQuietCardMark_%w1\n4:\tadr x17, 5f\n\tb RexQuietCardMark_%w2\n5:\tadr x17, 9f\n\tb RexQuietCardMark_%w3\n\t.previous\n\tlsr w16, %w1, #12\n\tlsr w17, %w2, #12\n\tldrb w16, [%x4, x16]\n\tldrb w17, [%x4, x17]\n\torr w16, w16, w17\n\tlsr w17, %w3, #12\n\tldrb w17, [%x4, x17]\n\torr w16, w16, w17\n\tcbnz w16, 8b\n9:" \
  : "+m"(*(unsigned char(*)[0x100000])base) : "r"((a)), "r"((b)), "r"((c)), "r"(base), "m"(*(const unsigned char(*)[])base) : "x16", "x17")
#define REX_CARDS3(a, b, c) REX_CARD_ASM3(a, b, c)
#define REX_CARD_ASM4(a, b, c, d) __asm__(".subsection 1\n8:\tadr x17, 4f\n\tb RexQuietCardMark_%w1\n4:\tadr x17, 5f\n\tb RexQuietCardMark_%w2\n5:\tadr x17, 6f\n\tb RexQuietCardMark_%w3\n6:\tadr x17, 9f\n\tb RexQuietCardMark_%w4\n\t.previous\n\tlsr w16, %w1, #12\n\tlsr w17, %w2, #12\n\tldrb w16, [%x5, x16]\n\tldrb w17, [%x5, x17]\n\torr w16, w16, w17\n\tlsr w17, %w3, #12\n\tldrb w17, [%x5, x17]\n\torr w16, w16, w17\n\tlsr w17, %w4, #12\n\tldrb w17, [%x5, x17]\n\torr w16, w16, w17\n\tcbnz w16, 8b\n9:" \
  : "+m"(*(unsigned char(*)[0x100000])base) : "r"((a)), "r"((b)), "r"((c)), "r"((d)), "r"(base), "m"(*(const unsigned char(*)[])base) : "x16", "x17")
#define REX_CARDS4(a, b, c, d) REX_CARD_ASM4(a, b, c, d)
#endif
'''
def macros(s, names):
    """the last text of each macro of `names` in the header, its continuation lines with it, in the header's order"""
    L = s.replace('\r\n', '\n').split('\n'); at = {}
    for i, l in enumerate(L):
        m = re.match(r'#define (\w+)\(', l)
        if m and m[1] in names:
            j = i
            while L[j].endswith('\\'): j += 1
            at[m[1]] = (i, '\n'.join(L[i:j + 1]))
    return '\n'.join(t for _, t in sorted(at.values()))
def check(s, cxx):
    """the looks of every pattern of arguments, read out of the assembly: how many are wrong"""
    i = s.rindex('// batch 10, idea 5483'); have3 = '#define REX_CARD_ASM3(' in s
    M = macros(s, {'REX_CARD_ASM1', 'REX_CARD_ASM2', 'REX_CARD_ASM3', 'REX_CARD_ASM4'}) + '\n' + s[s.rindex('\n', 0, i) + 1:s.index('#endif', s.index('#define REX_CARDS4(', i)) + 6]
    K = {'0': 'a run that is 0', 'u': 'a run nobody knows', 'e': 'an address', 'z': 'an address that is 0', 'k': 'a run that is a known address'}; F = ['typedef unsigned u32; typedef unsigned char u8; typedef unsigned long uint64_t;', M]; want = {}
    for n in (1, 2, 3, 4):
        for p in itertools.product('0uezk', repeat=n):
            f = 'f%d_%s' % (n, ''.join(p)); A = []; D = []; w = []
            for k, c in enumerate(p):
                if c in '0uk': D.append('u32 rex_card_run%d = %s;' % (k, {'0': '0u', 'k': '0x5000u'}.get(c, 'x%d' % k))); A.append('rex_card_run%d' % k)
                else: A.append('x%d + 64u' % k if c == 'e' else '0u')
                if c != '0': w.append((c, k))
            F.append('extern "C" void %s(u32 x0, u32 x1, u32 x2, u32 x3, unsigned char* base) { %s %s(%s); }' % (f, ' '.join(D), 'REX_CARD' if n == 1 else 'REX_CARDS%d' % n, ', '.join(A))); want[f] = w
    d = tempfile.mkdtemp(prefix='b9_'); atexit.register(shutil.rmtree, d, True); src = os.path.join(d, 't.cpp'); open(src, 'w').write('\n'.join(F))
    r = subprocess.run([cxx, '-std=gnu++20', '-O3', '-mcpu=cortex-a57', '-S', '-o', '-', src], capture_output=True, text=True)
    if r.returncode: print(r.stderr[:3000]); return 1
    bad = 0
    for f, w in want.items():
        b = r.stdout[r.stdout.index('\n' + f + ':') + 1:]; b = b[:b.index('.size\t' + f)]; V = {'w%d' % k: ('x', k, 0) for k in range(4)}; V['wzr'] = ('c', 0); base = {'x4'}; R = {}; got = []
        for l in re.sub(r'\.subsection 1\n.*?\.previous', '', b, flags=re.S).split('\n'):
            l = l.strip()
            m = re.match(r'add\s+(w\d+), (w\d+), (?:#)?(\d+)$', l)
            if m and V.get(m[2], ('?',))[0] == 'x': V[m[1]] = ('x', V[m[2]][1], V[m[2]][2] + int(m[3])); continue
            m = re.match(r'mov\s+(w\d+), (?:#)?(\w+)$', l)
            if m: V[m[1]] = V.get(m[2], ('?',)) if m[2][0] == 'w' else ('c', int(m[2])); continue
            m = re.match(r'lsr\s+(w\d+), (w\w+), #12$', l)
            if m: V[m[1]] = ('card',) + V.get(m[2], ('?',)); continue
            m = re.match(r'ldrb\s+(w\d+), \[(x\d+), x(\d+)\]$', l)
            if m: got.append(V.get('w' + m[3], ('?',)) if m[2] in base else ('other base', m[2]))
        exp = sorted([('card', 'x', k, 64) if c == 'e' else ('card', 'x', k, 0) if c == 'u' else ('card', 'c', 0x5000 if c == 'k' else 0) for c, k in w])
        if sorted(got) != exp: bad += 1; print('FAIL %s: looks %s, expected %s' % (f, sorted(got), exp)) if bad < 9 else None
    print('%d patterns of arguments (%s 5399\'s macros): %d wrong' % (len(want), 'with' if have3 else 'without', bad)); return bad
def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--header'); ap.add_argument('--cxx', default='C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe'); a = ap.parse_args(); bad = 0; left = []
    have = os.path.isfile(a.cxx) or shutil.which(a.cxx)
    if a.header:
        with open(a.header, encoding='utf-8', newline='') as f: s = f.read()
        if 'define REX_CARD_NONE_(' not in s: print('the rule is not in this header'); return 2
        return int(bool(check(s, a.cxx)))
    if not RULES: left.append('the made-up cases (no q5483.py)')
    else:
        for name, h in (('two', ONE + TWO), ('four', ONE + FOUR)):
            t = tree('#pragma once\n#if 1\n' + h, {'n_82000000.h': '\tREX_CARD(rex_card_run);\n\tREX_CARDS2(rex_card_run, ea);\n\tREX_CARD(ea);\n'}); f = rules(t)[0]['i5483b_no_look_at_page_zero']; q = t + '/app/generated/renut_pch.h'
            n = quiet(f, t); s = open(q, encoding='utf-8').read(); n2 = quiet(f, t)
            if n != 2 or n2 or open(q, encoding='utf-8').read() != s: bad += 1; print('FAIL: looks of %s cards: %d places, a second time %d' % (name, n, n2))
            if have: bad += check(s, a.cxx)
    if not have: left.append('the reading of the assembly (no devkitA64)')
    q = OWN + '/renut_pch.h'; s = open(q, encoding='utf-8', newline='').read() if os.path.isfile(q) else ''
    if have and 'define REX_CARD_NONE_(' in s: bad += check(s, a.cxx)
    else: left.append("this tree's own header (not generated, or without the rule)")
    print('%s%s' % ('FAILED' if bad else 'OK', '; skipped: ' + '; '.join(left) if left else '')); return int(bool(bad))
if __name__ == '__main__': sys.exit(main())
