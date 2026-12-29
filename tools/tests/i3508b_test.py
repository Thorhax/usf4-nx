"""Batch 10, idea 3508b (tools/batch9/l.py): the known class of an inlined member, with the class tables read from the image.

    python tools/tests/i3508b_test.py            (a second)

A small image of its own (a PE header, a .text that builds the tables' addresses, a .rdata with five class tables), a function table and one
hot copy per case. The traps: two tables that hold the function at the slot, a slot past the table's end, a table word that is no function,
a member that writes before it asks; no image, and an image that is none.
Outside base/: RENUT_RULE_FILE=<file with the rule> RENUT_TOOLS=<base/tools>.
"""
import contextlib
import importlib.util
import io
import os
import struct
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
TOOLS = os.environ.get('RENUT_TOOLS') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULE = os.environ.get('RENUT_RULE_FILE') or os.path.join(TOOLS, 'batch9', 'l.py')
sys.path.insert(0, TOOLS)

BASE, RDATA, TEXT, SIZE = 0x82000000, 0x82001000, 0x82010000, 0x12000
F = [TEXT + 0x100 * k for k in range(1, 12)]
NONE = 0x12345678  # a word that is no function
TABLES = [
    [F[0], F[1], F[2]],        # A: F0 at 0, F1 at 4, F2 at 8
    [F[3], F[4], F[5]],        # B and C both hold F4 at 4
    [F[6], F[4], F[5]],
    [F[7], F[8]],              # D ends behind two
    [F[9], F[10], NONE, F[2]],  # E: its third word is no function: the table ends there
]


