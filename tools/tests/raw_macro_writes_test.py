#!/usr/bin/env python3
"""Port 974 (rr6-nx's sync, 2026-12-19): tools/ssasr_native_gen.py's raw rule and a macro that writes the register by name.
Checks, on RR6's sub_820E7E20 shape (lvx v0 from the object, stvx to the frame, words changed there, REX_STACK_FWD4(l_v0, ...)
back, stvx v0 to the object):
  - with the rule (the default) the pair ends at the reload: the store keeps the vector, not the bytes first loaded;
  - the frame store before the reload still becomes raw (nothing writes v0 before it);
  - RENUT_RAW_MACRO_WRITES=0 gives the old rule (the store after the reload raw: the bug);
  - a macro that names another register (REX_STACK_FWD4(l_v1, ...)) and l_v0 inside l_v01 do not end the pair;
  - a line already /*raw*/ is left alone (the reason copies made with the old rule need making afresh).
  python tools/tests/raw_macro_writes_test.py
"""
import importlib
import os
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


def load(flag):
    if flag is None:
        os.environ.pop('RENUT_RAW_MACRO_WRITES', None)
    else:
        os.environ['RENUT_RAW_MACRO_WRITES'] = flag
    import ssasr_native_gen
    return importlib.reload(ssasr_native_gen)


EA_OBJ = '\tea = (l_r31.u32 + 112) & ~0xF;'
EA_FRAME = '\tea = (l_r1.u32 + 96) & ~0xF;'
LOAD_V0 = '\tsimde_mm_store_si128((simde__m128i*)l_v0.u8, REX_BSWAP128(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(ea))));'
STORE_V0 = ('\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), '
            'REX_BSWAP128(simde_mm_load_si128((simde__m128i*)l_v0.u8)));')


def body(reload_line):
    return [EA_OBJ, LOAD_V0,                                     # lvx v0, object+112
            EA_FRAME, STORE_V0,                                  # stvx v0, frame+96
            '\tl_f0.f64 = double(REX_LOAD_D_F32(l_r1.u32, 96)) * 0.001;',
            '\tBANJO_HOT_STORE_D_U32(l_r1.u32, 96, (rex_fw0 = (temp.u32)));',  # the words changed in the frame
            EA_FRAME, reload_line,                               # lvx v0, frame+96, forwarded
            EA_OBJ, STORE_V0]                                    # stvx v0, object+112


FWD = '\tREX_STACK_FWD4(l_v0, ea, (u32)(l_r1.u32) + (96), rex_fw0, rex_fw1, rex_fw2, rex_fw3);'


def raw_stores(lines):
    return [k for k, l in enumerate(lines) if 'REX_RAW_ADDR(ea), rraw_' in l]


g = load(None)
check(getattr(g, 'MACRO_WRITES', False), 'the rule is on by default')
out, counts, raws = g.rewrite(body(FWD))
check(raw_stores(out) == [3], f'with the rule only the frame store is raw (got lines {raw_stores(out)})')
check(out[9] == STORE_V0, 'the object store after the reload keeps the vector')
check(out[1].startswith('\t/*raw*/ rraw_l_v0 = '), 'the first load becomes raw')
check(counts['raw'] == 1 and raws == ['rraw_l_v0'], f'one raw pair (got {counts["raw"]}, {raws})')

for other in ('\tREX_STACK_FWD4(l_v1, ea, (u32)(l_r1.u32) + (96), rex_fw0, rex_fw1, rex_fw2, rex_fw3);',
              '\tREX_STACK_FWD4(l_v01, ea, (u32)(l_r1.u32) + (96), rex_fw0, rex_fw1, rex_fw2, rex_fw3);'):
    out, counts, raws = g.rewrite(body(other))
    check(raw_stores(out) == [3, 9], f'a macro naming another register does not end the pair: {other.strip()[:32]} '
          f'(got {raw_stores(out)})')

again, counts2, _ = g.rewrite(load('0').rewrite(body(FWD))[0])
check(raw_stores(again) == [3, 9], 'a copy made with the old rule keeps its raw store when the rewrites run again')

g = load('0')
check(not getattr(g, 'MACRO_WRITES', False), 'RENUT_RAW_MACRO_WRITES=0 turns the rule off')
out, counts, raws = g.rewrite(body(FWD))
check(raw_stores(out) == [3, 9], f'RENUT_RAW_MACRO_WRITES=0: the old rule, the store after the reload raw (got {raw_stores(out)})')
load(None)

print('raw_macro_writes_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
