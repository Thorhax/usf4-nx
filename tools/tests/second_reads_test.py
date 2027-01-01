#!/usr/bin/env python3
"""Port 1037 (clos2-nx's finding, a form of our own): tools/second_reads.py, the guest's second read of a word stays a read.
Which loads count, that the stack and the thread's block stay free, that --restore gives the text back, the order list, and what
the Switch compiler makes of both forms.
  python tools/tests/second_reads_test.py
"""
import collections
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import second_reads as sr  # noqa: E402

GXX = 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe'
bad = []


def check(what, ok, seen=''):
    print('%-96s %s' % (what, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(what)


def load(rd, d, rb, kind='U32', op='lwz'):
    return '\t// %s %s,%d(%s)\n\tctx.%s.u64 = REX_LOAD_D_%s(ctx.%s.u32, %d);\n' % (op, rd, d, rb, rd, kind, rb, d)


def store(rs, d, rb):
    return '\t// stw %s,%d(%s)\n\tREX_STORE_D_U32(ctx.%s.u32, %d, ctx.%s.u32);\n' % (rs, d, rb, rb, d, rs)


def one(rd, text, statement):
    return '\t// %s\n\t%s\n' % (text, statement)


def fn(body):
    return 'DEFINE_REX_FUNC(sub_82000000) {\n\tREX_FUNC_PROLOGUE();\n' + body + '\t// blr \n\treturn;\n}\n'


def run(body, order=None):
    done = collections.Counter()
    text = fn(body)
    new = sr.file_text(text, True, order or {}, done)
    check('    --restore gives the text back', sr.file_text(new, False, {}, collections.Counter()) == text, new)
    check('    a second run gives the same', sr.file_text(new, True, order or {}, collections.Counter()) == new)
    return new, done


A = load('r11', 0, 'r29')
AGAIN = load('r10', 0, 'r29')
ELSE = '\tif (ctx.cr6.gt) goto loc_82000100;\n'

# Dragon Age II's render job.
dai = (load('r11', 0, 'r29') + ELSE + load('r11', 36, 'r31', 'U8', 'lbz') + ELSE + load('r11', 0, 'r29') + ELSE + 'loc_82000100:\n')
new, done = run(dai)
check('the job that tests its count, a flag, and the count again: the second test reads', done['loads'] == 1 and
      new.count('REX_LOADV_D_U32(ctx.r29.u32, 0)') == 1 and new.index('REX_LOADV_') > new.index('REX_LOAD_D_U8'), new)

for what, between, want in (
        ('nothing in between', '', 1),
        ('a store through another register: the compiler reads again by itself', store('r5', 0, 'r6'), 0),
        ('a store beside it through the same register', store('r5', 4, 'r29'), 1),
        ('a call', one('', 'bl 0x82000200', 'sub_82000200(ctx, base);'), 0),
        ('a fence', one('', 'lwsync ', 'REX_GUEST_LWSYNC();'), 0),
        ('a loop barrier', '\tREX_LOOP_BARRIER();\n', 0),
        ('the address register changed', one('', 'addi r29,r29,4', 'ctx.r29.s64 = ctx.r29.s64 + 4;'), 0),
        ('the address register written by an update form', one('', 'lwzu r3,4(r29)', 'ea = 4 + ctx.r29.u32;'), 0),
        ('another load', load('r3', 8, 'r29'), 1),
        ('a float store through the same register', one('', 'stfs f0,8(r29)', 'REX_STORE_D_U32(ctx.r29.u32, 8, 0);'), 1),
        ('a label some path reaches without the first read', ELSE + 'loc_82000100:\n', 1)):
    _, done = run(A + between + AGAIN)
    check(what, done['loads'] == want, done)

_, done = run(ELSE + A + '\tgoto loc_82000200;\nloc_82000100:\n' + one('', 'li r3,0', 'ctx.r3.s64 = 0;') + 'loc_82000200:\n' + AGAIN)
check('a read on one of the ways to a label counts', done['loads'] == 1, done)
_, done = run(A + '\tgoto loc_82000200;\nloc_82000100:\n' + AGAIN + 'loc_82000200:\n')
check('a read on no way to it does not', done['loads'] == 0, done)
_, done = run('loc_82000050:\n' + A + '\tif (ctx.cr6.gt) goto loc_82000050;\n')
check('the turn before is the loop barrier\'s', done['loads'] == 0, done)

# The stack stays free.
_, done = run(load('r11', 80, 'r1') + load('r10', 80, 'r1'))
check('a stack slot', done['loads'] == 0, done)
_, done = run(load('r11', 0, 'r13') + load('r10', 0, 'r13'))
check('the thread\'s own block', done['loads'] == 0, done)
LOCAL = one('', 'addi r31,r1,80', 'ctx.r31.s64 = ctx.r1.s64 + 80;')
_, done = run(LOCAL + load('r11', 0, 'r31') + load('r10', 0, 'r31'))
check('a local through a register', done['loads'] == 0, done)
_, done = run(LOCAL + one('', 'mr r30,r31', 'ctx.r30.u64 = ctx.r31.u64;') + load('r11', 0, 'r30') + load('r10', 0, 'r30'))
check('... and through a copy of it', done['loads'] == 0, done)
_, done = run('\tif (ctx.cr6.gt) goto loc_82000100;\n' + LOCAL + 'loc_82000100:\n' + load('r11', 0, 'r31') + load('r10', 0, 'r31'))
check('a register that is a local on one way only is not one', done['loads'] == 1, done)
_, done = run(LOCAL + load('r31', 4, 'r3') + load('r11', 0, 'r31') + load('r10', 0, 'r31'))
check('... nor one loaded since', done['loads'] == 1, done)
_, done = run(one('', 'addi r3,r1,80', 'ctx.r3.s64 = ctx.r1.s64 + 80;') + one('', 'bl 0x82000200', 'sub_82000200(ctx, base);') +
              load('r11', 0, 'r3') + load('r10', 0, 'r3'))
check('... nor what a call left in it', done['loads'] == 1, done)
_, done = run('loc_82000050:\n' + load('r11', 0, 'r31') + load('r10', 0, 'r31') + one('', 'mr r31,r11', 'ctx.r31.u64 = ctx.r11.u64;') +
              '\tif (ctx.cr6.gt) goto loc_82000050;\n')
check('... nor a loop\'s pointer', done['loads'] == 1, done)

X = '\t// lwzx %s,r3,r4\n\tctx.%s.u64 = REX_LOAD_U32(ctx.r3.u32 + ctx.r4.u32);\n'
new, done = run(X % ('r11', 'r11') + X % ('r10', 'r10'))
check('an indexed load', done['loads'] == 1 and 'REX_LOADV_U32(ctx.r3.u32 + ctx.r4.u32)' in new, new)
_, done = run(X % ('r11', 'r11') + one('', 'li r4,8', 'ctx.r4.s64 = 8;') + X % ('r10', 'r10'))
check('... with another index', done['loads'] == 0, done)
_, done = run(A + '\t// lwz r10,0(r29)\n\tctx.r10.u64 = REX_RO_U32(0x82001000, 5);\n')
check('a load another step made a constant stays one, and is counted', done['loads'] == 0 and done['left'] == 1, done)

# The order list.
new, done = run(dai, {'sub_82000000': [(2, 'lwz r11,0(r29)')]})
want = sr.MARK + '\n' + sr.FENCE + '\n\t// lwz r11,0(r29)\n\tctx.r11.u64 = REX_LOADV_D_U32('
check('the order list: an lwsync in front of the named instruction, under a mark no reader takes for one', done['fences'] == 1 and want in new, new)
check('the mark is not a guest instruction to the readers', not re.match(r'^\t// ', sr.MARK))
new, done = run(dai, {'sub_82000000': [(2, 'lwz r11,0(r29) @sync')]})
check('... and a sync where the line says @sync (port 2053)', done['fences'] == 1 and want.replace(sr.FENCE, sr.FULL) in new and sr.FENCE not in new, new)
new, done = run(dai, {'sub_82000000': [(2, 'lwz r11,0(r29) @sync'), (2, 'lwz r11,0(r29)')]})
check('... once, for a place named both ways', want.replace(sr.FENCE, sr.FULL) in new and sr.FENCE not in new, new)
try:
    run(dai, {'sub_82000000': [(3, 'lwz r11,0(r29)')]})
    check('a line that matches nothing stops the run', False)
except SystemExit as e:
    check('a line that matches nothing stops the run', 'has no lwz r11,0(r29) #3' in str(e), e)

# What the Switch compiler makes of it.
if os.path.isfile(GXX):
    HEAD = '''
#include <cstdint>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define REX_RAW_ADDR(x) (base + (u32)(x))
#define REX_ADDR_D(r, d) (base + (uint64_t)(u32)(r) + (int64_t)(d))
#define REX_LOAD_D_U8(r, d) (*(u8*)REX_ADDR_D(r, d))
#define REX_LOAD_D_U32(r, d) __builtin_bswap32(*(u32*)REX_ADDR_D(r, d))
''' + sr.MACROS
    TWICE = '''
extern "C" u32 twice(u8* base, u64 a, u64 b) { if ((int)REX_LOAD_D_U32(a, 0) > 0) return 1; if (!REX_LOAD_D_U8(b, 36)) return 2;
  if ((int)%s_D_U32(a, 0) > 0) return 3;
  return REX_LOAD_D_U32(a, 0); }
'''
    count = {}
    with tempfile.TemporaryDirectory() as d:
        for form in ('REX_LOAD', 'REX_LOADV'):
            open(os.path.join(d, 't.cpp'), 'w').write(HEAD + TWICE % form)
            r = subprocess.run([GXX, '-std=c++20', '-O2', '-Wall', '-Wextra', '-mcpu=cortex-a57', '-S', '-o', '-', os.path.join(d, 't.cpp')], capture_output=True, text=True)
            check('compiles for the Switch: %s' % form, r.returncode == 0 and not r.stderr, r.stderr[:1500])
            count[form] = len(re.findall(r'^\tldr\t', r.stdout, re.M))
    check('the plain form reads the word once, this one twice, and the read behind it is still shared', count == {'REX_LOAD': 1, 'REX_LOADV': 2}, count)

print('second_reads_test: %s' % ('ok' if not bad else '%d FAILED' % len(bad)))
sys.exit(1 if bad else 0)
