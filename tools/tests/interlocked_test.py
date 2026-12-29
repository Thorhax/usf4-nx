#!/usr/bin/env python3
"""tools/interlocked.py and rex/ppc/interlocked.h (game-code idea 207): which loops become one line and what it says, what is
refused, that --restore gives the text back; and the Switch compiler's code for each form: one prefetch for a store, one
exclusive load, one exclusive store, the arithmetic between them, the registers the old loop leaves.
  python tools/tests/interlocked_test.py"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import interlocked as il  # noqa: E402
import collections  # noqa: E402

GXX = 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe'
bad = []


def check(name, ok, seen=''):
    print('%-86s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


def loop(middle, store, word='r10', ptr='r11', guard=False, between=''):
    g, e = ('{ if (s.Open()) return; ', ' }') if guard else ('', '')
    return ('f_sub_82000000() {\nloc_82000010:\n' + ('\ts.Hit(3);\n' if guard else '') + '\tREX_LOOP_BARRIER();\n\tea = %s.u32;\n' % ptr +
            '\t%sreserved.u32 = *(uint32_t*)REX_RAW_ADDR(ea);%s\n\t%s.u64 = __builtin_bswap32(reserved.u32);\n' % (g, e, word) + middle + between +
            '\tea = %s.u32;\n\tcr0.lt = 0;\n\tcr0.gt = 0;\n' % ptr +
            '\t%scr0.eq = REX_GUEST_CAS_C(ea, reinterpret_cast<uint32_t*>(REX_RAW_ADDR(ea)), reserved.s32, __builtin_bswap32(%s.s32));%s\n' % (g, store, e) +
            '\tcr0.so = xer.so;\n\tif (!cr0.eq) goto loc_82000010;\n\treturn;\n}\n')


def run(text):
    st = collections.Counter()
    new = il.one(text, st)
    ops = re.findall(r'\t(REX_INTERLOCKED_\w+\(.*\);)', new)
    return new, ops, st


for name, text, want in (
        ('increment', loop('\tr10.s64 = r10.s64 + 1;\n', 'r10'), 'REX_INTERLOCKED_ADD(r10, r10, reserved, ea, 1, REX_CARD);'),
        ('decrement in a copy', loop('\tl_r9.s64 = l_r9.s64 + -1;\n', 'l_r9', 'l_r9', 'll_r8', True), 'REX_INTERLOCKED_ADD(l_r9, l_r9, reserved, ea, -1, REX_CARD);'),
        ('exchange and add, the sum in a register of its own', loop('\tr4.u64 = r8.u64 + r10.u64;\n', 'r4'), 'REX_INTERLOCKED_ADD(r10, r4, reserved, ea, r8.s64, REX_CARD);'),
        ('exchange', loop('', 'r31'), 'REX_INTERLOCKED_SET(r10, reserved, ea, r31.u32, REX_CARD);'),
        ('a sum that grows with every failed turn', loop('\tr4.u64 = r4.u64 + r10.u64;\n', 'r4'), 'REX_INTERLOCKED_SOON(r11.u32);'),
        ('the word twice', loop('\tr10.u64 = r10.u64 + r10.u64;\n', 'r10'), 'REX_INTERLOCKED_SOON(r11.u32);'),
        ('another value stored than the sum', loop('\tr10.s64 = r10.s64 + 1;\n', 'r9'), 'REX_INTERLOCKED_SOON(r11.u32);'),
        ('something else in the loop', loop('\tr10.s64 = r10.s64 + 1;\n', 'r10', between='\tr5.s64 = r5.s64 + 1;\n'), 'REX_INTERLOCKED_SOON(r11.u32);'),
        ('the sum over the address', loop('\tr11.s64 = r10.s64 + 1;\n', 'r11'), 'REX_INTERLOCKED_SOON(r11.u32);'),
        ('compare and exchange', loop('\tcr6.compare<int32_t>(r10.s32, r29.s32, xer);\n\tif (!cr6.eq) goto loc_82000099;\n', 'r31'), 'REX_INTERLOCKED_SOON(r11.u32);')):
    new, ops, _ = run(text)
    check(name, ops == [want], ops)
    check('    restored to the byte', il.restore(new) == text)
    check('    a second run changes nothing', il.one(il.restore(new), collections.Counter()) == new)
for what, first in (('', '\tREX_PF_TRAIL(r11.u32, 0x82000018u, 0);\n'), (' on trial', '\tREX_PF_TRAIL(r11.u32, 0x82000018u, 1);\n')):
    text = loop('\tr10.s64 = r10.s64 + 1;\n', 'r10').replace('\tea = ', first + '\tea = ', 1)
    new, ops, _ = run(text)
    check('port 1856: a trail rule%s in the loop' % what, ops == ['REX_INTERLOCKED_ADD(r10, r10, reserved, ea, 1, REX_CARD);'] and new.count(first) == 1 and
          new.index(first) < new.index('#if defined(REX_INTERLOCKED)') and il.restore(new) == text, ops)
check('the guard\'s reference body stays', run(loop('\tr10.s64 = r10.s64 + 1;\n', 'r10').replace('f_sub', 'void o_sub'))[1] == [])

CODE = '''
#include <cstdint>
typedef uint32_t u32;
union R { uint64_t u64; int64_t s64; uint32_t u32; int32_t s32; };
extern unsigned char* g_base;
#define REX_RAW_ADDR(x) (base + (u32)(x))
#define REX_GUEST_CAS_ORDER %s
#include <rex/ppc/interlocked.h>
#if !defined(REX_INTERLOCKED)
#error not here
#endif
#define NO_CARD(x) ((void)0)
extern "C" uint64_t inc(unsigned char* base, u32 ea) { R t, s; REX_INTERLOCKED_ADD(t, t, s, ea, 1, NO_CARD); return t.u64; }
extern "C" uint64_t dec(unsigned char* base, u32 ea) { R t, s; REX_INTERLOCKED_ADD(t, t, s, ea, -1, NO_CARD); return t.u64; }
extern "C" uint64_t xadd(unsigned char* base, u32 ea, R k, uint64_t* sum) { R t, s, r; REX_INTERLOCKED_ADD(t, r, s, ea, k.s64, NO_CARD); *sum = r.u64; return t.u64; }
extern "C" uint64_t xchg(unsigned char* base, u32 ea, R v) { R t, s; REX_INTERLOCKED_SET(t, s, ea, v.u32, NO_CARD); return t.u64; }
extern "C" void soon(unsigned char* base, u32 ea) { REX_INTERLOCKED_SOON(ea); }
'''
with tempfile.TemporaryDirectory() as d:
    for order, ld in (('__ATOMIC_RELAXED', 'ldxr'), ('__ATOMIC_ACQUIRE', 'ldaxr')):
        open(os.path.join(d, 't.cpp'), 'w').write(CODE % order)
        r = subprocess.run([GXX, '-std=c++20', '-O2', '-Wall', '-Wextra', '-mcpu=cortex-a57', '-I' + os.path.join(ROOT, 'sdk', 'include'), '-S', '-o', '-', os.path.join(d, 't.cpp')],
                           capture_output=True, text=True)
        check('compiles for the Switch, %s' % order, r.returncode == 0 and not r.stderr, r.stderr[:1500])
        F = {}
        for l in r.stdout.splitlines():
            m = re.match(r'^(\w+):$', l)
            if m and m.group(1) in ('inc', 'dec', 'xadd', 'xchg', 'soon'):
                cur = F.setdefault(m.group(1), [])
            elif re.match(r'^\t(?!\.)', l) and F:
                cur.append(l.split('//')[0].strip().replace('\t', ' '))
            elif re.match(r'^\d+:\t', l):
                cur.append(l.split('\t', 1)[1].strip().replace('\t', ' '))
        F = {k: [x for x in v if x.strip()] for k, v in F.items()}
        ops = {k: [x.split()[0] for x in v] for k, v in F.items()}
        for k, mid in (('inc', ['rev', 'add', 'rev']), ('dec', ['rev', 'sub', 'rev']), ('xadd', ['rev', 'add', 'rev']), ('xchg', [])):
            o = ops.get(k, [])
            i = o.index(ld) if ld in o else 0
            check('%s: %s' % (k, '; '.join(F.get(k, []))[:170]), o[i - 1:i + 3 + len(mid)] == ['prfm', ld] + mid + ['stxr', 'cbnz'] and o.count(ld) == 1, o)
        for k in ('inc', 'dec', 'xadd'):      # game-code idea 253: both values come out of the loop, nothing is made again behind it
            o = ops.get(k, [])
            after = o[o.index('cbnz') + 1:] if 'cbnz' in o else ['none']
            check('%s: nothing made again behind the loop' % k, not set(after) & {'rev', 'add', 'sub', 'none'}, after)
        check('soon', 'prfm' in ops.get('soon', []), ops)
    # Port 1036: the accesses around an acquire form stay on their side of it, and the run-time switch reaches these forms.
    ORDER = """
