"""tools/line_reader.py: what a line of a hot copy reads and writes, the one reader of batch 9's rules.

    python tools/tests/line_reader_test.py            (about 15 s)

28 December 2026: a macro that writes its arguments was seen only where it stood first on its line. i1716 writes `lfsw_3 = fb0.u32; REX_LFS_EXACT2(f30.f64,
lfsw_2, f0.f64, lfsw_3);`, and i1113b compared the f0 of an earlier load with zero (a wrong branch). Checked here: that case through the rule itself; each
macro that writes, alone, behind another statement and inside braces, through every rule file's reader; the table against the text of the macros (the SDK's
headers and every #define of the rules); the driver takes back a rule that writes a macro nobody knows, or adds one whose text writes more than the table says.
RENUT_B9_TOOLS=<another tree's tools folder>: the rule files and the driver of that tree (the cases must fail on one from before the mend).
"""
import ast
import glob
import importlib.util
import os
import re
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.environ.get('RENUT_B9_TOOLS') or os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [TOOLS, os.path.join(TOOLS, 'batch9')]
LINES = ['cb', 'cc', 'g', 'g2306', 'j2', 'm', 'r', 'rn', 'y', 'y1760', 'z', 'z2031']
STATEMENTS = ['p', 'p600', 'p602', 'p636', 'w']
_LOADED = {}


def load(name):
    if name not in _LOADED:
        s = importlib.util.spec_from_file_location('line_reader_' + name, os.path.join(TOOLS, 'batch9', name + '.py'))
        m = _LOADED[name] = importlib.util.module_from_spec(s)
        m.IDEAS, m.IMAGE_PATH, m.HOT, m.EVERY = {}, None, lambda root: [], lambda root: []  # (the driver's)
        s.loader.exec_module(m)
    return _LOADED[name]


# a statement, the registers it writes, the registers it only reads
CASES = [
    ('REX_LFS_EXACT2(l_f30.f64, lfsw_2, l_f0.f64, lfsw_3);', {'l_f30', 'l_f0'}, set()),
    ('REX_LFS_EXACT3(l_f13.f64, lfsw_0, l_f12.f64, lfsw_1, l_f11.f64, lfsw_2);', {'l_f13', 'l_f12', 'l_f11'}, set()),
    ('REX_FNEG(l_f1, l_f2);', {'l_f1'}, {'l_f2'}),
    ('REX_TEXT_COMPARE(l_r11, l_r10, l_r9, l_r8);', {'l_r11', 'l_r10', 'l_r9', 'l_r8'}, set()),
    ('REX_SKIP_COPY(l_r3, l_r4, l_r5);', {'l_r3', 'l_r4', 'l_r5'}, set()),
    ('REX_STACK_SET4(l_v3, l_r4.u32, l_r5.u32, l_r6.u32, l_r7.u32);', {'l_v3'}, {'l_r4', 'l_r5', 'l_r6', 'l_r7'}),
    ('f_sub_82000000(ctx, base, s, l_r3, l_f1, rex_card_run, RexKept<2>{rex_kp0});', {'l_r3', 'l_f1'}, set()),
    ('f___restvmx_124(ctx, base, s, l_v124, l_v125);', {'l_v124', 'l_v125'}, set()),
    ('REX_COMPARE_FLOATS(l_cr6, l_f1.f64, l_f2.f64);', {'l_cr6'}, {'l_f1', 'l_f2'}),
    ('REX_NOBODY_KNOWS(l_r3, l_r4.u32);', {'l_r3', 'l_r4'}, set()),
    ('REX_SL4_STORE(REX_ADDR_D(l_r3.u32, 16), l_v1);', set(), {'l_r3', 'l_v1'}),
    ('REX_MM_STORE_U32_C(l_r3.u32, l_r4.u32);', set(), {'l_r3', 'l_r4'}),
]


def in_a_body(rw):
    """the reader inside a walk, as the rules use it: over one body that has no register of the context's own"""
    import line_reader
    def ask(l):
        for _ in line_reader.Bodies([(0, 1, 'f', '')], ['']):
            return rw(l)
    return ask


