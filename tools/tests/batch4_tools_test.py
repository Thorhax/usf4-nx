#!/usr/bin/env python3
"""Game-code batch 4 (2026-12-14): tools/late_forms.py, tiny_calls.py and hot_data_ld.py on small pieces of generated code.

Each form is written, a second run changes nothing, and --restore gives the generator's text back byte for byte; what must not
be taken is not.   python tools/tests/batch4_tools_test.py
"""
import collections
import os
import subprocess
import sys
import tempfile

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, TOOLS)
import hot_data  # noqa: E402
import hot_data_ld  # noqa: E402
import late_forms  # noqa: E402
import tiny_calls  # noqa: E402

bad = 0


def check(what, ok):
    global bad
    print(('ok      ' if ok else 'FAILED  ') + what)
    bad += not ok


def run(tool, *args):
    p = subprocess.run([sys.executable, os.path.join(TOOLS, tool), *args], capture_output=True, text=True)
    check('%s %s runs' % (tool, ' '.join(a for a in args if a.startswith('--') and a != '--gen')), p.returncode == 0)
    if p.returncode:
        print(p.stdout + p.stderr)
    return p.stdout


BODY = '''DEFINE_REX_FUNC(sub_82000100) {
	REX_FUNC_PROLOGUE();
	// blr 
	return;
}

DEFINE_REX_FUNC(sub_82000200) {
	REX_FUNC_PROLOGUE();
	// lwz r3,8(r3)
	ctx.r3.u64 = REX_LOAD_D_U32(ctx.r3.u32, 8);
	// b 0x82000300
	sub_82000300(ctx, base);
	return;
}

DEFINE_REX_FUNC(sub_82000300) {
	REX_FUNC_PROLOGUE();
loc_82000304:
	// addi r3,r3,-1
	ctx.r3.s64 = ctx.r3.s64 + -1;
	// bne cr6,0x82000304
	if (!ctx.cr6.eq) goto loc_82000304;
	// blr 
	return;
}

DEFINE_REX_FUNC(sub_82000600) {
	REX_FUNC_PROLOGUE();
	// li r3,1
	ctx.r3.s64 = 1;
	// b 0x82000100
	REX_INL(sub_82000100)(ctx, base);
	return;
}

DEFINE_REX_FUNC(sub_82000400) {
	REX_FUNC_PROLOGUE();
	REX_R1_LOCAL();
	// stwu r1,-96(r1)
	ea = -96 + r1l.u32;
	REX_STORE_U32(ea, r1l.u32);
	r1l.u64 = ea; REX_R1_SYNC();  // game-code idea 41
	// slw r11,r10,r9
	ctx.r11.u64 = ctx.r9.u8 & 0x20 ? 0 : (ctx.r10.u32 << (ctx.r9.u8 & 0x3F));
	// cntlzw r11,r11
	ctx.r11.u64 = ctx.r11.u32 == 0 ? 32 : __builtin_clz(ctx.r11.u32);
	// blr 
	return;
}
'''
COPY = '''namespace banjo::hot::n_82000500 {
template <typename S> void f_sub_82000500(PPCContext& ctx, uint8_t* base, S& s) {
	if (REX_PROMOTED_IS(ctr.u32, 0x82000100u)) [[likely]] { __imp__sub_82000100(ctx, base); } else { REX_CALL_INDIRECT_FUNC_AT(0x82000500, 1, ctr.u32); }
	{ if (s.Open()) return; ctx.r3 = l_r3; __imp__sub_82000200(ctx, base); l_r3 = ctx.r3; }
	{ if (s.Open()) return; __imp__sub_82000300(ctx, base); }
	{ if (s.Open()) return; sub_82000100(ctx, base); }
	{ if (s.Open()) return; __imp__sub_82000600(ctx, base); }
	__imp__KfLowerIrql(ctx, base);
}
void o_sub_82000500(PPCContext& ctx, uint8_t* base) {
	__imp__sub_82000100(ctx, base);
}
}
'''
with tempfile.TemporaryDirectory() as t:
    gen = os.path.join(t, 'gen')
    os.makedirs(os.path.join(gen, 'hot'))
    files = {'renut_recomp.0.cpp': BODY, os.path.join('hot', 'n_82000500.h'): COPY, 'renut_pch.h': '#pragma once\n'}
    for n, s in files.items():
        open(os.path.join(gen, n), 'w', encoding='utf-8', newline='').write(s)
    read = lambda: {n: open(os.path.join(gen, n), encoding='utf-8', newline='').read() for n in files}
    run('late_forms.py', '--gen', gen)
    run('tiny_calls.py', '--gen', gen)
    one = read()
    g, c = one['renut_recomp.0.cpp'], one[os.path.join('hot', 'n_82000500.h')]
    check('the frame in 64 bits', 'r1l.u64 = r1l.u64 - 96;' in g and 'REX_STORE_D_U32(r1l.u32, -96, r1l.u32);  // stack' in g)
    check('the shift and the zeros', 'uint32_t(uint64_t(ctx.r10.u32) << (ctx.r9.u8 & 0x3F))' in g and 'REX_CNTLZW(ctx.r11.u32)' in g)
    check('the last branch of a promoted call', 'REX_CALL_INDIRECT_FUNC_AT_COLD(0x82000500, 1' in c)
    check('tiny functions as text', c.count('REX_TINY(__imp__sub_82000100)') == 1 and 'REX_TINY(__imp__sub_82000200)' in c)
    check('a function that names an inline leaf is not taken', 'REX_TINY(__imp__sub_82000600)' not in c and '__imp__sub_82000600(ctx, base);' in c)
    check('a loop is not taken', 'REX_TINY(__imp__sub_82000300)' not in c)
    check('a call that may be a hook is not taken', '{ if (s.Open()) return; sub_82000100(ctx, base); }' in c)
    check('an interrupt level inline', 'REX_TINY(__imp__KfLowerIrql)(ctx, base);' in c)
    check('the reference form untouched', c[c.index('void o_sub'):].count('\t__imp__sub_82000100(ctx, base);') == 1)
    h = open(os.path.join(gen, 'hot', 'rex_tiny.h'), encoding='utf-8').read()
    check('no inline leaf in the header', 'REX_INL' not in h and 'inl_sub_' not in h)
    check('the header holds what the copies name', 'tiny_sub_82000100(' in h and 'tiny_sub_82000200(' in h and 'REX_EXTERN(sub_82000300);' in h and 'tiny_sub_82000300(' not in h)
    # in the order post_codegen.py runs them: the last one written is the first taken back
    run('tiny_calls.py', '--gen', gen, '--restore')
    run('late_forms.py', '--gen', gen, '--restore')
    check('the generator\'s text back', read() == files)
    run('late_forms.py', '--gen', gen)
    run('tiny_calls.py', '--gen', gen)
    check('the same text again', read() == one)
    run('late_forms.py', '--gen', gen)
    check('a second run changes nothing', read() == one)

    lst, ld, out = (os.path.join(t, n) for n in ('list.txt', 'in.ld', 'out.ld'))
    open(lst, 'w').write('# a comment\n[read]\n.data.b 1 90\n.bss.p 8 80\n.data.big 64 70\n.bss.w 4 60\n[renut render]\n.bss.own 8 5\n')
    open(ld, 'w').write('.data :\n{\n\t*(.data .data.* .gnu.linkonce.d.*)\n} :data\n')
    run('hot_data_ld.py', '--ld', ld, '--list', lst, '--out', out)
    s = open(out).read()
    at = [s.index('*(%s ' % n) for n in ('.bss.p', '.bss.w', '.data.b', '.data.big', '.bss.own')]
    check('large ones before small ones in a line, whole lines last', at == sorted(at))
    check('each group on a line of its own', s[at[3]:at[4]].count('ALIGN(64)') == 1 and s.index('ALIGN(64)') < at[0])
    check('the rest behind them', s.index('*(.data .data.*') > at[4])
    # Port 1469 (host code round, idea 6675): --no-fini-array takes one output section out and nothing else.
    fini = '.fini_array :\n{\n\tKEEP( *(SORT_BY_INIT_PRIORITY(.fini_array.*)) )\n\tKEEP( *(.fini_array .dtors) )\n} :data\n'
    init = '.init_array :\n{\n\tKEEP( *(.init_array .ctors) )\n} :data\n'
    rest = '.data :\n{\n\t*(.data .data.* .gnu.linkonce.d.*)\n} :data\n'
    open(ld, 'w').write(init + fini + rest)
    run('hot_data_ld.py', '--ld', ld, '--list', lst, '--out', out)
    kept = open(out).read()
    said = run('hot_data_ld.py', '--ld', ld, '--list', lst, '--out', out, '--no-fini-array')
    s = open(out).read()
    check('the destructor list stays without the switch', fini in kept)
    check('the destructor list goes, all else stays',
          s == kept.replace(fini.rstrip('\n'), '/DISCARD/ : { *(.fini_array .fini_array.* .dtors .dtors.*) }') and init in s and 'no .fini_array' in said)
    open(ld, 'w').write(init + rest)
    said = run('hot_data_ld.py', '--ld', ld, '--list', lst, '--out', out, '--no-fini-array')
    check('a script without the list is left alone', '/DISCARD/' not in open(out).read() and 'not found' in said)
    open(ld, 'w').write('.data : { *(.data*) }\n')
    p = subprocess.run([sys.executable, os.path.join(TOOLS, 'hot_data_ld.py'), '--ld', ld, '--list', lst, '--out', out + '2'], capture_output=True, text=True)
    check('a linker script of another shape is refused', p.returncode != 0 and not os.path.exists(out + '2'))

I = [(0, 'adrp', 'x1, 0x5000'), (4, 'add', 'x2, x1, #0x40'), (8, 'ldrb', 'w3, [x2, #4]'), (12, 'str', 'w3, [x1, #16]'), (16, 'ldaxr', 'w4, [x2]'),
     (20, 'mov', 'x19, x2'), (24, 'bl', '0x900'), (28, 'ldr', 'w0, [x19]'), (32, 'ldr', 'w0, [x2]')]
got = [(a, k) for _, a, k in hot_data.accesses(I)]
check('uses of globals followed', (0x5044, 'r') in got and (0x5010, 'w') in got and (0x5040, 'a') in got and (0x5040, 'r') in got and got.count((0x5040, 'r')) == 1)
check('a thread without its instance', hot_data.group_of('XT@82225E10#8DA') == 'XT@82225E10' and hot_data.group_of('Main XThread (F') == 'Main XThread')
print('FAILED: %d' % bad if bad else 'ALL OK')
sys.exit(bad != 0)
