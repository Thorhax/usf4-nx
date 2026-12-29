"""Every name the hot copies take from renut_pch.h is there for the PC build, too (batch 9, 27 December 2026: idea 631b defined REX_R1P in the
Switch's branch only and wrote it into 222 copies; the Switch build passed, the PC build did not).

    python tools/tests/pc_names_test.py                     small cases, and i631b (when tools/batch9 holds it) on a made-up tree
    python tools/tests/pc_names_test.py --gen app/generated  a generated tree: exit 1 and the names, when there are any

The header is read from top to bottom with the PC's answers to its conditions: yes, no, or not known (a compile definition of the port). A name counts as
missing when every definition of it stands where the answer is no, and one of the copies uses it outside a branch the PC leaves out, by itself or through a macro of
the header. Names defined in branches of unknown outcome are left alone, so are names the header does not define: only the compiler sees those."""
import argparse
import glob
import os
import re
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
YES = {'REX_PLATFORM_WIN32': 1, '_WIN32': 1, '_WIN64': 1, 'REX_ARCH_AMD64': 1, '__x86_64__': 1, '__clang__': 1, '__cplusplus': 202302, '__SSE4_1__': 1}
NO = {'__SWITCH__', 'NX', 'REX_PLATFORM_SWITCH', 'REX_PLATFORM_MAC', 'REX_PLATFORM_LINUX', 'REX_ARCH_ARM64', '__aarch64__', '__ARM_NEON', '__ARM_NEON__', '__APPLE__', '__linux__'}
_TOK = re.compile(r'\s*(\d+[uUlL]*|0x[0-9A-Fa-f]+[uUlL]*|\w+|&&|\|\||[=!<>]=|<<|>>|.)')
_ID = re.compile(r'[A-Za-z_]\w*')


def value(cond, state):
    """True, False or None (not known) for a condition; state: name -> True (defined for the PC), False (only where the PC does not look)"""
    t = _TOK.findall(re.sub(r'//.*|/\*.*?\*/', '', cond)); i = 0

    def there(n):
        if n in YES: return True
        if n in NO: return False
        return state.get(n)

    def prim():
        nonlocal i
        if i >= len(t): return None
        x = t[i]; i += 1
        if x == '!':
            v = prim(); return None if v is None else not v
        if x == '(':
            v = either(); i += 1; return v
        if x == 'defined':
            p = i < len(t) and t[i] == '('; i += p; n = t[i] if i < len(t) else ''; i += 1 + p; return there(n)
        if x[0].isdigit(): return int(re.sub(r'[uUlL]+$', '', x), 0)
        if i < len(t) and t[i] == '(':   # __has_include(...), a macro with arguments
            d = 0
            while i < len(t):
                d += {'(': 1, ')': -1}.get(t[i], 0); i += 1
                if not d: break
            return None
        v = there(x); return YES.get(x) if v and x in YES else 0 if v is False else None

    def compare():
        nonlocal i
        v = prim()
        while i < len(t) and t[i] not in ('&&', '||', ')'):
            o = t[i]; i += 1; w = prim()
            v = None if v is None or w is None or o not in ('==', '!=', '<', '>', '<=', '>=') else {'==': v == w, '!=': v != w, '<': v < w, '>': v > w, '<=': v <= w, '>=': v >= w}[o]
        return v

    def both():
        nonlocal i
        v = compare()
        while i < len(t) and t[i] == '&&':
            i += 1; w = compare()
            v = False if (v is not None and not v) or (w is not None and not w) else None if v is None or w is None else True
        return v

    def either():
        nonlocal i
        v = both()
        while i < len(t) and t[i] == '||':
            i += 1; w = both(); v = True if v or w else None if v is None or w is None else False
        return v
    v = either(); return None if v is None else bool(v)


def lines(text, state):
    """(True, False or None, line) for every line: does the PC read it? Lines that go on with a backslash are one."""
    st = []   # (what the outer branch says, what this branch says, has one of the branches been taken for sure, may one have been)
    for l in re.sub(r'\\\r?\n', ' ', text).split('\n'):
        m = re.match(r'\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b(.*)', l)
        out = st[-1][1] if st else True
        if not m: yield out, l; continue
        k, c = m.groups()
        if k in ('if', 'ifdef', 'ifndef'):
            v = value(c, state) if k == 'if' else value('defined(%s)' % c.split('//')[0].strip(), state)
            if k == 'ifndef' and v is not None: v = not v
            st.append([out, both_(out, v), v is True, v is not False])
        elif k == 'endif':
            if st: st.pop()
        elif st:
            o, _, sure, may = st[-1]; v = True if k == 'else' else value(c, state)
            v = False if sure else None if may and v is not False else v
            st[-1] = [o, both_(o, v), sure or v is True, may or v is not False]


def both_(a, b): return False if a is False or b is False else None if a is None or b is None else True