class TestReader(unittest.TestCase):
    def test_every_rule_file_sees_it_wherever_it_stands(self):
        for name in LINES:
            rw = in_a_body(load(name).rw)
            for t, w, r in CASES:
                for form in ('\tlfsw_9 = fb9.u32; %s\n', '\t{ const u32 rex_n_ = 0; %s }\n', '\tif (cr0.eq) { l_r31.u64 = 0; %s }\n'):
                    got = rw(form % t)
                    with self.subTest(file=name, line=form % t):
                        self.assertLessEqual(w, set(got[2]))
                        self.assertFalse(set(got[1]) & w)
                        self.assertFalse(r & set(got[2]))
                        self.assertLessEqual(r, set(got[0]))

    def test_the_readers_of_statements_too(self):
        for name in STATEMENTS:
            effect = load(name).effect
            for t, w, r in CASES:
                if t.startswith('f_'):
                    continue  # (a call: its references are asked for by the summaries)
                e = effect(t)
                with self.subTest(file=name, statement=t):
                    self.assertLessEqual({x[2:] for x in w}, set(e.wr) | set(e.wp))
                    self.assertFalse({x[2:] for x in r} & (set(e.wr) | set(e.wp)) - {'v1'})  # (a vector handed whole counts as written)
            self.assertIn('r3', effect('REX_LOOP_OUT(ll_r3, ctx.r3);').cw, name)
            self.assertLessEqual({'r4', 'r5'}, set(effect('REX_HAND_PAIR(r4, rex_hp0);').cw), name)

    def test_what_was_right_stays(self):
        rw = in_a_body(load('g').rw)
        for l, want in (('\tr3.u64 = r4.u64 + r5.u64;\n', ({'r4', 'r5'}, {'r3'}, {'r3'})), ('\tif (cr6.eq) r3.u64 = r4.u64;\n', ({'cr6', 'r3', 'r4'}, set(), {'r3'})),
                        ('\tr3.u32 = r4.u32;\n', ({'r3', 'r4'} - {'r3'} | {'r3'}, set(), {'r3'})), ('\tBANJO_HOT_STORE_D_U32(r3.u32, 4, r5.u32);\n', ({'r3', 'r5'}, set(), set())),
                        ('\tr3.u64 = REX_LOAD_D_U32(r4.u32, 4);  // REX_FNEG(f1, f2);\n', ({'r4'}, {'r3'}, {'r3'}))):
            self.assertEqual(tuple(map(set, rw(l))), want, l)


BODY = """#pragma once
template <class S>
[[gnu::always_inline]] static inline void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_r27) {
\tPPCCRRegister cr6{};
\tPPCRegister f0{}, f30{}, temp{};
\tPPCRegister fb0{}, fb30{};
\tuint32_t lfsw_2, lfsw_3;
\ttemp.u32 = REX_RO_U32(0x82001000, 0x0);
\tf30.f64 = double(temp.f32);
\tfb0.u32 = REX_LOAD_D_U32(l_r27.u32, 92);
\tf0.f64 = rex::ppc::SingleToDoublePure(fb0.u32);
%s\tREX_COMPARE_SINGLES(cr6, f30.f64, f0.f64);
\tif (cr6.gt) goto loc_82000020;
\tl_r27.u64 = 0;
loc_82000020:
\treturn;
}
"""


def tree(d, body):
    os.makedirs(d + '/app/generated/hot')
    for n, t in (('renut_pch.h', '#pragma once\n'), ('hot/n_82000000.h', body)):
        with open(d + '/app/generated/' + n, 'w', newline='') as f:
            f.write(t)
    return d + '/app/generated/hot/n_82000000.h'


class TestRule(unittest.TestCase):
    def test_a_compare_behind_a_shared_load(self):
        new = '\tfb30.u32 = REX_LOAD_D_U32(l_r27.u32, 156);\n\tlfsw_2 = fb30.u32;\n\tfb0.u32 = REX_LOAD_D_U32(l_r27.u32, 160);\n\tlfsw_3 = fb0.u32; REX_LFS_EXACT2(f30.f64, lfsw_2, f0.f64, lfsw_3);\n'
        for between, taken in (('', True), (new, False)):
            with tempfile.TemporaryDirectory() as d:
                p = tree(d.replace('\\', '/'), BODY % between)
                m = load('rn')
                m.HOT = lambda root: [p]
                m.i1113b_lfs_zero_compare_anywhere(d.replace('\\', '/'))
                with open(p, newline='') as f:
                    t = f.read()
                self.assertEqual('REX_CMP_ZERO_SINGLE(cr6, lfsb_0);' in t, taken, t)
                self.assertEqual('REX_COMPARE_SINGLES(cr6, f30.f64, f0.f64);' in t, not taken)


