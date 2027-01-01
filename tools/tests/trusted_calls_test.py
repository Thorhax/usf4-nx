"""Batch 10, idea 3603x (tools/trusted_calls.py): how sure a promoted virtual call's one target is.

    python tools/tests/trusted_calls_test.py            (a second)

A small image of its own: code that builds the tables' addresses, and three families of class tables in the read-only data.
"""
import os
import struct
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import trusted_calls as tc  # noqa: E402

BASE, CODE, DATA, SIZE = 0x82000000, 0x82010000, 0x82001000, 0x20000
F = [CODE + 0x100 * k for k in range(1, 17)]
# family A: one class and its child, slot 4 the same in both, slot 8 overridden. family B: the function F[9] in two tables that disagree at 4.
TABLES = [[F[0], F[1], F[2]], [F[0], F[1], F[3]], [F[9], F[5]], [F[9], F[6]], [F[10], F[11], F[12]]]


def image():
    data = bytearray(SIZE)
    a, code = DATA, CODE
    where = []
    for t in TABLES:
        struct.pack_into('>%dI' % len(t), data, a - BASE, *t)
        struct.pack_into('>II', data, code - BASE, (15 << 26) | (11 << 21) | ((a + 0x8000) >> 16), (14 << 26) | (11 << 21) | (11 << 16) | (a & 0xFFFF))
        where.append(a)
        a, code = a + 4 * len(t) + 4, code + 8  # (a word that is no function between two tables)
    keep = tc.ro_constants.read_only_ranges
    tc.ro_constants.read_only_ranges = lambda image, load_base=None: ([(DATA, DATA + 0x1000)], BASE)
    try:
        return tc.Image(bytes(data), {CODE, *F}), where
    finally:
        tc.ro_constants.read_only_ranges = keep


def form(caller, *body, kind='f'):
    return ['static void %s_sub_%08X(PPCContext& ctx, uint8_t* base, S& s) {' % (kind, caller), *('\t' + b if b[-1:] != ':' else b for b in body), '}']


def call(obj, slot, caller, site, target, more=''):
    return ('r11.u64 = REX_LOAD_U32(%s.u32);' % obj, 'r11.u64 = REX_LOAD_D_U32(r11.u32, %d);' % slot, 'ctr.u64 = r11.u64;',
            'if (REX_PROMOTED_IS(ctr.u32, 0x%08Xu)) [[likely]] { %sf_sub_%08X(ctx, base, s); } else { REX_CALL_INDIRECT_FUNC_AT_COLD(0x%08X, %d, ctr.u32); }'
            % (target, more, target, caller, site))


