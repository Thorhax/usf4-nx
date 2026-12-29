#!/usr/bin/env python3
"""tools/stack_forward.py: which vector loads of stack slots take the words just stored there (game-code idea 274: two or three of the
four are enough), what stops it, and --restore. The values themselves: the PC build compares every one with the load (REX_STACK_FWD_VERIFY).
  python tools/tests/stack_forward_test.py"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import stack_forward as sf  # noqa: E402

bad = []


def check(name, ok, seen=''):
    print('%-92s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


def stfs(reg, off):
    return ['\t// stfs %s,%d(r1)' % (reg, off), '\ttemp.f32 = float(ctx.%s.f64);' % reg, '\tREX_STORE_D_U32(ctx.r1.u32, %d, temp.u32);' % off]


AT = ['\t// addi r10,r1,96', '\tctx.r10.s64 = ctx.r1.s64 + 96;']
LOAD = ['\t// lvx128 v0,r0,r10', '\tea = (ctx.r10.u32) & ~0xF;', '\tsimde_mm_store_si128((simde__m128i*)ctx.v0.u8, REX_BSWAP128(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(ea))));']
VST = ['\t// stvx128 v1,r0,r8', '\tea = (ctx.r8.u32) & ~0xF;', '\tsimde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), REX_BSWAP128(simde_mm_load_si128((simde__m128i*)ctx.v1.u8)));']


def run(*parts):
    body, stats = sum(parts, []), {'sites': 0, 'functions': 0, 'captures': 0, 'words loaded': 0}
    new = sf.rewrite_function(body, stats)
    if new is not None:
        back, n = sf.restore_text('\n'.join(new))
        check('    restored', back == '\n'.join(body) and n == stats['sites'])
    return '\n'.join(new or body), stats


t, s = run(AT, stfs('f1', 96), stfs('f2', 100), stfs('f3', 104), stfs('f4', 108), LOAD)
check('four words: from the stores', s['sites'] == 1 and s['words loaded'] == 0 and 'REX_STACK_FWD4(ctx.v0, ea, (u32)(ctx.r1.u32) + (96), rex_fw0, rex_fw1, rex_fw2, rex_fw3);' in t, t)
t, s = run(AT, stfs('f1', 96), stfs('f2', 100), stfs('f3', 104), LOAD)
check('three words: the fourth is loaded alone', s['sites'] == 1 and s['words loaded'] == 1 and 'rex_fw0, rex_fw1, rex_fw2, REX_LOAD_D_U32(ctx.r1.u32, 108));' in t, t)
t, s = run(AT, stfs('f3', 104), stfs('f2', 100), LOAD)
check('two words, in any order', s['sites'] == 1 and 'REX_LOAD_D_U32(ctx.r1.u32, 96), rex_fw0, rex_fw1, REX_LOAD_D_U32(ctx.r1.u32, 108));' in t, t)
check('one word: the load stays', run(AT, stfs('f3', 104), LOAD)[1]['sites'] == 0)
check('a store through a pointer before them does no harm', run(AT, VST, stfs('f1', 96), stfs('f2', 100), stfs('f3', 104), LOAD)[1]['sites'] == 1)
t, s = run(AT, stfs('f1', 96), VST, stfs('f2', 100), stfs('f3', 104), LOAD)
check('one between them: what came before it is loaded', s['sites'] == 1 and 'REX_LOAD_D_U32(ctx.r1.u32, 96), rex_fw0, rex_fw1, REX_LOAD_D_U32(ctx.r1.u32, 108));' in t, t)
check('one after them: the load stays', run(AT, stfs('f1', 96), stfs('f2', 100), stfs('f3', 104), VST, LOAD)[1]['sites'] == 0)
check('a byte stored into the slot: the load stays', run(AT, stfs('f1', 96), stfs('f2', 100), ['\t// stb r3,101(r1)', '\tREX_STORE_D_U8(ctx.r1.u32, 101, ctx.r3.u8);'], LOAD)[1]['sites'] == 0)
t, s = run(AT, stfs('f1', 96), stfs('f2', 100), stfs('f3', 104), stfs('f4', 108), stfs('f5', 102), LOAD)
check('a word at an odd offset: the two it covers are loaded', s['sites'] == 1 and s['words loaded'] == 2 and 'REX_LOAD_D_U32(ctx.r1.u32, 100), ' in t and 'REX_LOAD_D_U32(ctx.r1.u32, 104), ' in t, t)
for name, stop in (('a label', ['loc_82000100:']), ('a call', ['\t// bl 0x82001000', '\tctx.lr = 0x82000010;', '\tsub_82001000(ctx, base);']),
                   ('a branch', ['\t// beq cr6,0x82000100', '\tif (cr6.eq) goto loc_82000100;']), ('the stack pointer moved', ['\t// addi r1,r1,112', '\tctx.r1.s64 = ctx.r1.s64 + 112;']),
                   ('the pointer changed', ['\t// lwz r10,0(r3)', '\tctx.r10.u64 = REX_LOAD_D_U32(ctx.r3.u32, 0);'])):
    check('not over ' + name, run(AT, stfs('f1', 96), stfs('f2', 100), stfs('f3', 104), stop, LOAD)[1]['sites'] == 0)
sf.LEAST = 4
check('RENUT_STACK_FORWARD_FOUR: three are not enough', run(AT, stfs('f1', 96), stfs('f2', 100), stfs('f3', 104), LOAD)[1]['sites'] == 0)
check('                          four after a store through a pointer are not either', run(AT, VST, stfs('f1', 96), stfs('f2', 100), stfs('f3', 104), stfs('f4', 108), LOAD)[1]['sites'] == 0)
print('FAIL: ' + ', '.join(bad) if bad else 'PASS')
sys.exit(bool(bad))