class TestKnownClass(unittest.TestCase):
    def test_a_macro_that_moves_the_object_pointer(self):
        """i3508b: a virtual call on the object r3 pointed to at the entry; REX_SKIP_COPY(l_r3, ..) moves r3 on, the table read behind it is another object's"""
        call = ['\tl_r11.u64 = REX_LOAD_D_U32(l_r3.u32, 0);', '\tl_r10.u64 = REX_LOAD_D_U32(l_r11.u32, 8);', '\tctr.u64 = l_r10.u64;',
                '\tif (REX_PROMOTED_IS(ctr.u32, 0x82000100u)) [[likely]] { f_sub_82000100(ctx, base, s); } else { }', '}']
        m = load('l')
        for between, known in (([], True), (['\tl_r4.u64 = l_r3.u64;'], True), (['\tl_r3.u64 = l_r4.u64;'], False), (['\tREX_SKIP_STRLEN(l_r3);'], False),
                               (['\t{ const u32 rex_tca_ = r11.u32; REX_TEXT_COMPARE(r11, l_r10, l_r3, l_r8); }'], False)):
            L = ['static void f_sub_82000000(PPCContext& ctx) {'] + between + call
            self.assertEqual(bool(m._own_sites(L, 0, len(L) - 1)), known, between)

    def test_the_frame_rules_own_reader(self):
        """y.py's r1_offsets, r1_tainted, last_def, unwritten (i1700 to i1703): a register that a macro moves is no longer r1 + 80, and a copy made by a macro is made from r1"""
        L = ['\tl_r9.s64 = l_r1.s64 + 80;', '\tREX_SKIP_STRLEN(l_r9);', '\tREX_LOOP_IN(ll_r8, l_r9);', '\tl_r7 = ll_r8;', '\tr5.u64 = l_r7.u64;', '\tr6.u64 = r4.u64;']
        m = load('y')
        off = m.r1_offsets(L, 0, len(L))
        self.assertEqual(off[1].get('l_r9'), 80)
        self.assertNotIn('l_r9', off[2])
        T = m.r1_tainted(L, 0, len(L))
        self.assertLessEqual({'l_r9', 'll_r8', 'l_r7', 'r5'}, T)
        self.assertNotIn('r6', T)
        self.assertFalse(m.unwritten(L, 1, 2, 'l_r9'))
        self.assertTrue(m.unwritten(L, 2, 5, 'l_r9'))
        self.assertIsNone(m.last_def(L, 0, 5, 'l_r9'))

    def test_what_is_no_denormal(self):
        """y.py's not_denormal (i1714's fsel) and vector_classes, equal_words: a loop's way out writes the outer register, a macro behind a statement the vector"""
        m = load('y')
        L = ['\tl_f1.f64 = double(REX_LOAD_F32(8));', '\tREX_LOOP_IN(ll_f1, l_f1);', '\tll_f1.u64 = l_r3.u64;', '\tREX_LOOP_OUT(ll_f1, l_f1);',
             '\tlfsw_1 = fb8.u32; REX_LFS_EXACT2(l_f9.f64, lfsw_0, l_f8.f64, lfsw_1);', '\tl_f9 = l_f1;', '\treturn;']
        S = m.not_denormal(L, 0, len(L))
        self.assertEqual(S[2], {'l_f1', 'll_f1'})
        self.assertEqual(S[3], {'l_f1'})
        self.assertEqual(S[4], set())
        self.assertEqual(S[5], {'l_f9', 'l_f8'})
        self.assertEqual(S[6], {'l_f8'})
        one = '\tsimde_mm_store_si128((simde__m128i*)l_v3.u8, simde_mm_set1_epi32(int(0x3F800000)));'
        for macro, known in (('REX_SL4_STORE(REX_ADDR_D(l_r3.u32, 16), l_v3);', True), ('REX_STACK_SET4(l_v3, l_r4.u32, l_r5.u32, l_r6.u32, l_r7.u32);', False)):
            V = m.vector_classes([one, '\trex_a = 1; ' + macro, '\treturn;'], 0, 3)
            self.assertEqual(V[2], {('n', 'l_v3')} if known else set(), macro)


RULE = """import glob
def i1_known(root): add(root, 'REX_FNEG(f1, f2);', '#define REX_FNEG(d, s) ((d).f64 = -(s).f64)\\n')
def i2_unknown(root): add(root, 'REX_TAKES_BOTH(f1, f2);', '#define REX_TAKES_BOTH(a, b) ((a).f64 = (b).f64)\\n')
def i3_table_wrong(root): add(root, 'r3.u64 = 1;', '#define REX_LOW_ONE(a, b) ((a).f64 = (b).f64)\\n')
def i4_no_register(root): add(root, 'REX_SAYS_NOTHING(7);', '#define REX_SAYS_NOTHING(a) ((void)0)\\n')
def i5_after(root): add(root, 'r4.u64 = 1;', '')
def add(root, line, pch):
    for p in glob.glob(root + '/app/generated/hot/n_*.h'):
        t = open(p, encoding='utf-8', newline='').read()
        open(p, 'w', encoding='utf-8', newline='').write(t.replace('\\treturn;\\n', '\\t' + line + '\\n\\treturn;\\n'))
    p = root + '/app/generated/renut_pch.h'
    t = open(p, encoding='utf-8', newline='').read()
    if pch: open(p, 'w', encoding='utf-8', newline='').write(t + pch)
    print('1 places')
"""


