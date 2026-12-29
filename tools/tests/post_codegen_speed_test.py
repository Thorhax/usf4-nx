"""Port 1045 (gracemeria-nx F19): the analyses of tools/post_codegen.py in half the time, with the same answers. Each shortened piece against
the plain one it stands for, on made-up text: the scan of the sources (leaf_dead_stores.calling_text), the bracket search
(import_reads.matching), the parser's short way over plain instructions (parse_function, also as reg_liveness.py compiles it), and
r1_preserve.py --out-indirect against two runs.
    python tools/tests/post_codegen_speed_test.py
"""
import json
import os
import random
import re
import subprocess
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import import_reads  # noqa: E402
import leaf_dead_stores as lds  # noqa: E402
import reg_liveness as rl  # noqa: E402

rnd = random.Random(1045)
bad = 0


def check(what, ok, detail=''):
    global bad
    bad += not ok
    print('%s: %s%s' % ('ok' if ok else 'FAILED', what, '' if ok else ' ' + str(detail)[:600]))


def plain_calling_text(text):
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith('//', i):
            j = text.find('\n', i)
            j = n if j < 0 else j
        elif text.startswith('/*', i):
            j = text.find('*/', i + 2)
            j = n if j < 0 else j + 2
        elif c in '"\'' and not (c == '\'' and i > 0 and text[i - 1].isalnum()):
            j = i + 1
            while j < n and text[j] != c and text[j] != '\n':
                j += 2 if text[j] == '\\' else 1
            j = min(n, j + 1)
        else:
            out.append(c)
            i += 1
            continue
        out.append(re.sub(r'[^\n]', ' ', text[i:j]))
        i = j
    return re.sub(r'\bkNative_[0-9A-Fa-f]{8}\b', lambda m: ' ' * len(m.group(0)), ''.join(out))


wrong = None
parts = ['//', '/*', '*/', '"', "'", '\\', '\n', ' ', 'a', '_', '0', '8210ABCD', 'kNative_8210ABCD', '/', '*', "0x8200'0000", '\u00e9', '(', ';']
for _ in range(60000):
    s = ''.join(rnd.choice(parts) for _ in range(rnd.randrange(14)))
    if lds.calling_text('x.cpp', s) != plain_calling_text(s):
        wrong = s
        break
check('the source scan on 60,000 made-up texts', wrong is None, repr(wrong))
src = os.path.join(os.path.dirname(TOOLS), 'app', 'src')
real = [os.path.join(d, f) for d, _, fs in os.walk(src) for f in sorted(fs) if f.endswith(('.cpp', '.h', '.inc'))]
total = 0
wrong = []
for p in sorted(real, key=os.path.getsize):
    if total > 2000000:
        break
    text = open(p, encoding='utf-8', errors='ignore').read()
    total += len(text)
    if lds.calling_text(p, text) != plain_calling_text(text):
        wrong.append(p)
check('and on %d characters of the port\'s own sources' % total, not wrong, wrong)


def plain_matching(text, i, open_c, close_c):
    depth = 0
    for k in range(i, len(text)):
        if text[k] == open_c:
            depth += 1
        elif text[k] == close_c:
            depth -= 1
            if depth == 0:
                return k + 1
    return None


wrong = None
for _ in range(20000):
    s = ''.join(rnd.choice('(){}[]<>a,') for _ in range(rnd.randrange(1, 16)))
    o, c = rnd.choice(('()', '{}', '[]', '<>'))
    i = rnd.randrange(len(s))
    if import_reads.matching(s, i, o, c) != plain_matching(s, i, o, c):
        wrong = (s, i, o, c)
        break
check('the bracket search on 20,000 made-up texts', wrong is None, wrong)