class Levels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image, cls.tables = image()

    def level(self, lines, one):
        one = {('%08X' % f, s): '%08X' % t for (f, s), t in one.items()}
        return [x[0] for _, x in sorted(tc.levels(lines, 0, len(lines) - 1, lines[0].split('_sub_')[1][:8], self.image, one).items())]

    def test_tables(self):
        self.assertEqual(self.image.starts, self.tables)
        self.assertEqual(self.image.tables_with(F[0]), self.tables[:2])

    def test_own_object(self):
        self.assertEqual(self.level(form(F[0], *call('l_r3', 4, F[0], 0, F[1])), {(F[0], 0): F[1]}), [1])
        self.assertEqual(self.level(form(F[0], 'r31.u64 = l_r3.u64;', 'sub_82010500(ctx, base);', *call('r31', 4, F[0], 0, F[1])), {(F[0], 0): F[1]}), [1])

    def test_an_override_somewhere(self):
        self.assertEqual(self.level(form(F[0], *call('l_r3', 8, F[0], 0, F[2])), {(F[0], 0): F[2]}), [3])
        self.assertEqual(self.level(form(F[9], *call('l_r3', 4, F[9], 0, F[5])), {(F[9], 0): F[5]}), [3])

    def test_another_object(self):
        self.assertEqual(self.level(form(F[0], *call('l_r4', 4, F[0], 0, F[1])), {(F[0], 0): F[1]}), [2])
        self.assertEqual(self.level(form(F[0], *call('l_r4', 8, F[0], 0, F[12])), {(F[0], 0): F[12]}), [2])
        for lost in (('l_r3.u64 = l_r4.u64;',), ('sub_82010500(ctx, base);',), ('f_rex_Named(ctx, base, s, l_r3);',), ('loc_82010110:',)):  # r3 no longer the object, or not known to be
            self.assertEqual(self.level(form(F[0], *lost, *call('l_r3', 4, F[0], 0, F[1])), {(F[0], 0): F[1]}), [2], lost)
        self.assertEqual(self.level(form(F[0], 'r31.u64 = l_r3.u64;', 'r31.s64 = r31.s64 + 8;', *call('r31', 4, F[0], 0, F[1])), {(F[0], 0): F[1]}), [2])

    def test_a_register_under_another_name(self):
        """batch 11's locals that stand for a register for a while: followed, and never taken for what stood in the register before"""
        q = call('l_r3', 4, F[0], 0, F[1]); one = {(F[0], 0): F[1]}
        self.assertEqual(self.level(form(F[0], *(x.replace('r11', 'y_r11_') for x in q)), one), [1])
        self.assertEqual(self.level(form(F[0], 'x_r3_ = ctx.r3;', *call('x_r3_', 4, F[0], 0, F[1])), one), [1])
        self.assertEqual(self.level(form(F[0], 'l_r3 = rex_t_r3_;', *q), one), [2])          # (another object by then)
        self.assertEqual(self.level(form(F[0], 'x_r3_ = ctx.r3;', 'x_r3_.s64 = x_r3_.s64 + 8;', *call('x_r3_', 4, F[0], 0, F[1])), one), [2])
        self.assertEqual(self.level(form(F[0], q[0], q[1], 'r11 = x_r11_;', q[2], q[3]), one), [3])
        self.assertEqual(self.level(form(F[0], *q[:3], 'ctr.u64 = REX_NEW_THING(l_r5);', q[3]), one), [3])   # (not the table further up)

    def test_no_table(self):
        self.assertEqual(self.level(form(F[0], 'ctr.u64 = l_r5.u64;', call('l_r3', 4, F[0], 0, F[1])[3]), {(F[0], 0): F[1]}), [3])
        self.assertEqual(self.level(form(F[0], 'r11.u64 = REX_LOAD_U32(l_r3.u32);', 'r11.u64 = REX_LOAD_D_U32(r11.u32, 4);', 'r11.s64 = r11.s64 + 4;', 'ctr.u64 = r11.u64;',
                                         call('l_r3', 4, F[0], 0, F[1])[3]), {(F[0], 0): F[1]}), [3])

    def test_the_census_has_to_agree(self):
        body = form(F[0], *call('l_r3', 4, F[0], 0, F[1]))
        self.assertEqual(self.level(body, {}), [])
        self.assertEqual(self.level(body, {(F[0], 0): F[2]}), [])
        self.assertEqual(self.level(body, {(F[0], 1): F[1]}), [])

    def test_the_odds_around_the_question(self):
        """batch 9's idea 1141 (tools/batch9/rn.py) has written how likely the target is: the same sites, and the line comes out as without it"""
        l = call('l_r3', 4, F[0], 0, F[1])
        o = l[:3] + (l[3].replace('REX_PROMOTED_IS(ctr.u32, 0x%08Xu)' % F[1], '__builtin_expect_with_probability(REX_PROMOTED_IS(ctr.u32, 0x%08Xu), 1, 0.98)' % F[1]),)
        self.assertNotEqual(o, l)
        self.assertEqual(self.level(form(F[0], *o), {(F[0], 0): F[1]}), [1])
        named = [tc.PROMOTED.sub(r'\1if (REX_TRUSTED_CALL(ctr.u32, 0x\2u, 0x82010100, 0, 1))', '\t' + x[3]) for x in (l, o)]
        self.assertIn('if (REX_TRUSTED_CALL(ctr.u32, 0x%08Xu, 0x82010100, 0, 1)) [[likely]] {' % F[1], named[0])
        self.assertEqual(*named)

    def test_two_targets_on_a_line(self):
        l = call('l_r3', 4, F[0], 0, F[1])
        l = l[:3] + (l[3].replace('} else {', '} else if (REX_PROMOTED_IS(ctr.u32, 0x%08Xu)) { } else {' % F[2]),)
        self.assertEqual(self.level(form(F[0], *l), {(F[0], 0): F[1]}), [])


class Files(unittest.TestCase):
    def test_census(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'p.txt')
            with open(p, 'w') as f:
                f.write('# head 100.00 %\n82000000 0 82000010   # a: 5, 100.00 %\n82000000 1 82000010   # a: 5, 99.99 %\n'
                        '82000000 2 82000010 82000020   # a: 5, 100.00 %\n82000000 3 82000010\n82000000 4 82000010  # a: 1, 100.00 %; b: 2, 90.00 %\n')
            self.assertEqual(tc.census(p), {('82000000', 0): '82000010'})

    def test_taken_back(self):
        a = '\tif (REX_PROMOTED_IS(ctr.u32, 0x82010200u)) [[likely]] { x(); }'
        b = '\tif (REX_TRUSTED_CALL(ctr.u32, 0x82010200u, 0x82010100, 3, 2)) [[likely]] { x(); }'
        self.assertEqual(tc.TRUSTED.sub(r'REX_PROMOTED_IS(ctr.u32, 0x\1u)', b), a)


if __name__ == '__main__':
    unittest.main()
