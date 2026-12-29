#!/usr/bin/env python3
"""renut-ultimate (2026-12-27, ports 1288, 1560, 1561): every page a guest store writes to has a store card marked for it, on its own or kSpill bytes in front.

The reset guard (app/src/cpu/reset_guard.h) skips the walk over a list whose pages are ARMED: nobody has stored to them. It asks for the page in front of an object only
when the object's places begin in their page's first kSpill bytes, so a mark on page P speaks for page P + 1's first kSpill bytes and no more. (Renut's own checks look at the
page in front always and do not need this.) Whatever writes marks into the generated text has to keep that rule: tools/store_cards.py, gen_card_runs.py, card_order.py,
card_spill.py, codegen_batch8.py, codegen_batch9.py's rules.

  python tools/tests/card_pages_test.py                                  the small cases below, on made-up text
  python tools/tests/card_pages_test.py --gen app/generated [--jobs 4]   and every function of that tree (hot/*.h: the f_ form that runs; *_recomp.*.cpp)
       --src app/src, --sdk sdk/include: where the macros stand (default: beside --gen)   --only 82271460,...   --list N   --hot / --cpp   --before-order

How it reads a function: tools/card_pages.py, which tools/card_spill.py asks, too, and which gives a store without a mark one of its own. A byte b is spoken for by a mark
m <= b with b - m <= kSpill, or by two marks m1 <= b <= m2 no further than 4 KB apart. What is still on the list at a call out of the function's own members, at an order for other threads or at a return:
  front     only a mark more than kSpill bytes in front: the page of the byte may have none (the fault of batch 9's i842h and i830b's walk)
  behind    only a mark behind the byte
  none      no mark on this way (the registers' values say nothing about a stack or an image address)
  unknown   a statement that stores and that card_pages.py cannot read: teach it there
  macro     a store macro that carries its own mark (.._C) marks another address than the store's (i832 inside i842h)
  order     a mark in front of its store (tools/card_order.py turns them round; --before-order: not asked)
Left out: stores to the stack (REX_R1, REX_SD, r1 plus a constant, the __save.. helpers: no card by design), to the image's own data (0x82000000 to 0x9FFFFFFF), REX_DEAD_SAVE / REX_CHAIN_STORE (no store in
the form that runs), the constant memcpy / memset helpers (rex/ppc/memcalls.h: addresses below 0x7F000000 or in the image, no page anybody asks about: checked in its text) and the
MMIO forms. Hand-written natives (app/src/cpu/hot) are C++ and not read. A second page reached by a store of up to 16 bytes is within kSpill. No game address, no list of exceptions."""
import argparse, collections, glob, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, '..'))
from card_pages import KSPILL, call, linear, own_marks, scan


# ---- the macros ----------------------------------------------------------------------------------------------------------------------------------------------------------------
def card_d0(t):
    """how far above its register a store of these macros may lie and still look at the register's own page: i842i's limit, 0 for its plain form (always the store's own byte), None without the name"""
    m = re.search(r'^#define REX_CARD_D0\(d\) \(\(unsigned\)\(d\) <= (\d+)u \? 0u : \(unsigned\)\(d\)\)', t, re.M)
    return int(m.group(1)) if m else 0 if re.search(r'^#ifndef REX_CARD_D0\b[^\n]*\n#define REX_CARD_D0\(d\) \(u32\)\(d\)', t, re.M) else None


def macro_faults(text, near=None):
    """store macros with a mark of their own whose mark is not the store's first byte; near: card_d0 of renut_pch.h, which every copy's unit reads first"""
    t = text.replace('\r\n', '\n'); bad = []; n = 0
    if near is None: near = card_d0(t)
    for m in re.finditer(r'^[ \t]*#[ \t]*define[ \t]+((?:BANJO_HOT|REX)_STORE_(D_)?\w+_C)\(([^)]*)\)((?:[^\n]*\\\n)*[^\n]*)', t, re.M):
        name, d, par, body = m.groups(); P = [x.strip() for x in par.split(',')]; body = body.replace('\\\n', ' '); ali = {}
        if 'MM_STORE' in name: continue
        for v, e in re.findall(r'const u32 (\w+) = \(u32\)\((\w+)\);', body): ali[v] = e
        k = body.find('REX_CARD(')
        if k < 0: bad.append((name, 'no mark')); continue
        a = call(body[k:]); e = linear(a[1][0]) if a else None; n += 1
        want = sorted(P[:2] if d else P[:1])
        if near is not None and near + 16 <= KSPILL and a and re.fullmatch(r'\(u32\)\(%s\) \+ REX_CARD_D0\(%s\)' % tuple(P[:2]), a[1][0]): continue   # (the register's own page for the stores right behind it)
        if not isinstance(e, tuple) or e[1] != 0 or sorted(ali.get(x, x) for x in e[0]) != want: bad.append((name, ' '.join(body.split())[:200]))
    return bad, n


def all_macros(gen, src, sdk):
    bad = []; n = 0; q = os.path.join(gen, 'renut_pch.h'); near = card_d0(open(q, encoding='utf-8').read().replace('\r\n', '\n')) if os.path.exists(q) else None
    files = [q] + glob.glob(os.path.join(gen, '*_pch.h')) + [os.path.join(src, 'cpu', x) for x in ('banjo_hot_common.h', 'banjo_hot_prelude.h', 'banjo_hot_card_runs.h')]
    for p in sorted(set(files)):
        if os.path.exists(p):
            t = open(p, encoding='utf-8').read(); b, k = macro_faults(t, near); bad += [(os.path.basename(p),) + x for x in b]; n += k
            m = re.search(r'#define REX_BULK_CARDS_ ((?:[^\n]*\\\n)*[^\n]*)', t.replace('\r\n', '\n'))
            if 'RexBulkFill' in t and not (m and re.search(r'add x3, x3, #4096\\n.*b\.lo 20b', m.group(1), re.S)): bad.append((os.path.basename(p), 'RexBulkFill', 'no look at the card of every page it filled'))
    p = os.path.join(sdk, 'rex', 'ppc', 'memcalls.h')
    if os.path.exists(p):
        t = open(p, encoding='utf-8').read()
        if not re.search(r'return x <= 0x7F000000u - N \|\| x - 0x80000000u <= 0x20000000u - N;', t): bad.append(('memcalls.h', 'PlainRange', 'not the two ranges without cards this test takes for granted'))
    p = os.path.join(src, 'cpu', 'reset_guard.h')
    if os.path.exists(p):
        m = re.search(r'\bkSpill = (\d+)', open(p, encoding='utf-8').read())
        if m and int(m.group(1)) != KSPILL: bad.append(('reset_guard.h', 'kSpill', '%s here, %d in this test' % (m.group(1), KSPILL)))
    return bad, n


