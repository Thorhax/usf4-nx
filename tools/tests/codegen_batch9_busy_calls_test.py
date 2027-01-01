"""Batch 10, idea 5808: tools/busy_calls.py (which calls by name run most, from the hot copies' block counts) and its rule in tools/batch9/ca.py (they are built into their caller).

    python tools/tests/codegen_batch9_busy_calls_test.py            (some seconds)

RENUT_B9_RULES=<folder>: other rules than tools/batch9. RENUT_BUSY_CALLS=<file>: another busy_calls.py than the tree's.
"""
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.environ.get('RENUT_TOOLS') or os.path.dirname(HERE)
RULES = os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9')
os.environ['RENUT_CODEGEN_BATCH9_RULES'] = RULES
sys.path[:0] = [TOOLS, RULES]
import codegen_batch9 as step  # noqa: E402

spec = importlib.util.spec_from_file_location('busy_calls', os.environ.get('RENUT_BUSY_CALLS') or os.path.join(TOOLS, 'busy_calls.py'))
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

A, B, C = '82000000', '82000300', '82000600'
REGS = '\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n\tPPCRegister r11{};\n\tPPCRegister r31{};\n\ts.Hit(0);\n'
TAIL = '\t{ ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }\n}\n'
ENTRY = 'inline void Entry(PPCContext& REX_CTX_NAME, uint8_t* base) {\n  ::banjo::hot::Fast s;\n  f_sub_%s(ctx, base, s);\n}\n}\n'
CALL = '\t{ if (s.Open()) return; ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); sub_%s(ctx, base); l_r1 = ctx.r1; l_r3 = ctx.r3; }\n'
LOOP = ('loc_82000340:\n\ts.Hit(1);\n\tREX_LOOP_BARRIER();\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 8);\n\tBANJO_HOT_STORE_D_U32(REX_RQ(l_r3), 12, r11.u32);\n\tif (s.Stopped()) return;\n\tl_r3.u64 = r11.u64;\n'
        '\tcr6.compare<uint32_t>(r11.u32, 0, xer);\n\tif (!cr6.eq) goto loc_82000340;\n\ts.Hit(2);\n')


def copy(x, body, regs=('r1', 'r3', 'r4'), entry=None):
    return ('#pragma once\nREX_EXTERN(sub_82000900);\n\nnamespace banjo::hot::n_%s {\ntemplate <class S>\n[[gnu::always_inline]] static inline void f_sub_%s(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s) {\n' % (x, x)
            + '\tREX_CARD_RUN_DECL\n' + ''.join('\tPPCRegister l_%s = ctx.%s;\n' % (r, r) for r in regs) + REGS + body + TAIL + (entry or ENTRY % x))