def image():
    data = bytearray(SIZE)
    data[0:2] = b'MZ'
    struct.pack_into('<I', data, 0x3C, 0x80)
    data[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<H', data, 0x80 + 6, 2)          # sections
    struct.pack_into('<H', data, 0x80 + 20, 0xE0)      # the optional header's size
    struct.pack_into('<I', data, 0x80 + 24 + 28, BASE)
    for k, (name, va, flags) in enumerate(((b'.rdata', RDATA, 0x40000040), (b'.text', TEXT, 0x60000020))):
        struct.pack_into('<8sIIIIIIHHI', data, 0x80 + 24 + 0xE0 + 40 * k, name, 0x1000, va - BASE, 0x1000, va - BASE, 0, 0, 0, 0, flags)
    a, code, where = RDATA, TEXT, []
    for t in TABLES:
        struct.pack_into('>%dI' % len(t), data, a - BASE, *t)
        # lis r11, a@ha; addi r11, r11, a@l
        struct.pack_into('>II', data, code - BASE, (15 << 26) | (11 << 21) | ((a + 0x8000) >> 16), (14 << 26) | (11 << 21) | (11 << 16) | (a & 0xFFFF))
        where.append(a)
        a, code = a + 4 * len(t) + 4, code + 8
    return bytes(data), where


DATA, WHERE = image()


def ask(obj, slot, target, caller, site):
    """a promoted virtual call of obj's slot"""
    return ['\tr11.u64 = REX_LOAD_U32(%s.u32);' % obj, '\tr11.u64 = REX_LOAD_D_U32(r11.u32, %d);' % slot, '\tctr.u64 = r11.u64;',
            '\tif (REX_PROMOTED_IS(ctr.u32, 0x%08Xu)) [[likely]] { f_sub_%08X(ctx, base, s); } else { REX_CALL_INDIRECT_FUNC_AT_COLD(0x%08X, %d, ctr.u32); }'
            % (target, target, caller, site)]


def form(name, body, kind='f'):
    return ['static void %s_sub_%08X(PPCContext& ctx, uint8_t* base, S& s) {' % (kind, name), *body, '}']


def copy(slot, member, asked, target, before=(), kind='f'):
    """F[7] calls `member` by the object's slot; the member asks the same object for `asked`, which is `target`"""
    return '\n'.join([*form(target, ['\treturn;']), *form(member, [*before, *ask('l_r3', asked, target, member, 0)]),
                      *form(F[7], ['\tl_r3.u64 = l_r31.u64;', *ask('l_r3', slot, member, F[7], 0)], kind), ''])


class Known(unittest.TestCase):
    def run_rule(self, text, data=DATA, functions=F, name='i3508b_known_class_in_inlined_member'):
        """the copy's text behind the rule, and what the rule said"""
        with tempfile.TemporaryDirectory() as root:
            root = root.replace('\\', '/')
            gen = root + '/app/generated'
            os.makedirs(gen + '/hot')
            with open(gen + '/renut_pch.h', 'w') as f:
                f.write('#define REX_IMAGE_BASE 0x%08X\n' % BASE)
            with open(gen + '/renut_init.cpp', 'w') as f:
                f.write(''.join('\t{ 0x%08X, %s },\n' % (a, 'sub_%08X' % a if a != F[1] else 'aNamedOne') for a in [TEXT, *functions]))  # (the code that builds the addresses is a function's too)
            p = gen + '/hot/n_%08X.h' % F[7]
            with open(p, 'w', newline='') as f:
                f.write(text)
            spec = importlib.util.spec_from_file_location('rules_l', RULE)
            m = importlib.util.module_from_spec(spec)
            m.HOT = lambda r: [p]
            m.IMAGE_PATH = None
            if data is not None:
                m.IMAGE_PATH = root + '/image.bin'
                with open(m.IMAGE_PATH, 'wb') as f:
                    f.write(data)
            spec.loader.exec_module(m)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                getattr(m, name)(root)
            with open(p, newline='') as f:
                return f.read(), out.getvalue()

    def same(self, text, **k):
        got, said = self.run_rule(text, **k)
        self.assertEqual(got, text, said)
        self.assertIn(': 0 places', said)
        return said

    def test_answered(self):
        got, said = self.run_rule(copy(0, F[0], 4, F[1]))
        self.assertIn(': 1 places asked by the table, 1 calls inside', said)
        self.assertRegex(got, r'if \(rex_table_\d+ == 0x%08Xu\) \[\[likely\]\] \{ r11\.u64 = 0x%08Xu; ctr\.u64 = 0x%08Xu; \{ const bool rex_told = true; f_sub_%08X\(ctx, base, s, rex_told\); \}'
                         % (WHERE[0], F[0], F[0], F[0]))
        # behind the test the usual way: the slot is loaded from the table that was read
        self.assertRegex(got, r'else \{ r11\.u64 = REX_LOAD_U32\(rex_table_\d+ \+ 0u\); ctr\.u64 = r11\.u64; REX_CALL_INDIRECT_FUNC_AT_COLD')
        self.assertIn('if (rex_known || REX_PROMOTED_IS(ctr.u32, 0x%08Xu))' % F[1], got)
        self.assertIn('void f_sub_%08X(PPCContext& ctx, uint8_t* base, S& s, [[maybe_unused]] const bool rex_known) {' % F[0], got)

    def test_a_second_run_changes_nothing(self):
        got, _ = self.run_rule(copy(0, F[0], 4, F[1]))
        self.same(got)

    def test_two_tables_hold_the_function(self):
        self.same(copy(4, F[4], 8, F[5]))     # F4 stands at 4 in B and in C (that both have F5 at 8 does not matter)
        got, said = self.run_rule(copy(0, F[3], 4, F[4]))  # F3 only in B: its slot 4 is known, whoever else has F4
        self.assertIn(': 1 places', said)
        self.assertIn('== 0x%08Xu' % WHERE[1], got)

    def test_past_the_end(self):
        self.same(copy(4, F[8], 8, F[9]))     # D has two words; the next table starts behind the gap
        self.same(copy(4, F[8], 12, F[9]))    # that word is E's first
        self.same(copy(4, F[8], -4, F[5]))    # in front of the table
        self.same(copy(4, F[1], -4, F[2]))    # in front of the table, not its last word

    def test_no_function_in_the_table(self):
        self.same(copy(0, F[9], 8, F[2]))     # the word is no function
        self.same(copy(0, F[9], 12, F[2]))    # the word behind it is F2, but the table ended
        self.same(copy(0, F[9], 4, F[2]))     # another function than the promoted one stands there

    def test_an_unknown_function_ends_a_table(self):
        self.same(copy(0, F[0], 8, F[2]), functions=[f for f in F if f != F[1]])

    def test_a_function_with_a_name(self):    # (F1 is registered as aNamedOne)
        got, said = self.run_rule(copy(0, F[0], 8, F[2]))
        self.assertIn(': 1 places', said)

    def test_the_member_writes_first(self):
        for line in ('\tREX_STORE_D_U32(l_r3.u32, 0, l_r4.u32);', '\tREX_STORE_U32(l_r5.u32, l_r4.u32);', '\tsub_82010500(ctx, base);', '\tREX_SYNC();',
                     '\tl_r3.u64 = l_r4.u64;'):
            self.same(copy(0, F[0], 4, F[1], before=[line]))
        got, said = self.run_rule(copy(0, F[0], 4, F[1], before=['\tREX_STORE_D_U32(REX_R1(ctx.r1.u32), 80, l_r4.u32);']))  # its own frame
        self.assertIn(': 1 places', said)

    def test_the_guard_form_stays(self):
        self.same(copy(0, F[0], 4, F[1], kind='o'))

    def test_no_image(self):
        self.assertIn('no image', self.same(copy(0, F[0], 4, F[1]), data=None))

    def test_not_an_image(self):
        with self.assertRaises(RuntimeError):  # (the driver takes the rule back and goes on; a SystemExit would end its process)
            self.run_rule(copy(0, F[0], 4, F[1]), data=b'nothing' * 100)

    def test_a_table_in_data_that_can_be_written(self):
        data = bytearray(DATA)
        struct.pack_into('<I', data, 0x80 + 24 + 0xE0 + 36, 0xC0000040)
        self.same(copy(0, F[0], 4, F[1]), data=bytes(data))


if __name__ == '__main__':
    unittest.main(warnings='ignore')