def _one(job):
    try: return job[0], scan(*job)
    except StopIteration as e: raise RuntimeError(job[0]) from e   # (inside a pool's map it would end the list without a word)


def tree(a):
    gen = os.path.abspath(a.gen); app = os.path.dirname(gen); src = a.src or os.path.join(app, 'src'); sdk = a.sdk or os.path.join(os.path.dirname(app), 'sdk', 'include')
    if not os.path.isdir(os.path.join(src, 'cpu')): src = os.path.join(HERE, '..', '..', 'app', 'src')
    if not os.path.isdir(sdk): sdk = os.path.join(HERE, '..', '..', 'sdk', 'include')
    bad, n = all_macros(gen, src, sdk); print('macros: %d store macros mark their own first byte, %d do not' % (n - len(bad), len(bad)))
    for x in bad: print('  macro  %s: %s: %s' % x)
    J = [(p, True) for p in sorted(glob.glob(os.path.join(gen, 'hot', 'n_*.h')))] * (not a.cpp) + [(p, False) for p in sorted(glob.glob(os.path.join(gen, '*_recomp.*.cpp')))] * (not a.hot)
    if a.only: J = [j for j in J if any(x in j[0] for x in a.only.split(','))]
    if not J: print('no files'); return 1
    num = collections.Counter(); K = collections.Counter(); shown = collections.Counter()
    if a.jobs > 1:
        import multiprocessing; pool = multiprocessing.Pool(a.jobs); it = pool.imap(_one, J, chunksize=8)
    else: it = map(_one, J)
    seen = 0
    for p, (R, c) in it:
        seen += 1
        num += c
        for kind, f, k, at, why, far, t in sorted(R, key=lambda r: r[2]):
            if kind == 'order' and a.before_order: K['(order)'] += 1; continue
            K[kind] += 1; shown[kind] += 1
            if shown[kind] <= a.list: print('  %-8s %s:%d %s%s: %s  [%s, line %d]' % (kind, os.path.basename(p), k, f, '' if far is None else ' (%d bytes behind)' % far, t, why, at))
    if seen != len(J): print('  only %d of %d files looked at' % (seen, len(J))); K['lost'] += 1
    print('%d files, %d functions, %d stores with a page to mark, %d marks: %s' % (len(J), num['functions'], num['stores'], num['marks'], ', '.join('%s %d' % x for x in sorted(K.items())) or 'every store\'s page is spoken for'))
    return 1 if bad or any(k[0] != '(' for k in K) else 0


