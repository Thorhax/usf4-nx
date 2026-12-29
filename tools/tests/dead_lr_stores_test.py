#!/usr/bin/env python3
"""Port 1058 (tw2de_nx F7, 2026-12-26): tools/dead_lr_stores.py leaves out only return addresses nothing reads. Small programs are made at random
(calls, pointer calls, hooks, reads and writes of lr, loops, tail calls) and run before and after the step: whatever reads lr must read the
same. Then the cases by hand, the way back, and a tree of elide_lr_stores.
    python tools/tests/dead_lr_stores_test.py
"""
import os
import random
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, 'tools', 'dead_lr_stores.py')
bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


NAMES = ['%08X' % (0x82000000 + 0x1000 * k) for k in range(8)]


def make(rng):
    """One program: NAMES[k] calls only functions behind it (so that it ends)."""
    out = ['#include "x_init.h"', 'extern bool hook_a(PPCRegister& r3);', '']
    for k, name in enumerate(NAMES):
        n, at = rng.randint(3, 9), int(name, 16)
        labels = sorted(rng.sample(range(1, n), rng.randint(0, 2)))
        out += ['DEFINE_REX_FUNC(sub_%s) {' % name, '\tREX_FUNC_PROLOGUE();', '\tPPCRegister r12{};', '\tPPCRegister r31{};']
        keeps = rng.random() < .5
        if rng.random() < .8:
            out += ['\t// mflr r12', '\tr12.u64 = ctx.lr;']
            if keeps:
                out += ['\t// stw r12,-8(r1)', '\tREX_STORE_U32(ctx.r1.u32 + -8, r12.u32);']
        for i in range(n):
            here = at + 0x100 + 4 * i
            if i in labels:
                out.append('loc_%08X:' % (at + 0x100 + 4 * i))
            kind = rng.choice(['call', 'call', 'call', 'call', 'helper', 'pointer', 'hooked', 'import', 'read', 'jump', 'test', 'hook', 'trap', 'mtlr', 'maybe'])
            callee = rng.choice(NAMES[k + 1:]) if k + 1 < len(NAMES) else None
            store = '\tctx.lr = 0x%08X;' % (here + 4)
            if kind in ('call', 'hooked', 'maybe') and callee is None:
                kind = 'helper'
            if kind == 'call':
                out += ['\t// bl 0x' + callee, store, '\t__imp__sub_%s(ctx, base);' % callee]
            elif kind == 'maybe':
                out += ['\t// bnel 0x' + callee, '\tif (!ctx.cr0.eq) { ctx.lr = 0x%08X; __imp__sub_%s(ctx, base); }' % (here + 4, callee)]
            elif kind == 'hooked':
                out += ['\t// bl 0x' + callee, store, '\tsub_%s(ctx, base);' % callee]
            elif kind == 'helper':
                out += ['\t// bl 0x82F00000', store]
            elif kind == 'pointer':
                out += ['\t// bctrl ', store, '\tREX_CALL_INDIRECT_FUNC(ctx.ctr.u32);']
            elif kind == 'import':
                out += ['\t// bl 0x82F00100', store, '\t__imp__KeX(ctx, base);']
            elif kind == 'read':
                out += ['\t// mflr r11', '\tctx.r11.u64 = ctx.lr;']
            elif kind == 'mtlr':
                out += ['\t// mtlr r12', '\tctx.lr = r12.u64;' if keeps else '\tctx.lr = ctx.r12.u64;']
            elif kind == 'trap':
                out += ['\t// twi 31,r0,22', '\tppc_trap(ctx, base, 22);']
            elif kind == 'jump' and labels:
                out += ['\t// bne 0x%08X' % (at + 0x100 + 4 * rng.choice(labels)), '\tif (!ctx.cr0.eq) goto loc_%08X;' % (at + 0x100 + 4 * rng.choice(labels))]
            elif kind == 'test':
                out += ['\t// beqlr ', '\tif (ctx.cr0.eq) return;']
            elif kind == 'hook' and labels:
                out += ['\t// bl 0x82F00000', '\tif (hook_a(ctx.r3)) {', '\t\tgoto loc_%08X;' % (at + 0x100 + 4 * labels[-1]), '\t}', store]
        tail = rng.random() < .3 and k + 1 < len(NAMES)
        if keeps:
            out += ['\t// mtlr r12', '\tctx.lr = r12.u64;']
        if tail:
            callee = rng.choice(NAMES[k + 1:])
            out += ['\t// b 0x' + callee, '\t__imp__sub_%s(ctx, base);' % callee]
        else:
            out += ['\t// blr ']
        out += ['\treturn;', '}', '']
    return '\n'.join(out)


class Stop(Exception):
    pass