class TestDriver(unittest.TestCase):
    def test_a_rule_that_writes_what_nobody_can_read_is_taken_back(self):
        with tempfile.TemporaryDirectory() as d:
            d = d.replace('\\', '/')
            os.makedirs(d + '/rules')
            with open(d + '/rules/a.py', 'w') as f:
                f.write(RULE)
            with open(d + '/rules/order.txt', 'w') as f:
                f.write(''.join('i%d a\n' % i for i in range(1, 6)))
            tree(d + '/t', BODY % '')
            old = os.environ.get('RENUT_CODEGEN_BATCH9_RULES')
            os.environ['RENUT_CODEGEN_BATCH9_RULES'] = d + '/rules'
            try:
                s = importlib.util.spec_from_file_location('line_reader_driver', os.path.join(TOOLS, 'codegen_batch9.py'))
                m = importlib.util.module_from_spec(s)
                s.loader.exec_module(m)
            finally:
                if old is None:
                    del os.environ['RENUT_CODEGEN_BATCH9_RULES']
                else:
                    os.environ['RENUT_CODEGEN_BATCH9_RULES'] = old
            said = []
            changed, failed = m.run_all(d + '/t', [(r[0], r[1], False) for r in m.ORDER], 1, said.append)
            self.assertEqual(failed, ['i2', 'i3'])
            self.assertIn('REX_TAKES_BOTH', [x for x in said if 'i2 ' in x][0])
            self.assertIn('REX_LOW_ONE', [x for x in said if 'i3 ' in x][0])
            t = b''.join(changed.values()).decode()
            for x, there in (('REX_FNEG(f1, f2);', 1), ('REX_TAKES_BOTH', 0), ('r3.u64 = 1;', 0), ('REX_SAYS_NOTHING(7);', 1), ('r4.u64 = 1;', 1)):
                self.assertEqual(x in t, bool(there), x)


class TestTable(unittest.TestCase):
    def headers(self):
        out = []
        for p in glob.glob(ROOT + '/sdk/include/rex/ppc/*.h') + glob.glob(ROOT + '/app/src/cpu/*.h') + glob.glob(ROOT + '/app/generated/renut_pch.h'):
            with open(p, encoding='utf-8', errors='replace') as f:
                out.append(f.read())
        return out

    def rules(self):
        """the text constants of the rule files and of the other steps: the macros they define are among them"""
        out = []
        for p in sorted(glob.glob(TOOLS + '/batch9/*.py') + glob.glob(TOOLS + '/*.py')):
            with open(p, encoding='utf-8') as f:
                t = ast.parse(f.read())
            T = [n.value if isinstance(n.value, str) else n.value.decode('utf-8', 'replace') for n in ast.walk(t) if isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes))]
            out.append('\n'.join(x for x in T if x.count('/*') == x.count('*/')) + '\n')  # ('hot/*.h' would open a comment)
        return out

    def test_no_macro_writes_more_than_the_table_says(self):
        import line_reader
        H, R = self.headers(), self.rules()
        self.assertGreater(sum(len(re.findall('define', t)) for t in R), 300)
        self.assertEqual(line_reader.false_names('\n'.join(H + R)), {})

    def test_the_text_alone_finds_the_writers(self):
        """false_names would see a macro of each writing kind if the table did not have it"""
        import line_reader
        found = line_reader.written_arguments('\n'.join(self.headers() + self.rules()))
        for n in ('REX_LFS_EXACT2', 'REX_LFS_EXACT3', 'REX_FNEG', 'REX_FABS', 'REX_TEXT_COMPARE', 'REX_CMP_ZERO_SINGLE', 'REX_STACK_SET4', 'CompareAnyMode'):
            self.assertLessEqual(set(line_reader.WRITES[n]), set(found.get(n, ())), n)

    def test_a_macro_that_asks_another(self):
        import line_reader
        t = '#define REX_LOW_A(d, s) REX_LOW_B(s, d)\n#define REX_LOW_B(x, y) do { y.u64 = (x).u64; \\\n } while (0)\n#define REX_LOW_C(x) ((x).u64 == 1)\n'
        self.assertEqual(line_reader.false_names(t), {'REX_LOW_A': [0], 'REX_LOW_B': [1]})


if __name__ == '__main__':
    unittest.main()
