#!/usr/bin/env python3
"""tools/miss_report.py (game-code ideas 173 to 177): a small generated file and a census of it by hand; the instruction and
the address each count belongs to, the difference of two snapshots, the offsets chosen for objects that do not lie on lines,
and the rules written: side by side, an array in a loop, an array's entries followed one pointer on, stores left out, nothing certain.
  python tools/tests/miss_report_test.py"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import miss_report as mr  # noqa: E402
import prefetch_ahead as pa  # noqa: E402

CODE = '''DEFINE_REX_FUNC(sub_82000000) {
\t// lwz r31,1500(r31)
\tr31.u64 = REX_LOAD_D_U32(r31.u32, 1500);
\t// lfs f0,1460(r31)
\tf0.f64 = double(REX_LOAD_D_F32(r31.u32, 1460));
\t// stw r4,8(r31)
\tREX_STORE_D_U32(r31.u32, 8, ctx.r4.u32);
loc_82000040:
\t// lwzx r9,r9,r11
\tr9.u64 = REX_LOAD_U32(r9.u32 + r11.u32);
\t// stb r30,40(r9)
\tREX_STORE_D_U8(r9.u32, 40, r30.u8);
\t// lwz r8,104(r9)
\tctx.r8.u64 = REX_LOAD_D_U32(r9.u32, 104);
\t// lwz r3,4(r5)
\tctx.r3.u64 = REX_LOAD_D_U32(ctx.r5.u32, 4);
\t// lwz r4,0(r3)
\tctx.r4.u64 = REX_LOAD_D_U32(ctx.r3.u32, 0);
\t// lwzx r29,r10,r11
\tr29.u64 = REX_LOAD_U32(r10.u32 + r11.u32);
\t// lwz r23,36(r29)
\tr23.u64 = REX_LOAD_D_U32(r29.u32, 36);
\t// lwz r11,12(r23)
\tr11.u64 = REX_LOAD_D_U32(r23.u32, 12);
\t// lwz r12,16(r11)
\tr12.u64 = REX_LOAD_D_U32(r11.u32, 16);
}
'''
RAW = CODE.replace('loc_82000040:\n', '\t// nop\n' * 13 + 'loc_82000040:\n')


def census(k):
    """k: how many thousand visits so far."""
    f = 'C:/x/app/generated/a_recomp.0.cpp'
    n = 1000 * k
    rows = [
        # id file line accesses l1 l2 l2_stride | step regular behind link chained value_step value_regular gap : offset misses lead by ...
        f'1 {f} 3 {n} {n} {n // 2} 0 | 1840 {n} {2 * n} 1500 {n} 1840 {n} 430 : 1460 {n * 3 // 4} 7 2 1474 {n // 2} 9 2 8 {n * 3 // 4} 3 3',
        f'2 {f} 5 {n} {n} {n} 0',
        f'3 {f} 7 {n} {n} {n} 0',
        f'4 {f} 10 {9 * n} 10 10 0 | 4 {9 * n} {4 * n} 0 0 96 10 11 : 40 {4 * n} 1 5 104 {4 * n} 1 11',
        f'5 {f} 12 {9 * n} {n} {4 * n} 0',
        f'11 {f} 14 {9 * n} {n} {4 * n} 0',
        f'6 {f} 16 {n} 10 10 0 | 0 0 {n} 0 0 5 10 300 : 0 {n} 2 7 | {n} {n * 9 // 10} {n * 8 // 10} {n * 7 // 10}',
        f'7 {f} 18 {n} {n} {n} 0',
        # an array of pointers, the entry's field +36 (950 of 1000 samples), and what the field's target misses
        f'8 {f} 20 {n} 10 10 0 | 4 {n * 7 // 10} {n} 0 0 5 10 300 : 8 {n} 2 20',
        f'9 {f} 22 {n} 10 10 0 | 5 10 {n} 0 0 5 10 300 : 12 {n} 2 21 | ^ 8 36 950 1000',
        f'10 {f} 24 {n} {n} {n} 0 | 0 0 {n} 0 0 5 10 300 : 16 {n} 60 12',
        f'12 {f} 26 {n} {n} {n} 0',
    ]
    return '# census\n' + '\n'.join(rows) + '\n'


bad = []


def check(name, ok, seen=''):
    print('%-78s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


with tempfile.TemporaryDirectory() as d:
    for sub, text in (('gen', CODE), ('raw', RAW)):
        os.mkdir(os.path.join(d, sub))
        open(os.path.join(d, sub, 'a_recomp.0.cpp'), 'w', newline='\n').write(text)
    for name, k in (('early.txt', 10), ('late.txt', 110)):
        open(os.path.join(d, name), 'w', newline='\n').write(census(k))
    S = mr.sites(os.path.join(d, 'late.txt'), os.path.join(d, 'gen'), os.path.join(d, 'raw'), os.path.join(d, 'early.txt'))
    at = {s['insn']: s for s in S}
    check('every count at its instruction', set(at) == {'lwz r31,1500(r31)', 'lfs f0,1460(r31)', 'stw r4,8(r31)', 'lwzx r9,r9,r11', 'stb r30,40(r9)',
                                                        'lwz r8,104(r9)', 'lwz r3,4(r5)', 'lwz r4,0(r3)', 'lwzx r29,r10,r11', 'lwz r23,36(r29)', 'lwz r11,12(r23)', 'lwz r12,16(r11)'}, sorted(at))
    check('and its address, past what a pass took out', [at[i]['pc'] for i in ('lwz r31,1500(r31)', 'lwzx r9,r9,r11', 'lwz r4,0(r3)')] ==
          ['82000000', '82000040', '82000050'], [s['pc'] for s in S])
    check('only what came after the first snapshot', at['lfs f0,1460(r31)']['n'] == 100000 and at['lwzx r9,r9,r11']['src'][2] == 400000)
    rules = os.path.join(d, 'rules.txt')
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'miss_report.py'), os.path.join(d, 'late.txt'), '--minus', os.path.join(d, 'early.txt'),
                        '--gen', os.path.join(d, 'gen'), '--raw', os.path.join(d, 'raw'), '--rules', rules], capture_output=True, text=True)
    check('the report runs', r.returncode == 0, r.stderr[-400:])
    got = pa.load_rules(rules)
    a = got.get(0x82000000, [('', [])])[0]
    check('objects side by side: the next one, the loads only', a[0] == 'lines' and a[1] and all(1840 + 1400 <= o <= 1840 + 1530 for o in a[1]), a)
    a = got.get(0x82000040, [('', [])])[0]
    check('an array in a tight loop: entries ahead, the loads only', a[0] == 'array' and a[1][0] == 32 and a[1][1:] == [104], a)
    a = dict(got.get(0x82000054, []))
    check('an array of objects that point on: the field followed one entry on, its line asked for two on',
          a.get('via') == [4, 36, 12] and a.get('array') and a['array'][0] == 8 and 36 in a['array'][1:], a)
    check('a pointer that says nothing about the next, its line needed at once: no rule', 0x8200004C not in got, got)
    check('the same, needed 60 accesses later: its own line', got.get(0x8200005C) == [('lines', [16])], got.get(0x8200005C))

# Objects in 16-byte steps on the lines: how many of the misses the chosen offsets really reach.
for name, misses in (('one field', [(1460, 1.0)]), ('fields 14 and 62 bytes apart', [(1460, 0.9), (1474, 0.5), (1522, 0.4)]),
                     ('a matrix', [(192 + 16 * k, 0.24) for k in range(8)])):
    offs, per = mr.cover(misses)
    reach = sum(m * sum(any((p + o) // 64 == (p + q) // 64 for q in offs) for p in (0, 16, 32, 48)) / 4 for o, m in misses) / per
    floor = sum(m * sum((p + o) // 64 == (p + o // 64 * 64) // 64 for p in (0, 16, 32, 48)) / 4 for o, m in misses) / per
    check('%s: %s reach %.0f %% (offsets rounded down to 64: %.0f %%)' % (name, offs, 100 * reach, 100 * floor), reach >= 0.85 and len(offs) <= 4)
print('FAIL: ' + ', '.join(bad) if bad else 'PASS')
sys.exit(bool(bad))
