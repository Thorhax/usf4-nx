#!/usr/bin/env python3
"""tools/fixed_ctx.py (game-code idea 267): what it writes, that a second run changes nothing, that --restore gives every file back, and, with
devkitA64 here, that the header's two sides compile as they should: the game's file finds its registers in x27 and saves nothing for them,
a host file's plain call of a game function goes through RexGuestCall, the same text without the option is the code of before.

    python tools/tests/fixed_ctx_test.py
"""
import os
import re
import subprocess
import sys
import tempfile

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SDK = os.path.join(TOOLS, '..', 'sdk', 'include')
GCC = next((g for g in ('C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe', '/opt/devkitpro/devkitA64/bin/aarch64-none-elf-g++') if os.path.isfile(g)), None)
bad = 0


def check(what, ok):
    global bad
    print(('ok      ' if ok else 'FAILED  ') + what)
    bad += not ok


SOURCE = '''#include "renut_funcs.0.h"
static inline void inl_sub_82000100(PPCContext& __restrict ctx, uint8_t* base) {
	ctx.r3 += 1;
}
DEFINE_REX_FUNC(sub_82000200) {
	inl_sub_82000100(ctx, base);
	__imp__sub_82000300(ctx, base);
	ctx.r3 += ctx.r4 * base[ctx.r5 & 7];
	return;
}
'''
COPY = '''// sub_82000200
#pragma once
#ifndef BANJO_HOT_ROOT_SPEC
#define BANJO_HOT_ROOT_SPEC
#endif

REX_EXTERN(__imp__sub_82000300);

namespace banjo::hot::n_82000200 {

template <class S>
static void f_sub_82000200(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s) {
	ctx.r3 = 1;
}
inline void Native(PPCContext& ctx, uint8_t* base) {
  int s = 0;
  f_sub_82000200(ctx, base, s);
}

}  // namespace banjo::hot::n_82000200
'''
FILES = {
    'renut_recomp.0.cpp': SOURCE,
    'renut_funcs.0.h': '#pragma once\n#include "renut_pch.h"\nDECLARE_REX_FUNC(sub_82000200);\nDECLARE_REX_FUNC(sub_82000300);\n',
    'renut_pch.h': '#pragma once\n#include <rex/ppc.h>\n',
    os.path.join('hot', 'n_82000200.h'): COPY,
}


