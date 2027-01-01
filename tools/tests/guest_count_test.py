#!/usr/bin/env python3
"""Port 1221 (fh1-nx, 2026-12-26): the address of an instruction behind a jump table that lies inside its function, in every tool
that counts the generated code's comments (tools/guest_count.py): the prefetch rules, the silent stores, the miss report, the
run-ahead rules and the console's waits; and past a label our own passes made, and past a function's end.
  python tools/tests/guest_count_test.py"""
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import console_waits  # noqa: E402
import guest_count  # noqa: E402
import miss_report  # noqa: E402
import prefetch_ahead as pa  # noqa: E402
import runahead_rules  # noqa: E402
import silent_stores as ss  # noqa: E402

# sub_82000000: bctr at 82000008, a table of five words, code again at 82000020; then a label of a pass's; then a function
# with another name behind it.
TEXT = '''DEFINE_REX_FUNC(sub_82000000) {
\tPPCRegister r11{};
\t// lwz r11,0(r3)
\tr11.u64 = REX_LOAD_D_U32(ctx.r3.u32, 0);
\t// mtctr r11
\tctr.u64 = r11.u64;
\t// bctr 
\tswitch (r11.u32) {
\tcase 0:
\t\tgoto loc_82000020;
\t}
loc_82000020:
\t// lwz r11,16(r3)
\tr11.u64 = REX_LOAD_D_U32(ctx.r3.u32, 16);
\t// stw r11,20(r3)
\tREX_STORE_D_U32(ctx.r3.u32, 20, r11.u32);
\tgoto loc_F0000001;
loc_F0000001:
\t// lwz r11,24(r3)
\tr11.u64 = REX_LOAD_D_U32(ctx.r3.u32, 24);
\t// stw r11,28(r3)
\tREX_STORE_D_U32(ctx.r3.u32, 28, r11.u32);
}

DEFINE_REX_FUNC(another_name) {
\t// lwz r11,32(r3)
\tr11.u64 = REX_LOAD_D_U32(ctx.r3.u32, 32);
}
'''
WANT = {0x82000000: 'lwz r11,0(r3)', 0x82000004: 'mtctr r11', 0x82000008: 'bctr', 0x82000020: 'lwz r11,16(r3)', 0x82000024: 'stw r11,20(r3)',
        0x82000028: 'lwz r11,24(r3)', 0x8200002C: 'stw r11,28(r3)'}
bad = []


def check(name, ok, seen=''):
    print('%-80s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


f = 0x82000000
check('a label of the function\'s', guest_count.at_label('loc_82000020:', f, 3) == 8)
check('no label, a pass\'s, one in front, one far behind, one between two words: the count so far',
      [guest_count.at_label(l, f, 3) for l in ('\t// nop', 'loc_F0000001:', 'loc_81FFFFFC:', 'loc_82200000:', 'loc_82000022:')] == [3] * 5)

rules = {at: [('lines', [64])] for at in (0x82000020, 0x82000028, 0x8200000C, 0x82000030)}
done = set()
out = pa.one(TEXT, rules, done, False).split('\n')
at = {m.group(1): out[i - 1].strip() for i, l in enumerate(out) for m in [re.match(r'\tREX_PF_LINES\(r11\.u32, 0x([0-9A-F]{8})u', l)] if m}
check('prefetch_ahead: at the loads the addresses name', at == {'82000020': 'r11.u64 = REX_LOAD_D_U32(ctx.r3.u32, 16);',
                                                              '82000028': 'r11.u64 = REX_LOAD_D_U32(ctx.r3.u32, 24);'}, at)
check('prefetch_ahead: none in the table or past the function\'s end', done == {0x82000020, 0x82000028}, done)

REL = '''DEFINE_REX_FUNC(sub_82000000) {
\t// bctr 
loc_82000020:
\t// lwz r9,0(r4)
\tr9.u64 = REX_LOAD_D_U32(ctx.r4.u32, 0);
\t// add r8,r5,r9
\tr8.u64 = ctx.r5.u64 + r9.u64;
\t// lwz r7,12(r8)
\tr7.u64 = REX_LOAD_D_U32(r8.u32, 12);
}'''.split('\n')
check('prefetch_ahead: a sum\'s word and its access', {k: v[0] for k, v in pa.relative(REL).items()} == {0x82000020: 0x82000028}, pa.relative(REL))

done = set()
out = ss.mark(TEXT, {0x82000024, 0x8200002C, 0x82000010, 0x82000014}, done).split('\n')
marks = {out[i].strip(): out[i - 1].strip() for i in range(len(out)) if 'REX_SILENT_STORE' in out[i]}
check('silent_stores: at the stores the addresses name', marks == {'REX_SILENT_STORE(0x82000024u);': '// stw r11,20(r3)',
                                                                 'REX_SILENT_STORE(0x8200002Cu);': '// stw r11,28(r3)'}, marks)

with tempfile.TemporaryDirectory() as tmp:
    open(os.path.join(tmp, 'game_recomp.0.cpp'), 'w', newline='\n').write(TEXT)
    got = dict(miss_report.instructions(tmp)['sub_82000000'])
    check('miss_report: every instruction\'s address', {k: v.strip() for k, v in got.items()} == {k: v for k, v in WANT.items() if ' ' in v} or
          {k: v.strip() for k, v in got.items()} == WANT, got)
    got = dict(runahead_rules.insns(tmp)['sub_82000000'])
    check('runahead_rules: every instruction\'s address', {k: v.strip() for k, v in got.items()} == WANT, got)
source = open(os.path.join(ROOT, 'tools', 'console_waits.py'), encoding='utf-8').read()
check('console_waits: counts from the labels', 'k = guest_count.at_label(l, func, k)' in source and console_waits.guest_count is guest_count)

print('guest_count_test: %s' % ('WRONG: ' + ', '.join(bad) if bad else 'all ok'))
sys.exit(1 if bad else 0)