# ---- the small cases -----------------------------------------------------------------------------------------------------------------------------------------------------------
def small():
    H = 'template <class S>\nBANJO_HOT_ROOT_SPEC static void f_sub_82000000(PPCContext& ctx, uint8_t* base, S& s) {\n%s\n}\n'
    S = lambda r, d, c='': '\tBANJO_HOT_STORE_D_U32%s(%s.u32, %d, r4.u32);\n\tif (s.Stopped()) return;' % (c, r, d)
    C = lambda r, d: '\tREX_CARD((u32)(%s.u32) + (u32)(%d));' % (r, d)
    M = '[[gnu::always_inline]] static inline void f_sub_82000100(PPCContext& ctx, uint8_t* base, S& s, PPCRegister& l_r3, u32& rex_card_run) {\n%s\n}\n'
    cases = [
        ('a store with its own mark', [S('r3', 2000, '_C')], []),
        ('a group within 256 bytes', [S('r3', 8), S('r3', 200), C('r3', 8)], []),
        ('a group longer than that', [S('r3', 8), S('r3', 1000), C('r3', 8)], ['front']),
        ('and with a mark at its end', [S('r3', 8), S('r3', 600), S('r3', 1000), '\tREX_CARD((u32)(r3.u32) + (u32)(8)); REX_CARD((u32)(r3.u32) + (u32)(1003)); /* the group\'s end */'], []),
        ('two marks more than a page apart', [S('r3', 8), S('r3', 3000), S('r3', 5000), C('r3', 8), C('r3', 5000)], ['front']),
        ('the register\'s own page (i832, i826)', [S('r3', 2000), '\tREX_CARD(r3.u64);'], ['front']),
        ('no mark', [S('r3', 8)], ['none']),
        ('a prepared base (5456), marked behind', ['\tBANJO_HOT_STORE_B_U64(rex_bd0_, REX_RQ(%s), 80, r10.u64);' % 'r3', C('r3', 80)], []),
        ('a prepared base, no mark', ['\tBANJO_HOT_STORE_B_U64(rex_bd0_, REX_RQ(%s), 80, r10.u64);' % 'r3'], ['none']),
        ('a prepared base, the mark of another offset', ['\tBANJO_HOT_STORE_B_U64(rex_bd0_, REX_RQ(%s), 80, r10.u64);' % 'r3', C('r3', 5000)], ['behind']),
        ('a prepared base on the stack', ['\tBANJO_HOT_STORE_B_U64(rex_bd0_, REX_RQ(%s), 80, r10.u64);' % 'l_r1'], []),
        ('a prepared base, the group\'s span', ['\tBANJO_HOT_STORE_B_U32(rex_bd0_, REX_RQ(%s), 80, r10.u32);' % 'r3', S('r3', 8), C('r3', 8)], []),
        ('a run of vectors off one base (808b)', ['\tea = (r3.u32 + 32u) & ~0xF;', '\trex_vb0 = REX_ADDR_D((u32)(ea), 0); if (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)(rex_vb0 + (0)), l_v0);', '\tea = (r3.u32 + 48u) & ~0xF;', '\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)(rex_vb0 + (16)), l_v0);', '\tREX_CARD((u32)(r3.u32) + (u32)(32));'], []),
        ('a byte pointer moved on by a number (2096): the block behind the marked one', ['\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)(REX_RAW_ADDR((r3.u32) & ~0xF) + 16), l_v0);', C('r3', 0)], []),
        ('and no mark', ['\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)(REX_RAW_ADDR((r3.u32) & ~0xF) + 16), l_v0);'], ['none']),
        ('and a page away from the mark', ['\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)(REX_RAW_ADDR((r3.u32) & ~0xF) + 4096), l_v0);', C('r3', 0)], ['front']),
        ('and on the stack', ['\tsimde_mm_store_si128((simde__m128i*)(REX_RAW_ADDR((l_r1.u32) & ~0xF) + 16), l_v0);'], []),
        ('moved on in blocks, not bytes: not read', ['\tsimde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(r3.u32) + 1, l_v0);', C('r3', 0)], ['unknown']),
        ('nor with the cast inside the brackets', ['\tsimde_mm_store_si128(((simde__m128i*)REX_RAW_ADDR(r3.u32) + 1), l_v0);', C('r3', 0)], ['unknown']),
        ('nor moved on by a register', ['\tsimde_mm_store_si128((simde__m128i*)(REX_RAW_ADDR(r3.u32) + r5.u32), l_v0);', C('r3', 0)], ['unknown']),
        ('and no mark', ['\tea = (r3.u32 + 32u) & ~0xF;', '\trex_vb0 = REX_ADDR_D((u32)(ea), 0); if (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)(rex_vb0 + (0)), l_v0);'], ['none']),
        ('the last one a page away from the mark', ['\tea = (r3.u32 + 32u) & ~0xF;', '\trex_vb0 = REX_ADDR_D((u32)(ea), 0); if (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)(rex_vb0 + (0)), l_v0);', '\tea = (r3.u32 + 4128u) & ~0xF;', '\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)(rex_vb0 + (4096)), l_v0);', '\tREX_CARD((u32)(r3.u32) + (u32)(32));'], ['front']),
        ('its base made behind a label', ['loc_1:', '\tea = (r3.u32 + 48u) & ~0xF;', '\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)(rex_vb0 + (16)), l_v0);', '\tREX_CARD((u32)(r3.u32) + (u32)(48));'], []),
        ('the upper half is zero (5426)', ['\tBANJO_HOT_STORE_D_U32(REX_RQZ(r3), 8, r10.u32);', C('r3', 8)], []),
        ('and no mark', ['\tBANJO_HOT_STORE_D_U32(REX_RQZ(r3), 8, r10.u32);'], ['none']),
        ('a field of the context as itself (1273), its own mark', ['\tBANJO_HOT_STORE_D_U32_C(REX_RQZ(ctx.r8), 12, r11.u32);'], []),
        ('marked behind', ['\tBANJO_HOT_STORE_D_U32(REX_RQZ(ctx.r8), 12, r11.u32);', C('ctx.r8', 12)], []),
        ('and no mark', ['\tBANJO_HOT_STORE_D_U32(REX_RQZ(ctx.r8), 12, r11.u32);'], ['none']),
        ('the same behind a call (5324, 5426)', ['\tBANJO_HOT_STORE_D_U32(REX_RQEZ(r3, 2), 8, r10.u32);', '\tBANJO_HOT_STORE_D_U32(REX_R1EZ(l_r1, 2), 80, r10.u32);', C('r3', 8)], []),
        ('and no mark', ['\tBANJO_HOT_STORE_D_U32(REX_RQEZ(r3, 2), 8, r10.u32);'], ['none']),
        ('in front of the register (5530)', ['\tBANJO_HOT_STORE_D_U32(REX_RQN(r3, 0), -4, r10.u32);', '\tREX_CARD((u32)(r3.u32) + (u32)(-4));'], []),
        ('and no mark', ['\tBANJO_HOT_STORE_D_U32(REX_RQN(r3, 0), -4, r10.u32);'], ['none']),
        ('a run of words (5536b)', ['\t{ if (s.Note((u32)(r3.u32) + (u32)(8), 28)) REX_STORE_WORDS_UP(REX_RQ(r3), 8, REX_RQ(r4), 0, 7); }', C('r3', 8)], []),
        ('and no mark', ['\t{ if (s.Note((u32)(r3.u32) + (u32)(8), 28)) REX_STORE_SINGLES_UP(REX_RQ(r3), 8, REX_RQ(r4), 0, 7); }'], ['none']),
        ('and only a mark behind its first word', ['\t{ if (s.Note((u32)(r3.u32) + (u32)(8), 28)) REX_STORE_WORDS_UP(REX_RQ(r3), 8, REX_RQ(r4), 0, 7); }', C('r3', 12)], ['behind']),
        ('the same on the stack', ['\tBANJO_HOT_STORE_D_U32(REX_R1Z(l_r1), 80, r10.u32);', '\tr11.u64 = REX_LOW_(l_r1.s64 + 80);', S('r11', 8)], []),
        ('a host pointer beside its register (5464)', ['\tREX_HOLD(rex_h_r3, r3);', '\tBANJO_HOT_STORE_D_U32(REX_RQH(r3, rex_h_r3), 8, r10.u32);', C('r3', 8)], []),
        ('and no mark', ['\tREX_HOLD(rex_hs_r3, r3);', '\tBANJO_HOT_STORE_D_U32(REX_RQH(r3, rex_hs_r3), 8, r10.u32);'], ['none']),
        ('a single kept as it was stored (5506)', ['\trex_sf1_4_ = REX_SINGLE_AS_STORED(f0.f64);'], []),
        ('a sum made once (5463), the stack', ['\tr11.u64 = REX_SUM_ONE(l_r1.s64 + 80);', S('r11', 8)], []),
        ('and an object', ['\tr11.u64 = REX_SUM_ONE(r3.s64 + 80);', S('r11', 8)], ['none']),
        ('and an object, marked by its register', ['\tr11.u64 = REX_SUM_ONE(r3.s64 + 80);', S('r11', 8), C('r3', 88)], []),
        ('a mark in front of the store in time', [C('r3', 8), S('r3', 8)], ['none']),
        ('a mark that lies behind', [S('r3', 8), C('r3', 40)], ['behind']),
        ('a register moved between', [S('r3', 8), '\tr3.s64 = r3.s64 + 64;', C('r3', -56)], []),
        ('a register loaded anew between', [S('r3', 8), '\tr3.u64 = REX_LOAD_D_U32(r3.u32, 0);', C('r3', 8)], ['none']),
        ('through a copy', [S('r3', 8), '\tr5.u64 = r3.u64;', '\tr3.s64 = 0;', C('r5', 8)], []),
        ('the stack', ['\tr5.s64 = l_r1.s64 + 80;', S('r5', 8), '\tBANJO_HOT_STORE_D_U32(REX_R1(l_r1.u32), 8, r3.u32);'], []),
        ('the image\'s data', ['\tr5.s64 = -2102329344;', S('r5', 8)], []),
        ('a call out before the mark', [S('r3', 8), '\t{ if (s.Open()) return; ctx.r3 = r3; REX_CARD_FLUSH(); sub_82000200(ctx, base); r3 = ctx.r3; }', C('r3', 8)], ['none']),
        ('one way of a branch without', [S('r3', 8), '\tif (cr6.eq) goto loc_1;', C('r3', 8), 'loc_1:', '\ts.Hit(1);'], ['none']),
        ('a mark on each way', [S('r3', 8), '\tif (cr6.eq) { REX_CARD((u32)(r3.u32) + (u32)(8)); goto loc_1; }', C('r3', 8), 'loc_1:', '\ts.Hit(1);'], []),
        ('a loop that marks', ['loc_1:', S('r3', 0), C('r3', 0), '\tr3.s64 = r3.s64 + 512;', '\tif (!cr6.eq) goto loc_1;'], []),
        ('a loop marked behind it', ['loc_1:', S('r3', 0), '\tr3.s64 = r3.s64 + 512;', '\tif (!cr6.eq) goto loc_1;', C('r3', -512)], ['none']),
        ('a vector store', ['\tea = (r3.u32 + 32) & ~0xF;', '\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), l_v0), REX_CARD(ea);'], []),
        ('its mark in front', ['\tea = (r3.u32 + 32) & ~0xF;', '\tif (s.Note((u32)(ea), 16)) REX_CARD(ea), simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), l_v0);'], ['order']),
        ('its page by the register', ['\tea = (r3.u32 + 2000) & ~0xF;', '\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), l_v0);', '\tREX_CARDS2(r3.u64, r5.u64);'], ['front']),
        ('a pair with its second half marked', ['\tREX_STORE_RUN2(u32, U64, U32, r3.u32, 708, r4.u32, r5.u32);', C('r3', 0), C('r3', 712)], []),
        ('and nothing in front', ['\tREX_STORE_RUN2(u32, U64, U32, r3.u32, 708, r4.u32, r5.u32);', C('r3', 712)], ['behind']),
        ('a pair, a mark too far in front', ['\tREX_STORE_RUN2(u32, U64, U32, r3.u32, 708, r4.u32, r5.u32);', C('r3', 0)], ['front']),
        ('a pair, two marks too far apart', ['\tREX_STORE_RUN2(u32, U64, U32, r3.u32, 4100, r4.u32, r5.u32);', C('r3', 0), C('r3', 4104)], ['front']),
        ('a value kept over a call is no call', [S('r3', 8), '\tr11.u64 = REX_CALL_FWD_U16(rex_cf0, r3.u32, 8);', C('r3', 0)], []),
        ('a register less a constant', ['\tr10.s64 = 65536;', '\tr9.u64 = r3.u64 - r10.u64;', S('r3', 0), '\tr3.s64 = 1;', C('r9', 65536)], []),
        ('and by another number', ['\tr10.s64 = 65536;', '\tr9.u64 = r3.u64 - r10.u64;', S('r3', 0), '\tr3.s64 = 1;', C('r9', 0)], ['front']),
        ('less a register, that one added again', ['\tr9.u64 = r3.u64 - r4.u64;', S('r3', 0), '\tr3.s64 = 1;', '\tREX_CARD(r9.u64 + r4.u64);'], []),
        ('less a register that changed', ['\tr9.u64 = r3.u64 - r4.u64;', S('r3', 0), '\tr3.s64 = 1;', '\tr4.u64 = REX_LOAD_D_U32(r5.u32, 0);', '\tREX_CARD(r9.u64 + r4.u64);'], ['none']),
        ('less a sum in brackets', ['\tr9.u64 = r3.u64 - (r4.u64 + 8);', S('r3', 0), '\tr3.s64 = 1;', '\tREX_CARD(r9.u64 + r4.u64 + 8);'], []),
        ('a call of a function whose name says memcpy (2096): a call out like any other', ['\t{ REX_CARD_FLUSH_G(); rex_j_memcpy(ctx, base); }'], []),
        ('and the mark has to come before it', [S('r3', 8), '\t{ REX_CARD_FLUSH_G(); rex_j_memset_0(ctx, base); }', C('r3', 8)], ['none']),
        ('a copy that is no such call stays one', ['\trex_j_memcpy(REX_RAW_ADDR(r3.u32), base, 16);'], ['unknown']),
        ('a jump table (2096): marked on each of its ways', ['\tstatic const void* const rex_jt_sub_82000000_0[3] = { &&loc_1, &&loc_2, &&loc_1 };', S('r3', 8), '\t{ goto *rex_jt_sub_82000000_0[r11.u32]; }', 'loc_1:', C('r3', 8), '\treturn;', 'loc_2:', C('r3', 0), '\treturn;'], []),
        ('and on one of them not', ['\tstatic const void* const rex_jt_sub_82000000_0[3] = { &&loc_1, &&loc_2, &&loc_1 };', S('r3', 8), '\t{ goto *rex_jt_sub_82000000_0[r11.u32]; }', 'loc_1:', C('r3', 8), '\treturn;', 'loc_2:', '\ts.Hit(2);', '\treturn;'], ['none']),
        ('a mark behind the jump itself is on no way', ['\tstatic const void* const rex_jt_sub_82000000_0[3] = { &&loc_1, &&loc_2, &&loc_1 };', S('r3', 8), '\t{ goto *rex_jt_sub_82000000_0[r11.u32]; }', C('r3', 8), 'loc_1:', '\treturn;', 'loc_2:', '\treturn;'], ['none']),
        ('a table with a place that is not there', ['\tstatic const void* const rex_jt_sub_82000000_0[3] = { &&loc_1, &&loc_2, &&loc_1 };', '\t{ goto *rex_jt_sub_82000000_0[r11.u32]; }', 'loc_1:', '\treturn;'], ['unknown']),
        ('a jump by a table nobody wrote', ['\t{ goto *rex_jt_sub_82000000_0[r11.u32]; }', 'loc_1:', '\treturn;'], ['unknown']),
        ('a goto by switch_goto.py\'s macro (banjo-nx), past the mark', [S('r3', 8), '\tif (cr6.gt) REX_TGOTO(loc_1);', C('r3', 8), 'loc_1:', '\ts.Hit(1);'], ['none']),
        ('and to the mark', [S('r3', 8), '\tif (cr6.gt) REX_TGOTO(loc_1);', '\tr4.s64 = 1;', 'loc_1:', C('r3', 8)], []),
        ('a table jump in assembly (5315), marked on each of its ways (2098)', [S('r3', 8), '\t{ u64 t, d; __asm__ goto("adr %0, 9f; .word %l[loc_1] - 9b; .word %l[loc_2] - 9b" : "=&r"(t), "=&r"(d) : "r"(r11.u32) : : loc_1, loc_2); __builtin_unreachable(); }', '\tREX_CARD((u32)(r3.u32) + (u32)(8)); return;', 'loc_1:', C('r3', 8), '\treturn;', 'loc_2:', C('r3', 8)], []),
        ('and on one of them not', [S('r3', 8), '\t{ u64 t, d; __asm__ goto("adr %0, 9f; .word %l[loc_1] - 9b; .word %l[loc_2] - 9b" : "=&r"(t), "=&r"(d) : "r"(r11.u32) : : loc_1, loc_2); __builtin_unreachable(); }', '\tREX_CARD((u32)(r3.u32) + (u32)(8)); return;', 'loc_1:', C('r3', 8), '\treturn;', 'loc_2:', '\ts.Hit(1);'], ['none']),
        ('a jump by a macro nobody taught it (2098)', [S('r3', 8), '\tif (cr6.gt) REX_NEW_JUMP(loc_1);', C('r3', 8), 'loc_1:', C('r3', 8)], ['unknown']),
        ('a case outside its switch', ['\tswitch (r11.u32) r3.u64 = 0; {', '\tcase 0:', S('r3', 8, '_C'), '\t}'], ['unknown']),
        ('a store nobody taught it', ['\tREX_NEW_STORE_THING(r3.u32, 5);'], ['unknown']),
        ('the original\'s registers', ['\tREX_STORE_D_U32_C(ctx.r3.u32, 28, temp.u32);'], []),
        ('an address kept over a join', [S('r3', 8), '\trex_cj0_0 = (u32)(r3.u32) + (u32)(0);', 'loc_1:', '\tr3.u64 = REX_LOAD_D_U32(r3.u32, 0);', '\tREX_CARDS2(r5.u64, rex_cj0_0); rex_cj0_0 = 0;'], []),
        ('one register, two addresses, one mark', [S('r3', 8), '\tif (cr6.eq) goto loc_1;', C('r3', 8), '\tr3.u64 = REX_LOAD_D_U32(r3.u32, 0);', S('r3', 8), 'loc_1:', C('r3', 8)], []),
        ('and never looked at', [S('r3', 8), '\trex_cj0_0 = (u32)(r3.u32) + (u32)(0);', 'loc_1:', '\tr3.u64 = REX_LOAD_D_U32(r3.u32, 0);'], ['none']),
        ('a // inside a string', ['\t__asm__ volatile("nop // 0"); { r5.u64 = 0; }', S('r3', 8, '_C')], []),
        ('a sum in a macro of batch 9', ['\tr5.u64 = REX_ONE_SUM(l_r1.s64 + 80);', S('r5', 0), '\tBANJO_HOT_STORE_D_U32(REX_R1P(l_r1.u32), -16, r11.u32);'], []),
        ('a register in REX_RQ', ['\tr11.s64 = -2095644672;', '\tr10.u64 = REX_LOAD_D_U64(REX_RQ(r11), 8680);', '\tBANJO_HOT_STORE_D_U64(REX_RQ(r11), 8680, r10.u64);',
                                  '\tBANJO_HOT_STORE_D_U32(REX_RQE(r5, 2), 8, r3.u32);', '\tr3.u64 = REX_LOAD_D_U32(REX_RQE(r5, 2), 4);', C('r5', 8)], []),
        ('a text copied onto the stack', ['\tr11.s64 = l_r1.s64 + 80;', '\tREX_SKIP_STRLEN(r11);', '\tREX_SKIP_STRCPY(r11, r9, BANJO_HOT_STORE_D_, 0, if (s.Stopped()) return);', S('r11', 0)], []),
        ('and into an object', ['\tREX_SKIP_STRCPY(r11, r9, BANJO_HOT_STORE_D_, 0, if (s.Stopped()) return);'], ['none']),
        ('a buffer of a caller\'s frame (tools/stack_stores.py)', ['\tREX_SKIP_COPY(r10, r11, ctr, REX_STORE_D_, 0, (void)0);', 'loc_1:', '\tr9.u64 = REX_LOAD_D_U8(r11.u32, 0);', '\tr11.s64 = r11.s64 + 1;', '\tREX_STORE_D_U8(REX_SD(r10.u32), 0, r9.u8);', '\tr10.s64 = r10.s64 + 1;', '\t--ctr.u64;', '\tif (ctr.u32 != 0) goto loc_1;'], []),
        ('and marked', ['\tREX_SKIP_COPY(r11, r9, ctr, BANJO_HOT_STORE_D_, 1, if (s.Stopped()) return);'], []),
        ('an order for other threads', [S('r3', 8), '\tREX_GUEST_LWSYNC();', C('r3', 8)], ['none']),
        ('a kept address', ['\t[[maybe_unused]] u32 rex_cd5 = 0;', S('r3', 8), '\trex_cd5 = r3.u32;', '\tr3.u64 = REX_LOAD_D_U32(r3.u32, 0);', '\tREX_CARD((u32)(rex_cd5) + (u32)(8));'], []),
    ]
    # the same functions as a game's list names them (4,433 of banjo-nx's: f_rex_XMemCpy): the same answers
    def by_name(t): return sorted({r[0] for r in scan('n_x.h', True, t.replace('f_sub_82000000', 'f_rex_Main').replace('f_sub_82000100', 'f_rex_XMemCpy'))[0]})
    bad = more = 0
    for what, L, want in cases:
        R, n = scan('n_x.h', True, H % '\n'.join(L)); got = sorted({r[0] for r in R})
        if by_name(H % '\n'.join(L)) != got: bad += 1; print('FAIL: %s, in a function with a name: %s, expected %s' % (what, by_name(H % '\n'.join(L)), got))
        if got != want: bad += 1; print('FAIL: %s: %s, expected %s' % (what, R, want))
    call_ = '\t{ f_sub_82000100(ctx, base, s, r3, rex_card_run); if (s.Stopped()) return; }'
    for what, main, mem, want in [
        ('a member the mark may wait over', [S('r3', 8), call_, C('r3', 8)], ['\tl_r5.u64 = REX_LOAD_D_U32(l_r3.u32, 4);'], []),
        ('a member that changes the register', [S('r3', 8), call_, C('r3', 8)], ['\tl_r3.u64 = REX_LOAD_D_U32(l_r3.u32, 4);'], ['none']),
        ('a member the mark of a field of the context may not wait over (1273)', [S('ctx.r8', 8), call_, C('ctx.r8', 8)], ['\tctx.r8.u64 = REX_LOAD_D_U32(l_r3.u32, 4);'], ['none']),
        ('a member that calls out', [S('r3', 8), call_, C('r3', 8)], ['\t{ REX_CARD_FLUSH(); sub_82000200(ctx, base); }'], ['none']),
        ('a member hands its mark up', [call_, '\tREX_CARD(rex_card_run);'], [S('l_r3', 8), '\trex_card_run = (u32)(l_r3.u32) + (u32)(8);'], []),
        ('a member that gets the stack', ['\tr3.s64 = l_r1.s64 + 80;', call_], [S('l_r3', 8)], []),
        ('and another call that does not', ['\tr3.s64 = l_r1.s64 + 80;', call_, '\tr3.u64 = REX_LOAD_D_U32(r5.u32, 0);', call_], [S('l_r3', 8)], ['none']),
        ('and nobody takes it', [call_], [S('l_r3', 8), '\trex_card_run = (u32)(l_r3.u32) + (u32)(8);'], ['none']),
        ('the next member takes it', [S('r3', 8), '\trex_card_run = (u32)(r3.u32) + (u32)(8);', '\tr4.s64 = 1;', call_], ['\tREX_CARD((u32)(rex_card_run) + (u32)(0));'], []),
        ('on one way only', [S('r3', 8), '\trex_card_run = (u32)(r3.u32) + (u32)(8);', '\tr4.s64 = 1;', call_], ['\tif (cr6.eq) goto loc_1;', '\tREX_CARD(rex_card_run);', 'loc_1:', '\tl_r5.s64 = 1;'], ['none']),
        ('and it is asked for behind it', [S('r3', 8), '\trex_card_run = (u32)(r3.u32) + (u32)(8);', call_, '\tREX_CARD(rex_card_run);'], ['\tif (cr6.eq) goto loc_1;', '\tREX_CARD(rex_card_run);', 'loc_1:', '\tl_r5.s64 = 1;'], []),
        ('the next member loses it', [call_, call_, '\tREX_CARD(rex_card_run);'], [S('l_r3', 8), '\trex_card_run = (u32)(l_r3.u32) + (u32)(8);'], ['none']),
        ('kept in another local', [call_, '\trex_cd1 = rex_card_run;', call_, '\tREX_CARDS2(rex_card_run, rex_cd1);'], [S('l_r3', 8), '\trex_card_run = (u32)(l_r3.u32) + (u32)(8);'], []),
    ]:
        R, n = scan('n_x.h', True, M % '\n'.join(mem) + H % '\n'.join(main)); got = sorted({r[0] for r in R})
        if by_name(M % '\n'.join(mem) + H % '\n'.join(main)) != got: bad += 1; print('FAIL: %s, functions with names: %s, expected %s' % (what, by_name(M % '\n'.join(mem) + H % '\n'.join(main)), got))
        if got != want: bad += 1; print('FAIL: %s: %s, expected %s' % (what, R, want))
    # own_marks: what tools/card_spill.py writes behind a store no mark speaks for
    own = lambda a: ' REX_CARD(%s); /* the store\'s own page */' % a
    for what, L, want in [
        ('nothing to do', [S('r3', 8), C('r3', 8)], None),
        ('a store without', ['\tBANJO_HOT_STORE_D_U32(REX_RQ(r11), 258, r4.u32);  // stw'], ['\tBANJO_HOT_STORE_D_U32(REX_RQ(r11), 258, r4.u32);%s  // stw' % own('(u32)(r11.u32) + (u32)(258)')]),
        ('another register\'s sum', ['\tr11.s64 = r3.s64 + 164;', '\tBANJO_HOT_STORE_D_U8(REX_RQ(r11), 258, r4.u8);', '\tREX_CARD((u32)(r3.u32));'],
                                    ['\tr11.s64 = r3.s64 + 164;', '\tBANJO_HOT_STORE_D_U8(REX_RQ(r11), 258, r4.u8);' + own('(u32)(r11.u32) + (u32)(258)'), '\tREX_CARD((u32)(r3.u32));']),
        ('a store in brackets', ['\t{ if (s.Note((u32)(r31.u32) + (u32)(944), 16)) vst1q_u8((uint8_t*)REX_ADDR_D(REX_RQ(r31), 944), rex_sl0_); }  // idea'],
                                ['\t{ if (s.Note((u32)(r31.u32) + (u32)(944), 16)) vst1q_u8((uint8_t*)REX_ADDR_D(REX_RQ(r31), 944), rex_sl0_);%s }  // idea' % own('(u32)(r31.u32) + (u32)(944)')]),
        ('a local that stands for a register (batch 11)', ['\tx_r6_.u64 = __builtin_rotateleft32(r11.u32, 0);', '\tBANJO_HOT_STORE_D_U8(REX_RQZ(x_r6_), 0, r4.u8);'],
                                ['\tx_r6_.u64 = __builtin_rotateleft32(r11.u32, 0);', '\tBANJO_HOT_STORE_D_U8(REX_RQZ(x_r6_), 0, r4.u8);' + own('(u32)(x_r6_.u32) + (u32)(0)')]),
        ('and its mark is another one once the local is given back and changed', ['\tx_r6_ = ctx.r6;', '\tBANJO_HOT_STORE_D_U8(REX_RQZ(x_r6_), 8, r4.u8);', '\tctx.r6 = x_r6_;', '\tREX_CARD((u32)(ctx.r6.u32) + (u32)(8));'], None),
        ('two registers and an ea', ['\tea = r3.u32 + r4.u32;', '\tREX_STORE_U32(ea, r5.u32);'], ['\tea = r3.u32 + r4.u32;', '\tREX_STORE_U32(ea, r5.u32);' + own('(u32)(ea) + (u32)(0)')]),
        ('a vector off a run\'s base (808b): the guest address, never the host pointer', ['\tea = (r3.u32 + 48u) & ~0xF;', '\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)(rex_vb0 + (16)), l_v0);'], ['\tea = (r3.u32 + 48u) & ~0xF;', '\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)(rex_vb0 + (16)), l_v0);' + own('(u32)(ea) + (u32)(0)')]),
        ('the same without a look at its address: left', ['\tsimde_mm_store_si128((simde__m128i*)(rex_vb0 + (16)), l_v0);'], None),
        ('in front of a jump', ['\tif (cr6.eq) { REX_STORE_D_U32(r3.u32, 8, r4.u32); goto loc_1; }', 'loc_1:', '\ts.Hit(1);'], ['\tif (cr6.eq) { REX_STORE_D_U32(r3.u32, 8, r4.u32);%s goto loc_1; }' % own('(u32)(r3.u32) + (u32)(8)'), 'loc_1:', '\ts.Hit(1);']),
        ('between if and else: left', ['\tif (cr6.eq) REX_STORE_D_U32(r3.u32, 8, r4.u32);', '\telse r3.u64 = 0;'], None),
        ('a store nobody can read: left', ['\tREX_NEW_STORE_THING(r3.u32, 5);'], None),
    ]:
        t = H % '\n'.join(L); got, made, R = own_marks('n_x.h', True, t); more += 1
        if got != (H % '\n'.join(want) if want else t) or bool(R) != (' left' in what): bad += 1; print('FAIL: %s: %s %s' % (what, R, got[len(H.split('%s')[0]):]))
        if own_marks('n_x.h', True, got.replace('\n', '\r\n'))[:2] != (got.replace('\n', '\r\n'), 0): bad += 1; print('FAIL: %s: a second run, CRLF' % what)
    good = '#define BANJO_HOT_STORE_D_U8_C(r, d, y) \\\n  (s.Note((u32)(r) + (u32)(d), 1) ? (void)(REX_STORE_D_U8(r, d, y), REX_CARD((u32)(r) + (u32)(d))) : (void)0)\n#define REX_STORE_U8_C(x, y) ({ const u32 rex_card_ea_ = (u32)(x); REX_STORE_U8(rex_card_ea_, y); REX_CARD(rex_card_ea_); })\n'
    if macro_faults(good) != ([], 2): bad += 1; print('FAIL: macros', macro_faults(good))
    page = good.replace('REX_CARD((u32)(r) + (u32)(d))', 'REX_CARD((u32)(r) + REX_CARD_D0(d))'); plain = '#ifndef REX_CARD_D0  // why\n#define REX_CARD_D0(d) (u32)(d)  // the byte\n#endif\n'
    for t, near, k in ((page, None, 1), (page, 240, 0), (page, 250, 1), (plain + page, None, 0), (plain + page, 240, 0), (plain + page, 250, 1), (plain.replace('#ifndef REX_CARD_D0  // why\n', '') + page, None, 1)):
        if len(macro_faults(t, near)[0]) != k: bad += 1; print('FAIL: i832\'s macro', near, k, macro_faults(t, near)[0])
    print('small cases: %d of %d' % (len(cases) + 15 + more - bad, len(cases) + 15 + more)); return bad