def run(*args):
    p = subprocess.run([sys.executable, os.path.join(TOOLS, 'fixed_ctx.py'), *args], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


with tempfile.TemporaryDirectory() as t:
    gen = os.path.join(t, 'gen')
    os.makedirs(os.path.join(gen, 'hot'))
    for n, s in FILES.items():
        open(os.path.join(gen, n), 'w', encoding='utf-8', newline='').write(s)
    read = lambda: {n: open(os.path.join(gen, n), encoding='utf-8', newline='').read() for n in FILES}
    check('runs', run('--gen', gen)[0] == 0)
    one = read()
    src, copy = one['renut_recomp.0.cpp'], one[os.path.join('hot', 'n_82000200.h')]
    check('an inline leaf\'s argument', 'inl_sub_82000100(PPCContext& __restrict REX_CTX_NAME, uint8_t* base)' in src)
    check('calls and bodies untouched', 'inl_sub_82000100(ctx, base);' in src and 'ctx.r3 += 1;' in src)
    check('a generated file keeps its lines', src.count('\n') == SOURCE.count('\n'))
    check('the header of a generated file ends with it', one['renut_funcs.0.h'].rstrip().split('\n')[-1].startswith('#include <rex/ppc/fixed_ctx_on.h>'))
    L, O = copy.split('\n'), COPY.split('\n')
    check('a copy keeps its lines', all(l.replace('REX_CTX_NAME', 'ctx') == o or (not o and 'fixed_ctx_on.h' in l) for l, o in zip(L, O[:-1])))
    check('on in front of the declarations, off at the end', copy.index('fixed_ctx_on.h') < copy.index('REX_EXTERN(') and copy.rstrip().split('\n')[-1].startswith('#include <rex/ppc/fixed_ctx_off.h>'))
    check('the precompiled header does not declare the register', 'fixed_ctx.h' not in one['renut_pch.h'])
    run('--gen', gen)
    check('a second run changes nothing', read() == one)
    run('--gen', gen, '--restore')
    back = read()
    check('--restore gives the text back', all(back[n] == s for n, s in FILES.items() if n != 'renut_pch.h'))
    open(os.path.join(gen, 'hot', 'n_82000200.h'), 'w', encoding='utf-8', newline='').write(COPY.replace('#endif\n\nREX', '#endif\nREX'))
    code, out = run('--gen', gen)
    check('a copy of another shape is refused', code != 0 and 'no empty line' in out)

    sys.path.insert(0, TOOLS)
    import fixed_ctx_check as fc
    asm_ = lambda fn, *ins: ['0000000000001000 <%s>:\n' % fn] + ['    1000:\t%s\n' % x for x in ins]
    W, C, n = fc.look(asm_('sub_82000100', 'ldr\tx0, [x27, #16]', 'str\tx27, [sp, #24]', 'stp\tx0, x1, [x27, #32]', 'bl\t2000 <sub_82000200>') +
                      asm_('__imp__sub_82000200', 'stp\tx26, x27, [sp, #64]', 'ldp\tx26, x27, [sp, #64]') + asm_('sub_82000300', 'mov\tx27, x1') +
                      asm_('host(int)', 'mov\tx27, x1', 'bl\t3000 <RexGuestCall>') + asm_('host2()', 'bl\t2000 <__imp__sub_82000200>'))
    check('the checker: a saved and a written x27, not a read or a stored one', set(W) == {'__imp__sub_82000200', 'sub_82000300'} and n == 3)
    check('the checker: host code without the gate', dict(C) == {'host2()': {'__imp__sub_82000200'}})
    two = (asm_('sub_82000100', 'ldr\tx0, [x27, #16]') + asm_('sub_83000100', 'mov\tx27, x1', 'bl\t2000 <sub_82000100>') + asm_('sub_83000200', 'ldp\tx26, x27, [sp, #64]') +
           asm_('host3()', 'bl\t2000 <sub_83000100>') + asm_('host4()', 'bl\t2000 <sub_82000100>'))
    W, C, n = fc.look(two)
    check('the checker: a second program is named without --leave-out', set(W) == {'sub_83000100', 'sub_83000200'} and set(C) == {'host3()', 'host4()'} and n == 3)
    for what in (['83000000-8300FFFF'], ['0x83000100-0x83000200'], [r'sub_83\w+']):
        W, C, n = fc.look(two, (), fc.leaves_out(what))
        check('the checker: left out by %s, the game itself still looked at' % what[0], not W and dict(C) == {'host4()': {'sub_82000100'}} and n == 1)

    if GCC:
        # the real macros of func.h with a small context
        pre = ('#include <cstdint>\nstruct PPCContext { uint64_t r3, r4, r5; };\n#include <rex/ppc/func.h>\n'
               '#define DEFINE_REX_FUNC(n) extern "C" REX_FUNC(n) __attribute__((alias("__imp__" #n), weak)); extern "C" REX_FUNC(__imp__##n)\n')
        game = ('#define REX_GUEST_TU 1\n' + pre + 'REX_EXTERN(__imp__sub_82000300);\n#include <rex/ppc/fixed_ctx_on.h>\n' +
                re.sub(r'PPCContext& __restrict ctx', 'PPCContext& __restrict REX_CTX_NAME', SOURCE.split('\n', 1)[1]))
        host = pre + ('REX_EXTERN(__imp__sub_82000200);\nREX_EXTERN(__imp__sub_82000200);\nPPCFunc* address() { return &__imp__sub_82000200; }\n'
                      'PPCFunc& itself() { return __imp__sub_82000200; }\nvoid hook(PPCContext& ctx, uint8_t* base) { __imp__sub_82000200(ctx, base); }\n'
                      'void through(PPCFunc* f, PPCContext& ctx, uint8_t* base) { rex::ppc::CallGuest(f, ctx, base); }\n')

        def asm(text, *more):
            path = os.path.join(t, 'x.cpp')
            open(path, 'w', encoding='utf-8').write(text)
            p = subprocess.run([GCC, '-std=gnu++23', '-O2', '-D__SWITCH__', '-I' + SDK, '-S', '-o', '-', path, *more], capture_output=True, text=True)
            return p.stdout if p.returncode == 0 else 'ERROR ' + p.stderr[:1500]

        def body(text, name):
            m = re.search(r'^%s:\n(.*?)^\s*\.size\s+%s' % (re.escape(name), re.escape(name)), text, re.M | re.S)
            return m.group(1) if m else ''

        on, off = asm(game, '-DRENUT_FIXED_CTX'), asm(game)
        f = body(on, '__imp__sub_82000200')
        check('the game finds its registers in x27', '[x27' in f and not on.startswith('ERROR'))
        check('and saves no register for them', f.count('stp') + f.count('str\t') < body(off, '__imp__sub_82000200').count('stp') + body(off, '__imp__sub_82000200').count('str\t') + 1 and '[x27' not in body(off, '__imp__sub_82000200'))
        check('x27 itself is neither saved nor changed', not re.search(r'st[rp]\t[^\[]*x27|ld[rp]\t[^\[]*x27|mov\tx27', f))
        # a native that has the registers as its argument and gets a game function inlined: no promise that it is the only way to them
        guest = open(os.path.join(TOOLS, '..', 'app', 'src', 'cpu', 'banjo_hot_guest.h'), encoding='utf-8').read()
        off_ = re.search(r'#if defined\(REX_GUEST_TU\)[^\n]*\n#define __restrict\n#endif\n', guest)
        check('the copies\' files take the promise out before anything uses it', off_ and off_.start() < guest.index('#include "hot/rex_tiny.h"') and off_.start() < guest.index('REX_HOOK_RAW(SYM)'))
        trap = ('#define REX_GUEST_TU 1\n' + pre + off_.group(0) + '#include <rex/ppc/fixed_ctx_on.h>\nstatic void game(PPCContext& __restrict REX_CTX_NAME) { ctx.r3 = ctx.r3 * 7 + 1; }\n'
                '#include <rex/ppc/fixed_ctx_off.h>\nextern "C" void native(PPCContext& __restrict ctx) { ctx.r3 = 5; game(ctx); ctx.r4 = ctx.r3; }\n')
        ins = [l.split('\t')[1:] for l in body(asm(trap, '-DRENUT_FIXED_CTX', '-O3'), 'native').split('\n') if l.startswith('\t') and not l.startswith('\t.')]
        last_store = max(k for k, i in enumerate(ins) if i[0].startswith('st') and '[x27' in i[-1])
        check('what it writes before and the game after is read back', any(i[0].startswith('ld') and '[x0' in i[-1] for i in ins[last_store + 1:]) and not any(i[0] == 'stp' and '[x0' in i[-1] for i in ins))
        check('the register itself promises nothing', '__restrict rex_ctx_reg' not in open(os.path.join(SDK, 'rex', 'ppc', 'fixed_ctx.h'), encoding='utf-8').read())

        h = asm(host, '-DRENUT_FIXED_CTX')
        check('a host file compiles, declared twice', not h.startswith('ERROR') or print(h))
        check('a hook\'s call of the original goes through the gate', 'RexGuestCall' in body(h, '_Z4hookR10PPCContextPh') and 'RexGuestCall' in body(h, '_Z7throughPFvR10PPCContextPhES0_S1_'))
        check('a function\'s address is its own', '__imp__sub_82000200' in body(h, '_Z7addressv') and '__imp__sub_82000200' in body(h, '_Z6itselfv'))
        check('no symbol for the object', 'rex_guest_object_' not in h)
        # port 788: rex/ppc/function.h's GuestToHostFunction itself, with stand-ins for the thread, the memory and the arguments
        src = open(os.path.join(SDK, 'rex', 'ppc', 'function.h'), encoding='utf-8').read().replace('\r\n', '\n')
        i = src.index('template <typename T, typename TFunction, typename... TArgs>\nT GuestToHostFunction(')
        gate = ('#include <cstdint>\n#include <tuple>\n#include <type_traits>\n#include <utility>\nunion R { uint64_t u64; uint32_t u32; double f64; };\n'
                'struct PPCContext { R r1, r3, r13, f1; uint64_t fpscr; };\n#include <rex/ppc/func.h>\n'
                'namespace rex::memory { template <class T> T GuestPtr(uint8_t* b, uint32_t a) { return (T)(b + a); } }\n'
                'struct Mem { uint8_t* virtual_membase(); }; struct Kernel { Mem* memory(); };\n'
                'namespace rex::system { Kernel* kernel_state(); }\nnamespace rex::runtime { struct ThreadState { static ThreadState* Get(); PPCContext* context(); }; }\n'
                'namespace rex::ppc {\ntemplate <class T> constexpr bool is_precise_v = std::is_floating_point_v<T>;\n'
                'template <class A> void _translate_args_to_guest(PPCContext& c, uint8_t*, A& a) { c.r3.u64 = std::get<0>(a); }\n' + src[i:src.index('\n}\n', i) + 3] + '}\n'
                'using rex::ppc::GuestToHostFunction;\nREX_EXTERN(__imp__sub_82000200);\nvoid plain(PPCContext&, uint8_t*);\n'
                'extern "C" void by_pointer(PPCFunc* f) { GuestToHostFunction<void>(f, 1u); }\nextern "C" uint32_t by_name() { return GuestToHostFunction<uint32_t>(__imp__sub_82000200, 1u); }\n'
                'extern "C" void by_function() { GuestToHostFunction<void>(plain, 1u); }\n'
                'extern "C" void by_object(int* n) { GuestToHostFunction<void>([n](PPCContext& c, uint8_t*) { *n += int(c.r3.u32); }, 1u); }\n')
        h = asm(gate, '-DRENUT_FIXED_CTX')
        check('GuestToHostFunction compiles', not h.startswith('ERROR') or print(h))
        check('GuestToHostFunction: a pointer, a name and a function go through the gate', all('RexGuestCall' in body(h, f) and 'blr' not in body(h, f) for f in ('by_pointer', 'by_name', 'by_function')))
        check('GuestToHostFunction: a host object with a state does not', body(h, 'by_object') and 'RexGuestCall' not in body(h, 'by_object'))
        h = asm(gate)
        check('GuestToHostFunction without the option: called as it stands', 'RexGuestCall' not in h and re.search(r'\tbl?r\t', body(h, 'by_pointer')))

        h = asm(host)
        check('without the option a plain call', 'RexGuestCall' not in h and '__imp__sub_82000200' in body(h, '_Z4hookR10PPCContextPh'))
    else:
        print('        (no devkitA64 here: the compiled half not run)')

print('ALL OK' if not bad else 'FAILED: %d' % bad)
sys.exit(1 if bad else 0)