class BusyCalls(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='busy_')
        sys.setrecursionlimit(10000)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, copies, pairs=None):
        shutil.rmtree(self.tmp, ignore_errors=True)
        for d in ('/app/generated/hot', '/app/src/cpu/hot'):
            os.makedirs(self.tmp + d)
        files = {'/app/generated/renut_pch.h': '#pragma once\n', **{'/app/generated/hot/n_%s.h' % x: t for x, t in copies.items()}}
        if pairs is not None:
            files['/app/busy_calls.txt'] = '# caller callee weight\n' + ''.join('%s %s %d 0\n' % p for p in pairs)
        for p, t in files.items():
            with open(self.tmp + p, 'w', encoding='utf-8', newline='') as f:
                f.write(t)

    def run_rule(self, copies, pairs):
        self.put(copies, pairs)
        tree = step.Tree(self.tmp)
        _, _, error, _ = step._run_rule(tree, {}, 'i5808', 'ca')
        self.assertFalse(error, error)
        return {x: tree.read(self.tmp + '/app/generated/hot/n_%s.h' % x).decode() for x in copies}

    def test_a_busy_callee_is_built_in(self):
        old = {A: copy(A, '\tr31.u64 = l_r4.u64;\n' + CALL % B + '\tl_r3.u64 = l_r3.u64 + r31.u64;\n'), B: copy(B, LOOP, regs=('r1', 'r3', 'r5'))}
        new = self.run_rule(old, [(A, B, 300)])
        self.assertEqual(new[B], old[B], 'the callee keeps its own copy')
        t = new[A]
        self.assertNotIn(' sub_%s(ctx, base);' % B, t)
        self.assertIn('{ if (s.Open()) return; ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); f_sub_%s(ctx, base, s, l_r1, l_r3); if (s.Stopped()) return; }' % B, t, 'the stores stay, two registers go by reference')
        body = t[t.index('static inline void f_sub_%s(' % B):t.index('static inline void f_sub_%s(' % A)]
        self.assertIn('uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_r1, PPCRegister& l_r3) {', body)
        self.assertIn('\tPPCRegister l_r5 = ctx.r5;\n', body, 'what the caller does not know is loaded as before')
        self.assertNotIn(' l_r3 = ctx.r3;', body)
        self.assertEqual(re.sub(r'(?m)^\ts\.Hit\(\d+\);\n', '', LOOP + TAIL), body[body.index('loc_'):body.index('\n}\n') + 3], 'statement for statement')
        self.assertIn('REX_EXTERN(sub_82000900);', t)

    def test_what_stays_a_call(self):
        old = {A: copy(A, CALL % B), B: copy(B, LOOP)}
        self.assertEqual(self.run_rule(old, None), old, 'no list')
        self.assertEqual(self.run_rule(old, []), old, 'an empty list')
        self.assertEqual(self.run_rule(old, [(A, C, 300)]), old, 'another callee')
        big = {A: old[A], B: copy(B, LOOP + '\tr31.u64 = r31.u64 + l_r4.u64;\n' * 1300)}
        self.assertEqual(self.run_rule(big, [(A, B, 300)]), big, 'too large')
        native = {A: old[A], B: copy(B, LOOP, entry=(ENTRY % B).replace('  f_sub_', '  if (!Native(ctx, base, s)) f_sub_'))}
        self.assertEqual(self.run_rule(native, [(A, B, 300)]), native, 'a hand native stands in front of the copy')
        ring = {A: copy(A, CALL % B), B: copy(B, CALL % A)}
        self.assertEqual(self.run_rule(ring, [(A, B, 300), (B, A, 300)]), ring, 'they call each other')

    def test_no_ring_of_inlined_members(self):
        # A has the member B, and in it a real call of C; C's copy has B as a member, too: with C built in, B would call C and C would call B
        member = lambda x, body: '[[gnu::always_inline]] static inline void f_sub_%s(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_r1, PPCRegister& l_r3, PPCRegister& l_r4) {\n%s%s\treturn;\n}\ntemplate <class S>\n' % (x, REGS, body)
        def holds(x, y, inner):
            t = copy(x, '\t{ f_sub_%s(ctx, base, s, l_r1, l_r3, l_r4); if (s.Stopped()) return; }\n' % y)
            return t.replace('template <class S>\n', 'template <class S>\n' + member(y, inner), 1)
        for inner_c, built in ((CALL % C, False), ('\tl_r3.u64 = l_r3.u64 + 8;\n', True)):
            old = {A: holds(A, B, inner_c), C: holds(C, B, inner_c)}
            new = self.run_rule(old, [(A, C, 300)])
            self.assertEqual(new, old, 'B calls C and C calls B' if not built else 'nobody calls C here')
        old = {A: holds(A, B, CALL % C), C: copy(C, LOOP.replace('82000340', '82000640'))}
        self.assertIn('f_sub_%s(ctx, base, s, l_r1, l_r3, l_r4);' % C, self.run_rule(old, [(A, C, 300)])[A], 'the same place with a callee that does not come back')

    def test_a_chain_grows_from_below(self):
        old = {A: copy(A, CALL % B), B: copy(B, CALL % C), C: copy(C, LOOP.replace('82000340', '82000640'))}
        new = self.run_rule(old, [(A, B, 300), (B, C, 200)])
        call = 'f_sub_%s(ctx, base, s, l_r1, l_r3, l_r4);'
        self.assertIn(call % C, new[B])
        self.assertIn(call % B, new[A])
        self.assertIn(call % C, new[A])
        self.assertNotRegex(new[A], r'(?<!f_)sub_%s\(ctx, base\);' % C)
        self.assertEqual(new[C], old[C])
        for mine in ([A], [B, C], [C], [A, C]):      # the step's processes: each has some of the copies, and all together make the same text
            self.put(old, [(A, B, 300), (B, C, 200)])
            tree = step.Tree(self.tmp, [self.tmp.replace('\\', '/') + '/app/generated/hot/n_%s.h' % x for x in mine])
            text, _, error, copies = step._run_rule(tree, {}, 'i5808', 'ca')
            self.assertFalse(error, error)
            for x in old:
                self.assertEqual(tree.read(self.tmp + '/app/generated/hot/n_%s.h' % x).decode(), new[x] if x in mine else old[x], '%s with %s' % (x, mine))
            self.assertEqual(copies, sum(new[x] != old[x] for x in mine))

    def test_the_tool(self):
        self.put({A: copy(A, CALL % B + '\ts.Hit(1);\n' + CALL % C + '\ts.Hit(1);\n' + CALL % C), B: copy(B, LOOP), C: copy(C, LOOP)})

        def dump(name, rows):
            with open(self.tmp + '/' + name, 'w') as f:
                f.write('# banjo_hot_count\n' + ''.join('sub_%s %d %d\n' % r for r in rows))
            return self.tmp + '/' + name
        a = dump('a', [(A, 0, 10), (A, 1, 5), (B, 0, 10), (C, 0, 5)])
        b = dump('b', [(A, 0, 110), (A, 1, 65), (B, 0, 105), (C, 0, 1005)])
        s = tool.scene(a, b)
        self.assertEqual((s[A, 0], s[A, 1], s[B, 0], s[C, 0]), (100, 60, 95, 1000))
        got = tool.calls(self.tmp + '/app/generated', [s])
        self.assertEqual(got, {(A, B): [95], (A, C): [60]}, 'as often as the block, not more often than the callee; a block that stands twice shares its count')
        self.assertEqual(tool.busy(got, 1, 4000), [(A, B, [6129])])
        self.assertEqual([r[:2] for r in tool.busy(got, 1, 25)], [(A, B), (A, C)])


if __name__ == '__main__':
    unittest.main()