extern "C" uint32_t around(unsigned char* base, u32 ea) { R t, s; const u32* const guest = (const u32*)REX_RAW_ADDR(ea);
  const u32 a = guest[2]; REX_INTERLOCKED_%s; const u32 b = guest[2]; return a + b + t.u32; }
"""
    def asm(order, form, *defines):
        open(os.path.join(d, 'o.cpp'), 'w').write(CODE % order + ORDER % form)
        r = subprocess.run([GXX, '-std=c++20', '-O2', '-Wall', '-Wextra', '-mcpu=cortex-a57', '-D__SWITCH__', *defines,
                            '-I' + os.path.join(ROOT, 'sdk', 'include'), '-S', '-o', '-', os.path.join(d, 'o.cpp')], capture_output=True, text=True)
        check('compiles: %s' % ' '.join([order, form, *defines]), r.returncode == 0 and not r.stderr, r.stderr[:1500])
        text = r.stdout.split('\naround:')[-1].split('.size\taround')[0]
        return re.findall(r'(?m)^(?:\d+:)?\t(?!\.)(\w[\w.]*)', text), text
    for form in ('ADD(t, t, s, ea, 1, NO_CARD)', 'ADD(t, t, s, ea, -1, NO_CARD)', 'SET(t, s, ea, 5, NO_CARD)'):
        for extra in ((), ('-DREX_INTERLOCKED_SUM_AGAIN',)):
            o, _ = asm('__ATOMIC_ACQUIRE', form, *extra)
            end = o.index('cbnz') if 'cbnz' in o else 0
            check('acquire: the load behind it is made behind it', 'ldr' in o[end:] and 'ldaxr' in o and 'stxr' in o, o)
            o, _ = asm('__ATOMIC_RELAXED', form, *extra)
            check('relaxed: one load serves both, no switch read', o.count('ldr') == 1 and 'ldxr' in o and 'stxr' in o, o)
            o, text = asm('__ATOMIC_RELAXED', form, '-DREX_GUEST_CAS_RUNTIME_SWITCH', *extra)
            check('the switch: both forms, the strict one ldaxr / stlxr and the old barrier behind its key',
                  {'ldxr', 'stxr', 'ldaxr', 'stlxr', 'dmb'} <= set(o) and 'g_rex_guest_cas_seq_cst' in text and
                  'g_rex_atomic_legacy_barrier' in text, o)
print('FAIL: ' + ', '.join(bad) if bad else 'PASS')
sys.exit(bool(bad))