def header(text):
    """(state of the names the header defines, the names each of the PC's macros speaks of)"""
    state = {}; body = {}
    for on, l in lines(text, state):
        m = re.match(r'\s*#\s*(define|undef)\s+(\w+)(\([^)]*\))?(.*)', l)
        if m:
            k, n, a, b = m.groups()
            if k == 'undef':
                if on is not False and n in state: state[n] = None
                continue
            if on is False: state.setdefault(n, False)
            else:
                state[n] = True if on or state.get(n) is True else None
                own = set(_ID.findall(a or '')); body.setdefault(n, set()).update(x for x in _ID.findall(re.sub(r'//.*|"(?:[^"\\]|\\.)*"', '', b)) if x not in own)
            continue
        # functions, types and constants of the header itself (a line that begins in the first column)
        m = re.match(r'(?:template\s*<[^>]*>\s*)?(?:\[\[[^\]]*\]\]\s*)?(?:(?:static|inline|constexpr|extern|__attribute__\(\([^)]*\)\))\s+)+[\w:<>*&\s]*?\b(\w+)\s*(?:\(|\{|=|;)', l) or re.match(r'(?:struct|class|enum)\s+(\w+)\s*\{', l)
        if m and not l[:1].isspace():
            n = m.group(1)
            if on is False: state.setdefault(n, False)
            else: state[n] = True if on or state.get(n) is True else None
    return state, body


def missing(gen):
    """{name: the copies that use it} for the names the PC does not have"""
    with open(os.path.join(gen, 'renut_pch.h'), encoding='utf-8', errors='replace') as f: state, body = header(f.read())
    lost = {n: n for n, v in state.items() if v is False}   # name -> why
    grown = True
    while grown:
        grown = False
        for n, b in body.items():
            x = next((y for y in b if y in lost), None) if n not in lost and state.get(n) is True and re.match(r'(?:REX|BANJO|SASRT)_', n) else None
            if x: lost[n] = '%s (through %s)' % (n, lost[x]); grown = True
    if not lost: return {}
    word = re.compile(r'\b(?:%s)\b' % '|'.join(sorted(map(re.escape, lost), key=len, reverse=True))); out = {}
    for p in sorted(glob.glob(os.path.join(gen, 'hot', '*.h'))):
        with open(p, encoding='utf-8', errors='replace') as f: s = f.read()
        if not word.search(s): continue
        own = dict(state)
        for on, l in lines(s, own):
            m = re.match(r'\s*#\s*define\s+(\w+)', l)
            if m and on is not False: own[m.group(1)] = True
            if on is not True: continue
            for n in set(word.findall(re.sub(r'//.*|"(?:[^"\\]|\\.)*"', '', l))):
                if own.get(n) is not True or n in body and lost[n] != n: out.setdefault(lost[n], set()).add(os.path.basename(p))
    return out


# ---- small cases: header, copy, the names that are missing
SMALL = [
    ('both branches', '#if REX_PLATFORM_WIN32\n#define REX_A(x) (x)\n#else\n#define REX_A(x) (x)\n#endif', 'REX_A(1);', []),
    ('the Switch only', '#if REX_PLATFORM_WIN32\n#define REX_A(x) (x)\n#else\n#define REX_A(x) (x)\n#define REX_B(x) (x)\n#endif', 'REX_B(1);', ['REX_B']),
    ('the Switch only, not used', '#ifdef __SWITCH__\n#define REX_B(x) (x)\n#endif', 'REX_A(1);', []),
    ('used where the PC does not look', '#ifdef __SWITCH__\n#define REX_B(x) (x)\n#endif', '#if defined(__SWITCH__)\nREX_B(1);\n#else\nx;\n#endif', []),
    ('its own form behind the Switch\'s', '#ifdef __SWITCH__\n#define REX_B(x) (x)\n#endif\n#ifndef REX_B\n#define REX_B(x) (x)\n#endif', 'REX_B(1);', []),
    ('a switch of the port', '#if defined(SOME_PORT)\n#define REX_B(x) (x)\n#endif', 'REX_B(1);', []),
    ('a mark only the Switch sets', '#if defined(__SWITCH__) && defined(SOME_PORT)\n#define REX_MARK 1\n#endif\n#ifdef REX_MARK\n#define REX_B(x) (x)\n#endif', 'REX_B(1);', ['REX_B']),
    ('through a macro', '#ifdef __SWITCH__\n#define REX_B(x) (x)\n#endif\n#define REX_C(x) REX_B(x)', 'REX_C(1);', ['REX_C (through REX_B)']),
    ('a function', '#if defined(REX_ARCH_ARM64) && !defined(OFF)\nstatic inline u32 RexThing(u32 x) { return x; }\n#endif', 'RexThing(1);', ['RexThing']),
    ('elif', '#if defined(__SWITCH__)\n#define REX_B(x) 1\n#elif REX_PLATFORM_WIN32\n#define REX_B(x) 2\n#else\n#define REX_C(x) 3\n#endif', 'REX_B(1); REX_C(1);', ['REX_C']),
    ('a long line', '#if defined(__SWITCH__) || \\\n    defined(__aarch64__)\n#define REX_B(x) \\\n  (x)\n#endif', 'REX_B(1);', ['REX_B']),
    ('a comment', '#ifdef __SWITCH__\n#define REX_B(x) (x)\n#endif', 'x;  // REX_B', []),
]
PCH = '''#pragma once
#if REX_PLATFORM_WIN32 || (REX_PLATFORM_MAC && REX_ARCH_ARM64)
%s#define REX_STORE_D_U32(r, d, y) REX_STORE_U32((u32)(r) + (d), y)
#else
struct RexR1U32 { u32 v; constexpr explicit operator u32() const noexcept { return v; } };
#define REX_R1(x) (RexR1U32{(u32)(x)})
#define REX_ADDR_D(r, d) (((int64_t)(d) < 0 && !rex_is_r1_v<decltype(r)>) ? base + (u32)((u32)(r) + (d)) : base + (u32)(r) + (d))
#define REX_STORE_D_U32(r, d, y) (*(u32*)REX_ADDR_D(r, d) = y)
#endif
'''
PCFORM = "#define REX_R1(x) ((u32)(x))  // batch 8, idea 310: the PC's form (no shared base here)\n"
COPY = '''#pragma once
namespace banjo::hot::n_82000000 {
template <class S>
[[gnu::always_inline]] static inline void f_sub_82000000(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s) {
\tPPCRegister l_r1 = ctx.r1;
\tPPCRegister l_r3 = ctx.r3;
\tREX_STORE_D_U32(REX_R1(l_r1.u32), -16, l_r3.u32);
\treturn;
}
}
'''