# --- the parser: with a mid-asm hook that no line names, its loop looks at every instruction ---------------------------
INSNS = [('addi r3,r3,4', ['ctx.r3.s64 = ctx.r3.s64 + 4;']),
         ('lwz r11,0(r3)', ['ctx.r11.u64 = REX_LOAD_U32(ctx.r3.u32);']),
         ('stw r11,8(r1)', ['REX_STORE_D_U32(ctx.r1.u32, 8, ctx.r11.u32);']),
         ('cmpwi cr6,r11,0', ['ctx.cr6.compare<int32_t>(ctx.r11.s32, 0, ctx.xer);']),
         ('beq cr6,0x%(T)s', ['if (ctx.cr6.eq) goto loc_%(T)s;']),
         ('b 0x%(T)s', ['goto loc_%(T)s;']),
         ('blr ', ['return;']),
         ('bnelr cr6', ['if (!ctx.cr6.eq) return;']),
         ('bl 0x82100200', ['ctx.lr = 0x82100104;', '__imp__sub_82100200(ctx, base);']),
         ('bl 0x82100300', ['sub_82100300(ctx, base);']),
         ('b 0x82100300', ['sub_82100300(ctx, base);', 'return;']),
         ('bctrl ', ['REX_CALL_INDIRECT(ctx.ctr.u32);']),
         ('twllei r11,0', ['if (ctx.r11.u32 <= 0) ppc_trap(ctx, base, 0);']),
         ('bctr ', ['switch (ctx.r11.u64) {', 'case 0:', 'goto loc_%(T)s;', 'default:', '__builtin_unreachable();', '}']),
         ('bl 0x82100400', ['ppc_setjmp(ctx.r3.u32);']),
         ('nop ', ['// nop'])]


def program():
    n = rnd.randrange(1, 14)
    marks = ['%08X' % (0x82100000 + 4 * k) for k in range(n + 1)]
    lines = []
    for k in range(n):
        if rnd.random() < 0.4:
            lines.append('loc_%s:' % marks[k])
        text, body = rnd.choice(INSNS)
        t = {'T': rnd.choice(marks)}
        lines.append('\t// ' + text % t)
        lines += ['\t' + s % t for s in body]
        if rnd.random() < 0.1:
            lines.append('')
    if rnd.random() < 0.3:
        lines.append('loc_%s:' % marks[n])
    return lines


def shape(nodes):
    return [tuple(getattr(x, s) for s in ('use', 'defn', 'succ', 'exit', 'call', 'tail')) +
            tuple(getattr(x, s, None) for s in ('indirect', 'extra', 'own', 'hook')) for x in nodes]


for name, parse, names in (('leaf_dead_stores', lds.parse_function, lds.__dict__), ('reg_liveness', rl.parse_function, rl._ns)):
    wrong, short = None, 0
    for _ in range(4000):
        p = program()
        names['MID_ASM_HOOKS'] = set()
        a = shape(parse(p))
        names['MID_ASM_HOOKS'] = {'a_hook_no_line_names'}
        b = shape(parse(p))
        short += len(a)
        if a != b:
            wrong = (p, a, b)
            break
    check('%s.parse_function: %d instructions the short and the long way' % (name, short), wrong is None, wrong)

# --- r1_preserve.py ----------------------------------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    gen = os.path.join(tmp, 'app', 'generated')
    os.makedirs(gen)
    funcs = []
    for k in range(60):
        body = program()
        if rnd.random() < 0.5:
            body = ['\t// stwu r1,-96(r1)', '\tctx.r1.u32 = ctx.r1.u32 + -96;'] + body
        if rnd.random() < 0.5:
            body += ['\t// addi r1,r1,96', '\tctx.r1.s64 = ctx.r1.s64 + 96;']
        body += ['\t// blr ', '\treturn;']
        funcs.append('DEFINE_REX_FUNC(sub_%08X) {\n%s\n}\n' % (0x82100000 + 0x100 * k, '\n'.join(body)))
    open(os.path.join(gen, 'x_recomp.0.cpp'), 'w', newline='\n').write('#include "x_pch.h"\n\n' + '\n'.join(funcs))
    open(os.path.join(gen, 'x_pch.h'), 'w').write('#define REX_IMAGE_BASE 0x82000000\n')

    def run(*args):
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'r1_preserve.py'), '--gen', gen, *args], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    j = lambda d: open(os.path.join(tmp, d, 'r1_preserve.json')).read()
    d = lambda x: os.path.join(tmp, x)
    run('--out', d('a'))
    run('--out', d('b'), '--indirect-preserve')
    run('--out', d('c'), '--indirect-preserve', '--near-exact')
    run('--out', d('d'), '--out-indirect', d('e'))
    run('--out', d('f'), '--out-indirect', d('g'), '--near-exact')
    check('r1_preserve.py: two proofs of one reading are those of two runs', (j('a'), j('b')) == (j('d'), j('e')))
    check('and --near-exact is for the second one', (j('a'), j('c')) == (j('f'), j('g')))
    check('(the three differ, over %d functions)' % len(funcs), len({j('a'), j('b'), j('c')}) >= 2 and json.loads(j('a'))['preserving'])

print('all ok' if not bad else '%d FAILED' % bad)
sys.exit(1 if bad else 0)