def run(text, seed):
    """Every value of lr that something reads, in order (the jumps' outcomes from the seed)."""
    rng, log, steps = random.Random(seed), [], [0]
    bodies = {m[1]: m[2].split('\n') for m in re.finditer(r'(?ms)^DEFINE_REX_FUNC\(sub_(\w+)\) \{\n(.*?)\n\}', text)}
    lr = [0xAAAA]

    def call(name):
        body, regs, i = bodies[name], {'r12': 0, 'ctx.r12': 7}, 0
        labels = {l[:-1]: n for n, l in enumerate(body) if l.startswith('loc_')}
        while i < len(body):
            line, i = body[i].strip(), i + 1
            steps[0] += 1
            if steps[0] > 3000:
                raise Stop
            if not line or line.startswith('//') or line.endswith(':') or line == '}':
                continue
            m = re.match(r'if \((!?ctx\.cr0\.eq|hook_a\(ctx\.r3\))\) ?(.*)$', line)
            if m:
                if m[1].startswith('hook'):
                    log.append(('hook', lr[0]))
                taken = rng.random() < .5
                if m[2] == '{':
                    if not taken:
                        i += 2
                    continue
                if not taken:
                    continue
                line = m[2].strip('{} ')
            for part in line.split('; '):
                part = part.rstrip(';')
                g = re.match(r'goto (\w+)', part)
                if g:
                    i = labels[g[1]]
                elif part == 'return':
                    return
                elif re.match(r'__imp__sub_\w+\(', part):
                    call(part[11:19])
                elif re.match(r'(sub_|__imp__Ke|REX_CALL_INDIRECT)', part):
                    log.append(('call', lr[0]))
                    if rng.random() < .5:  # what a pointer or a hook runs: a function of the program
                        call(rng.choice(NAMES[NAMES.index(name) + 1:] or [NAMES[-1]]) if name != NAMES[-1] else name) if name != NAMES[-1] else None
                elif re.match(r'ctx\.lr = 0x', part):
                    lr[0] = int(part[9:], 16)
                elif part == 'ctx.lr = r12.u64':
                    lr[0] = regs['r12']
                elif part == 'ctx.lr = ctx.r12.u64':
                    lr[0] = regs['ctx.r12']
                elif part == 'r12.u64 = ctx.lr':
                    regs['r12'] = lr[0]
                elif part == 'ctx.r11.u64 = ctx.lr':
                    log.append(('read', lr[0]))
                elif 'r12.u32)' in part:
                    log.append(('saved', regs['r12']))
    try:
        call(NAMES[0])
        log.append(('end', 0))
    except Stop:
        pass
    return log


sys.path.insert(0, os.path.join(ROOT, 'tools'))
import dead_lr_stores as tool  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, 'x_recomp.0.cpp')

    def step(text, *args, env=None):
        open(path, 'w', newline='\n').write(text)
        r = subprocess.run([sys.executable, TOOL, '--gen', d, *args], capture_output=True, text=True, env=dict(os.environ, **(env or {})))
        return open(path, newline='').read(), r.returncode, r.stdout + r.stderr

    rng = random.Random(5)
    out = total = wrong = back = failed = 0
    for n in range(60):
        text = make(rng)
        new, code, said = step(text)
        failed += code != 0
        total += len(re.findall(r'(?m)^\tctx\.lr = 0x', text))
        out += new.count('//(tools/dead_lr_stores.py')
        wrong += any(run(text, s) != run(new, s) for s in range(60))
        if n < 10:
            back += step(new, '--restore')[0] != text or step(new)[0] != new
    check(not failed, 'runs')
    check(not wrong and out > 200, '60 programs, 60 runs each: %d of %d return addresses left out, what reads lr reads the same (%d wrong)' % (out, total, wrong))
    check(not back, '--restore gives the text back, a second run changes nothing')

    HEAD = 'DEFINE_REX_FUNC(sub_82000000) {\n\tREX_FUNC_PROLOGUE();\n%s\t// blr \n\treturn;\n}\n'
    one = lambda body: step(HEAD % body)[0].count('//(tools/dead_lr_stores.py')  # noqa: E731
    call = '\t// bl 0x82000000\n\tctx.lr = 0x82000008;\n\t__imp__sub_82000000(ctx, base);\n'
    check(one(call) == 1, 'a call of a function that does not read lr')
    check(one(call.replace('__imp__sub', 'sub')) == 0, 'a call of a hooked one')
    check(one(call.replace('__imp__sub_82000000(ctx, base);', 'REX_INL(sub_82000000)(ctx, base);')) == 0, 'a form it does not know')
    check(one('\t// bl 0x82F00100\n\tctx.lr = 0x82000008;\n\t__imp__XexGetProcedureAddress(ctx, base);\n' + call) == 1, 'an import reads it, the call behind it does not')
    check(one('\t// bl 0x82000008\n\tctx.lr = 0x82000008;\n\tgoto loc_82000008;\nloc_82000008:\n\t// mflr r11\n\tctx.r11.u64 = ctx.lr;\n') == 0, 'bl to the next instruction (the address of the code)')
    text = HEAD % call
    check(step(text, env={'RENUT_DEAD_LR_STORES': '0'})[0] == text, 'RENUT_DEAD_LR_STORES=0: nothing')
    text = HEAD % ('\t// bl 0x82000000\n\t__imp__sub_82000000(ctx, base);\n' * 9 + call)
    new, _, said = step(text)
    check(new == text and 'nothing to do' in said, 'a tree of elide_lr_stores with one store: as it is')
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