def write(gen, pch, copy):
    os.makedirs(os.path.join(gen, 'hot'))
    for n, t in (('renut_pch.h', pch), ('hot/n_82000000.h', copy)):
        with open(os.path.join(gen, n), 'w', encoding='utf-8', newline='') as f: f.write(t)


def small(tmp):
    bad = 0
    for i, (name, h, c, want) in enumerate(SMALL):
        g = os.path.join(tmp, 's%d' % i); write(g, h, c); got = sorted(missing(g))
        if got != want: bad += 1; print('  %s: %s, wanted %s' % (name, got, want))
    print('small cases: %d of %d' % (len(SMALL) - bad, len(SMALL))); return bad


def frame_rule(tmp):
    """idea 631b: its name stands in both branches, and it changes nothing where it does not find the PC's form"""
    d = os.environ.get('RENUT_B9_RULES') or os.path.join(os.path.dirname(HERE), 'batch9')
    if not os.path.exists(d + '/p636.py'): print('idea 631b: not here'); return 0
    with open(d + '/p636.py', encoding='utf-8') as f: src = f.read()
    if 'def i631b_' not in src: print('idea 631b: not here'); return 0
    bad = 0
    for k, form in enumerate((PCFORM, '')):
        root = os.path.join(tmp, 'f%d' % k); gen = root + '/app/generated'; write(gen, PCH % form, COPY); m = {'__name__': 'p636', '__file__': d + '/p636.py', 'HOT': lambda r: sorted(glob.glob(r + '/app/generated/hot/n_*.h'))}
        sys.path.insert(0, d)
        try: exec(compile(src, d + '/p636.py', 'exec'), m)
        finally: sys.path.pop(0)
        m['HOT'] = lambda r: sorted(glob.glob(r + '/app/generated/hot/n_*.h'))
        next(v for n, v in m.items() if n.startswith('i631b_'))(root)
        with open(gen + '/hot/n_82000000.h', encoding='utf-8') as f: t = f.read()
        if form and missing(gen): bad += 1; print('  idea 631b writes a name the PC does not have: %s' % sorted(missing(gen)))
        if ('REX_R1P(' in t) != bool(form): bad += 1; print('  idea 631b %s' % ('found no place' if form else 'wrote its name without the PC\'s form'))
    print('idea 631b: %s' % ('wrong' if bad else 'ok')); return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('--gen'); a = ap.parse_args(); tmp = tempfile.mkdtemp(prefix='pcn_')
    try: bad = small(tmp) + frame_rule(tmp)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if a.gen:
        M = missing(a.gen); bad += len(M)
        for n, c in sorted(M.items(), key=lambda x: -len(x[1])): print('  the PC has no %s: %d copies, %s' % (n, len(c), ' '.join(sorted(c)[:4])))
        print('%s: %s' % (a.gen, '%d names the PC does not have' % len(M) if M else 'every name of the header the copies use is there for the PC'))
    return 1 if bad else 0


if __name__ == '__main__': sys.exit(main())