def steps():
    """card_spill.py, card_pages.py and reset_guard.py on a made-up tree of three files: twice the same, --restore gives the text back, a tree with an open store gets no reset guard"""
    H = '#pragma once\ntemplate <class S>\nBANJO_HOT_ROOT_SPEC static void f_sub_82000000(PPCContext& ctx, uint8_t* base, S& s) {\n%s\n}\n'
    st = lambda r, d: '\tBANJO_HOT_STORE_D_U32(REX_RQ(%s), %d, r4.u32);\n\tif (s.Stopped()) return;\n' % (r, d)
    T = {'n_82000000.h': H % ('\tr11.s64 = r3.s64 + 164;\n' + st('r3', 8) + st('r11', 400) + '\tREX_CARD((u32)(r3.u32) + (u32)(8));'),   # a store of the group by another register
         'n_82000010.h': H % (st('r3', 8) + st('r3', 900) + '\tREX_CARD((u32)(r3.u32) + (u32)(8));'),                                 # a group longer than --spill
         'n_82000020.h': H % (st('r3', 8) + st('r3', 200) + '\tREX_CARD((u32)(r3.u32) + (u32)(8));'),
         'n_82000030.h': H % (st('r3', 8) + '\tBANJO_HOT_STORE_B_U32(rex_bd0_, REX_RQ(r3), 900, r4.u32);\n\tREX_CARD((u32)(r3.u32) + (u32)(8));'),            # the same by a prepared base (5456)
         'n_82000040.h': H % ('\tr11.u64 = REX_SUM_ONE(l_r1.s64 + 80);\n' + st('r11', 8) + st('r11', 900))}         # the stack by a sum in one register (5463): no mark
    tools = os.path.join(HERE, '..'); bad = []
    def run(name, *a): r = subprocess.run([sys.executable, os.path.join(tools, name), '--gen', gen, *a], capture_output=True, text=True); return r.stdout + r.stderr
    def read(): return {n: open(os.path.join(gen, 'hot', n), encoding='utf-8').read() for n in T}
    with tempfile.TemporaryDirectory() as gen:
        os.makedirs(os.path.join(gen, 'hot'))
        for n, t in T.items(): open(os.path.join(gen, 'hot', n), 'w', encoding='utf-8', newline='\n').write(t)
        run('card_spill.py'); one = read(); run('card_spill.py'); two = read()
        # Port 2092: card_reach.h, the tree's own word for its marks (app/src/cpu/card_reach.h): there behind the marks, gone with them and with an open store;
        # a second run leaves the file as it is; a module's folder without it stops the reset guard.
        reach = os.path.join(gen, 'card_reach.h')
        if not os.path.exists(reach) or '#define REX_CARD_REACH 256' not in open(reach).read(): bad.append('no card_reach.h behind card_spill.py')
        else:
            os.utime(reach, (1, 1)); run('card_spill.py')
            if os.stat(reach).st_mtime != 1: bad.append('card_reach.h was written again for nothing')
        module = os.path.join(gen, 'module'); os.makedirs(module)
        if 'no loops taken' not in run('reset_guard.py', '--module', module): bad.append('a module without marks and the reset guard goes on')
        open(os.path.join(module, 'card_reach.h'), 'w').close()
        if 'no loops taken' in run('reset_guard.py', '--module', module): bad.append('a module with marks and no reset guard')
        os.remove(os.path.join(module, 'card_reach.h')); os.rmdir(module)
        if one != two: bad.append('a second run of card_spill.py changed something')
        if [t.count("the store's own page") for t in one.values()] != [1, 0, 0, 0, 0] or [t.count("the group's end") for t in one.values()] != [0, 1, 0, 1, 0]: bad.append('marks: %s' % one)
        if any(scan(n, True, t)[0] for n, t in one.items()): bad.append('a page without a mark behind card_spill.py')
        run('card_spill.py', '--restore')
        if read() != T: bad.append('--restore did not give the text back')
        if os.path.exists(reach): bad.append('card_reach.h stayed behind --restore')
        open(os.path.join(gen, 'hot', 'n_82000020.h'), 'w', encoding='utf-8', newline='\n').write(H % '\tREX_NEW_STORE_THING(r3.u32, 5);')
        run('card_spill.py')
        if not os.path.exists(os.path.join(gen, 'card_holes.txt')) or 'no loops taken' not in run('reset_guard.py'): bad.append('an open store and the reset guard goes on')
        if os.path.exists(reach): bad.append('card_reach.h beside an open store')
        run('card_spill.py', '--restore')
        if os.path.exists(os.path.join(gen, 'card_holes.txt')): bad.append('card_holes.txt stayed')
        # Port 2096: a finished tree (cast_sites.py has wrapped calls in a macro nobody reads here) stays as it is
        q = os.path.join(gen, 'hot', 'n_82000020.h')
        with open(q, 'w', encoding='utf-8', newline='\n') as f: f.write(H % '\t{ REX_CAST_SITE(0x82000600u, 0x82000700u, sub_82000200(ctx, base);); r3 = ctx.r3; }')
        open(reach, 'w').close(); before = read()
        if 'this tree is finished' not in run('card_pages.py') or read() != before or not os.path.exists(reach) or os.path.exists(os.path.join(gen, 'card_holes.txt')): bad.append('a finished tree was touched')
    for b in bad: print('FAIL: ' + b)
    print('the steps on a made-up tree: ' + ('ok' if not bad else 'FAILED')); return len(bad)


if __name__ == '__main__':
    A = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    A.add_argument('--gen'); A.add_argument('--src'); A.add_argument('--sdk'); A.add_argument('--jobs', type=int, default=4); A.add_argument('--only', default=''); A.add_argument('--list', type=int, default=20)
    A.add_argument('--hot', action='store_true'); A.add_argument('--cpp', action='store_true'); A.add_argument('--before-order', action='store_true')
    A = A.parse_args(); sys.exit(1 if small() + steps() + (tree(A) if A.gen else 0) else 0)
