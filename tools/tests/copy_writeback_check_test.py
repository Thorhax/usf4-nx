#!/usr/bin/env python3
"""Port 1240: tools/copy_writeback_check.py on small copies: a result written back at every return passes; one path that forgets it
is found (a plain return, a return behind a goto, a register a member changes by reference); one in kSkip, r1, and a return the guard
makes (s.Stopped()) are no findings; arguments that are temporaries (t_) do not shift the member's registers.
  python tools/tests/copy_writeback_check_test.py"""
import os
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import copy_writeback_check as c  # noqa: E402

failures = 0
d = tempfile.mkdtemp(prefix='copy_wb_')
HEAD = 'template <class S>\nBANJO_HOT_ROOT_SPEC static void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s) {\n'
MEMBER = ('[[gnu::always_inline]] static inline void f_sub_82000100(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s, '
          'PPCRegister& l_f1, PPCRegister& l_r3, PPCRegister& l_r4) {\n\tl_r3.s64 = 1;\n}\n')


def case(name, body, want, gpr=0x1FE0, extra=''):
    global failures
    p = os.path.join(d, 'n_82000000.h')
    open(p, 'w').write(extra + HEAD + ''.join('\t' + l + '\n' for l in body) + '}\n'
                       'inline constexpr ::banjo::hot::RegSkip kSkip = {0x%08Xu, 0x00003FE1u, {0x0ull, 0x0ull}, 0xE3u, true, true};\n' % gpr)
    got = [b[1] for b in c.left(p)[1]]
    if got != want:
        failures += 1
        print('FAIL: %s: got %s, want %s' % (name, got, want))


IN = ['PPCRegister l_r1 = ctx.r1;', 'PPCRegister l_r3 = ctx.r3;', 'PPCRegister l_r11 = ctx.r11;', 'l_r1.u64 = l_r1.u64 - 96;']
OUT = '{ ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }'
case('written back', IN + ['l_r3.s64 = 5;', OUT], [])
case('forgotten', IN + ['l_r3.s64 = 5;', '{ REX_CARD_FLUSH(); return; }'], [('r3',)])
case('one path forgets it', IN + ['if (cr6.eq) goto loc_82000040;', 'l_r3.s64 = 5;', OUT, 'loc_82000040:', 'l_r3.u64 = l_r11.u64;',
                                  '{ REX_CARD_FLUSH(); return; }'], [('r3',)])
case('the other path has it stored already', IN + ['l_r3.s64 = 5;', 'ctx.r3 = l_r3;', 'if (cr6.eq) goto loc_82000040;', 'l_r3.s64 = 6;', OUT,
                                                   'loc_82000040:', '{ REX_CARD_FLUSH(); return; }'], [])
case('a conditional return', IN + ['l_r3.s64 = 5;', 'if (cr6.eq) { REX_CARD_FLUSH(); return; }', OUT], [('r3',)])
case('dead after the function (kSkip)', IN + ['l_r11.s64 = 5;', '{ REX_CARD_FLUSH(); return; }'], [])
case('the guard\'s own return', IN + ['l_r3.s64 = 5;', 'if (s.Stopped()) return;', OUT], [])
case('the guard\'s own return, handed to a macro (2096)', IN + ['l_r3.s64 = 5;', 'REX_SKIP_STRCPY(l_r11, l_r3, BANJO_HOT_STORE_D_, 1, if (s.Stopped()) return);', OUT], [])
case('... and what follows still counts', IN + ['l_r3.s64 = 5;', 'REX_SKIP_STRCPY(l_r11, l_r3, BANJO_HOT_STORE_D_, 1, if (s.Stopped()) return);', '{ REX_CARD_FLUSH(); return; }'], [('r3',)])
call = 'f_sub_82000100(ctx, base, s, t_f1, l_r3, l_r11, rex_card_run);'
case('a member changes it by reference', IN + [call, '{ REX_CARD_FLUSH(); return; }'], [('r3',)], extra=MEMBER)
case('... written back', IN + [call, OUT], [], extra=MEMBER)
case('... into a temporary', IN + [call.replace('l_r3', 't_r3'), '{ REX_CARD_FLUSH(); return; }'], [], extra=MEMBER)
case('loaded after a real call', IN + ['l_r3.s64 = 5;', '{ ctx.r3 = l_r3; sub_82000200(ctx, base); l_r3 = ctx.r3; }', '{ REX_CARD_FLUSH(); return; }'], [])
# Rule 602g's copies (tabletennis-nx, 2026-12-28): the member has stored it, so the root does not
STORES = MEMBER.replace('l_r3.s64 = 1;', 'l_r3.s64 = 1;\n\tctx.r3 = l_r3;')
case('the member stored it itself', IN + [call, '{ REX_CARD_FLUSH(); return; }'], [], extra=STORES)
case('... on one of its ways only', IN + [call, '{ REX_CARD_FLUSH(); return; }'], [('r3',)],
     extra=MEMBER.replace('l_r3.s64 = 1;', 'l_r3.s64 = 1;\n\tif (cr6.eq) goto loc_82000104;\n\tctx.r3 = l_r3;\nloc_82000104:'))
case('a member that only reads keeps what was stored', IN + ['l_r3.s64 = 5;', 'ctx.r3 = l_r3;', call, '{ REX_CARD_FLUSH(); return; }'], [],
     extra=MEMBER.replace('l_r3.s64 = 1;', 'l_r4.u64 = l_r3.u64;'))
case('a member that only reads does not store', IN + ['l_r3.s64 = 5;', call, '{ REX_CARD_FLUSH(); return; }'], [('r3',)],
     extra=MEMBER.replace('l_r3.s64 = 1;', 'l_r4.u64 = l_r3.u64;'))
case('the context\'s own register and m_r1 as arguments', IN + [call.replace('t_f1', 'ctx.f1'), '{ REX_CARD_FLUSH(); return; }'], [('r3',)], extra=MEMBER)
case('a member overwrites the context\'s register', IN + ['l_r3.s64 = 5;', 'ctx.r3 = l_r3;', 'f_sub_82000100(ctx, base, s, t_f1, t_r3, l_r11, rex_card_run);',
                                                    '{ REX_CARD_FLUSH(); return; }'], [('r3',)], extra=MEMBER.replace('PPCRegister& l_r3, ', '').replace('l_r3.s64 = 1;', 'ctx.r3.s64 = 1;'))
case('stored by its 64 bits, by a loop\'s x_ copy, as a frame address', IN + ['l_r3.s64 = 5;', 'if (cr6.eq) goto loc_82000050;', 'ctx.r3.u64 = l_r3.u64;', 'goto loc_82000060;',
     'loc_82000050:', 'if (cr6.gt) goto loc_82000054;', 'ctx.r3 = x_r3_;', 'goto loc_82000060;', 'loc_82000054:', 'ctx.r3.u64 = REX_FRAME_ARG(rex_sp, 80);', 'loc_82000060:',
     '{ REX_CARD_FLUSH(); return; }'], [])
print('copy_writeback_check_test:', 'FAIL (%d)' % failures if failures else 'ok')
sys.exit(1 if failures else 0)
