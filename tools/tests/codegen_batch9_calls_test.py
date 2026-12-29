"""codegen_batch9_calls_test.py: the rules about calls (tools/batch9/ca.py, and idea 5312 in w.py).

    python tools/tests/codegen_batch9_calls_test.py            (some seconds)

Each rule gets a small function with its shape: it has to take it, it has to leave the shape beside it that it must not take, and what stands behind a statement
on the same line has to stay (the fault of 27 December 2026, codegen_batch9_lines_test.py). The rules that rest on runs of the game (app/batch9_evidence.json) do nothing without the file.
RENUT_B9_RULES=<folder>: other rules than tools/batch9.
"""
import collections
import json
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
os.environ.pop('RENUT_BATCH9_EVIDENCE', None)
sys.path[:0] = [TOOLS, RULES]
import codegen_batch9 as step  # noqa: E402

A = '82000000'
BEHIND = ' ctx.r1 = l_r1;'
PCH = '''#pragma once
#define REX_RQ(r) (r)
#define REX_R1(x) (x)
#define REX_ADDR_D(r, d) (base + (r) + (d))
#define REX_LOAD_D_U8(r, d) (*(REX_GUEST_VOLATILE u8*)REX_ADDR_D(r, d))
#define REX_LOAD_D_U16(r, d) __builtin_bswap16(*(REX_GUEST_VOLATILE u16*)REX_ADDR_D(r, d))
#endif
'''
SIG = '[[gnu::always_inline]] static inline void f_sub_%s(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s%s) {\n'
HEAD = ('#pragma once\nnamespace banjo::hot::n_%s {\ntemplate <class S>\n' % A + SIG % (A, '') + '\tREX_CARD_RUN_DECL\n'
        + ''.join('\tPPCRegister l_%s = ctx.%s;\n' % (r, r) for r in ('r1', 'r3', 'r4', 'r9'))
        + '\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n\tPPCRegister r11{};\n\tPPCRegister r12{};\n\tPPCRegister r31{};\n\tPPCRegister ctr{};\n\tPPCRegister temp{};\n\ts.Hit(0);\n')
TAIL = '\t{ ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }\n}\n%s}\n'
CALL = '\t{ if (s.Open()) return; ctx.r1 = l_r1; ctx.r3 = l_r3;%s REX_CARD_FLUSH(); sub_%s(ctx, base); l_r1 = ctx.r1; l_r3 = ctx.r3; }\n'
POINTER = '\t{ if (s.Open()) return; ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); REX_CALL_INDIRECT_FUNC_AT(0x%s, %d, ctr.u32); l_r1 = ctx.r1; l_r3 = ctx.r3; }\n'

CARRY = '\txer.ca = (r11.s32 < 0) & ((r11.u32 & 0x3) != 0);\n\tr12.s64 = r11.s32 >> 2;\n\tcr6.compare<int32_t>(r12.s32, 0, xer);\n\tif (cr6.eq) goto loc_82000040;\n\tl_r3.u64 = r12.u64;\nloc_82000040:\n\ts.Hit(1);\n'
CARRY_READ = CARRY + '\ttemp.u64 = r11.u64 + r12.u64 + xer.ca;\n\tl_r3.u64 = temp.u64;\n'
HALF = '\tr11.u64 = REX_LOAD_D_U16(l_r3.u32, 6);\n\tr12.u64 = r11.u64 + 1;\n\tl_r3.u64 = r12.u64;\n'
HALF_BACK = '\tr11.u64 = REX_LOAD_D_U16(l_r3.u32, 6);\n\tBANJO_HOT_STORE_D_U16(l_r4.u32, 6, r11.u16);\n\tif (s.Stopped()) return;\n'
JUMP = ('\tcr6.compare<uint32_t>(r11.u32, 5, xer);\n\tif (cr6.gt) goto loc_82000070;\n\t{ u32 sw1_0 = r11.u32; __asm__("" : "+r"(sw1_0)); if (sw1_0 > 5u) __builtin_unreachable(); switch (sw1_0) {  // 1171\n'
        '\tcase 0: goto loc_82000040;\n\tcase 1: goto loc_82000050;\n\tcase 2: __asm__ volatile("nop // 0"); __builtin_unreachable();\n\tcase 3: goto loc_82000060;\n'
        '\tcase 4: __asm__ volatile("nop // 1"); __builtin_unreachable();\n\tcase 5: __asm__ volatile("nop // 2"); __builtin_unreachable();\n\tdefault: __builtin_unreachable(); } }\n'
        'loc_82000040:\n\tl_r3.s64 = 1;\nloc_82000050:\n\tl_r3.s64 = 2;\nloc_82000060:\n\tl_r3.s64 = 3;\nloc_82000070:\n\ts.Hit(1);\n')
ADDRESS = ('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r31), 8);\n' + CALL % ('', '82000300')
           + '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 12);\n\tl_r3.u64 = r11.u64 + r12.u64;\n')
QUIET = ('\tcr6.compare<int32_t>(r11.s32, 0, xer);\n\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto loc_82000040;\n\ts.Hit(1);\n' + POINTER % (A, 0)
         + 'loc_82000040:\n\ts.Hit(2);\n' + POINTER % (A, 1))
WORD = '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n\tr12.u64 = r11.u64 + 1;\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n\tl_r3.u64 = r11.u64 + r12.u64;\n'
M = '82000200'
SELDOM = ('\t{ PPCRegister t_r7 = ctx.r7; PPCRegister t_r8 = ctx.r8; f_sub_%s(ctx, base, s, l_r3, t_r7, t_r8); ctx.r7 = t_r7; ctx.r8 = t_r8; if (s.Stopped()) return; }\n' % M)
SELDOM_MEMBER = ('template <class S>\n' + SIG % (M, ', PPCRegister& l_r3, PPCRegister& l_r7, PPCRegister& l_r8') + '\tPPCCRRegister cr6{};\n\tPPCXERRegister xer{};\n'
                 '\tl_r8.u64 = l_r8.u64 + l_r3.u64;\n\tl_r8.u64 = l_r8.u64 << 1;\n\tcr6.compare<int32_t>(l_r3.s32, 0, xer);\n'
                 '\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.980)) goto loc_82000240;\n\tl_r7.u64 = l_r7.u64 + 1;\nloc_82000240:\n\treturn;\n}\n')
def check(kind, left, right, way, label, site):
    """a compare, a jump over the call that follows it, the call through a pointer, the label"""
    return '\tcr6.compare<%s>(%s, %s, xer);\n\tif (%s) goto loc_%s;\n' % (kind, left, right, way, label) + POINTER % (A, site) + 'loc_%s:\n\ts.Hit(%d);\n' % (label, site + 1)


COLD_FORM = '#define REX_CALL_INDIRECT_FUNC_AT_COLD(function, site, x) RexCallTargetCold(ctx, base, (uint32_t)(x))\n'
FAILED = (check('uint32_t', 'r11.u32', 'r12.u32', 'cr6.lt', '82000040', 0) + check('uint32_t', 'r31.u32', '0', '!cr6.eq', '82000050', 1)
          + check('int32_t', 'r11.s32', '3', '!cr6.lt', '82000060', 2) + check('int32_t', 'r11.s32', 'r12.s32', 'cr6.lt', '82000070', 3)
          + check('int32_t', 'r11.s32', '7', '__builtin_expect_with_probability(!cr6.eq, 1, 0.500)', '82000080', 4)
          + check('uint32_t', 'r31.u32', '0', '!cr6.eq', '82000090', 1000) + POINTER % (A, 6))
TWO_WAYS = ('\tcr6.compare<int32_t>(r12.s32, 1, xer);\n\tif (cr6.gt) goto loc_82000040;\n\tcr6.compare<uint32_t>(r31.u32, 0, xer);\n\tif (!cr6.eq) goto loc_82000050;\nloc_82000040:\n\ts.Hit(1);\n'
            + POINTER % (A, 0) + 'loc_82000050:\n\ts.Hit(2);\n')
PROMOTED = ('\tif (REX_PROMOTED_IS(ctr.u32, 0x82000300u)) [[likely]] {' + (CALL % ('', '82000300')).strip()[1:-1] + '} else [[unlikely]] {' + (POINTER % (A, 0)).strip()[1:-1] + '}\n')
SHARED = '''[[gnu::always_inline]] static inline uint32_t rex_target_place_(uint32_t t) { return t & 2047u; }
[[gnu::always_inline]] static inline PPCFunc* rex_target_function_(uint32_t t, PPCContext& ctx, uint8_t* base) { return 0; }
[[gnu::noinline, gnu::cold]] inline PPCFunc* RexSiteFind(uint64_t* slot, uint32_t t, PPCContext& ctx, uint8_t* base) { return 0; }
#define REX_CALL_INDIRECT_FUNC_AT(function, site, x)  \\
  do {  \\
    PPCFunc* const rex_site_f_ = RexSiteFind(&rex_site_cache_, rex_site_t_, ctx, base);  \\
  } while (0)
'''
SEEN = ['%s 1' % A, '82000900 0']
PLAIN = re.compile(r'^\t(?:BANJO_HOT_STORE\w*\(|(?:l_)?r\d+\.\w+ = |temp\.\w+ = |xer\.ca = )[^\n{}]*?;(?=\r?$)', re.M)


def hand_overs(text):
    text = re.sub(r'//[^\n]*', '', text)
    return collections.Counter(re.findall(r'\bctx\.(\w+) = l_\1;', text))


def step_text(t, path):
    """a file of the rule's tree behind the rule"""
    return t.tree.read(t.tmp + path).decode()


class TestCalls(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='b9c_')
        sys.setrecursionlimit(10000)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def has(self, rule, module='ca'):
        path = os.path.join(RULES, module + '.py')
        if not os.path.isfile(path):
            return False
        with open(path, encoding='utf-8') as f:
            return re.search(r'(?m)^def %s_' % rule, f.read()) is not None

    def run_rule(self, rule, body, more='', evidence=None, guest='', localized='', pch=PCH, bulk=None, read_only=None, files=(), module=None):
        """(the copy's text in front, behind, the shared header behind) of one rule of the folder's own order or file"""
        shutil.rmtree(self.tmp, ignore_errors=True)
        for d in ('/app/generated/hot', '/app/src/cpu/hot'):
            os.makedirs(self.tmp + d)
        text = HEAD + body + TAIL % more
        files = {**dict(files), '/app/generated/renut_pch.h': pch, '/app/generated/hot/n_%s.h' % A: text}
        if guest:
            files['/app/generated/renut_recomp.0.cpp'] = guest
            files['/app/src/cpu/hot/localized.txt'] = localized
        if bulk is not None:
            files['/app/src/cpu/hot/localized_bulk.txt'] = bulk
        if evidence is not None:
            files['/app/batch9_evidence.json'] = json.dumps(evidence)
        for p, t in files.items():
            os.makedirs(os.path.dirname(self.tmp + p), exist_ok=True)
            with open(self.tmp + p, 'w', newline='') as f:
                f.write(t)
        tree = step.Tree(self.tmp)
        mods = {}
        if read_only:
            mods['ca'] = step.load_module('ca', tree)
            mods['ca']._ro_range = lambda root: read_only
        self.tree = tree
        out, _, error, _ = step._run_rule(tree, mods, rule, module or ('w' if rule in ('i5312', 'i5313') else 'p' if rule.startswith('i541') and len(rule) == 5 else 'ca'))
        self.assertFalse(error, '%s: %s' % (rule, error))
        new = tree.read(self.tmp + '/app/generated/hot/n_%s.h' % A).decode()
        return text, new, tree.read(self.tmp + '/app/generated/renut_pch.h').decode()

    def behind(self, rule, body, **kw):
        """the shape with a hand-over behind each plain statement in turn: none may be lost, and the rule still takes the shape"""
        at = [m.end() for m in PLAIN.finditer(body)]
        self.assertGreater(len(at), 0)
        for k in at:
            old, new, _ = self.run_rule(rule, body[:k] + BEHIND + body[k:], **kw)
            self.assertEqual(hand_overs(old) - hand_overs(new), collections.Counter(), '%s: %s' % (rule, body[:k].split('\n')[-1]))

    def test_5322_a_carry_nobody_reads(self):
        old, new, _ = self.run_rule('i5322', CARRY)
        self.assertNotIn('.ca = ', new)
        self.assertEqual(new.replace('\t;\n', ''), re.sub(r'\txer\.ca = [^\n]*\n', '', old))
        old, new, _ = self.run_rule('i5322', CARRY_READ)
        self.assertEqual(old, new, 'a carry that an addition reads')
        self.behind('i5322', CARRY)
        called = CARRY.replace('\txer.ca = (r11.s32 < 0)', '\txer.ca = Ask(r11.s32)')
        old, new, _ = self.run_rule('i5322', called)
        self.assertEqual(old, new, 'the right side calls something')

    def test_5323_the_struct_is_a_constant(self):
        old, new, _ = self.run_rule('i5323', re.sub(r'\txer\.ca = [^\n]*\n', '', CARRY))
        self.assertIn('static constexpr PPCXERRegister xer{};', new)
        for body in (CARRY, CARRY_READ):
            old, new, _ = self.run_rule('i5323', body)
            self.assertEqual(old, new, 'somebody writes or reads it')

    def test_5325_a_halfword(self):
        old, new, pch = self.run_rule('i5325', HALF)
        self.assertIn('r11.u64 = REX_Q16(REX_LOAD_D_U16(l_r3.u32, 6));', new)
        self.assertEqual(pch.count('#define REX_Q16(v)'), 2)
        old, new, _ = self.run_rule('i5325', HALF_BACK)
        self.assertEqual(old, new, 'the halfword goes back to memory: the two swaps cancel')
        self.behind('i5325', HALF)

    def test_5315_a_table_jump(self):
        old, new, _ = self.run_rule('i5315', JUMP)
        self.assertEqual(new.count('__asm__ goto('), 1)
        T = re.findall(r'\.word\\t%l\[(\w+)\]', new)
        self.assertEqual(T, ['loc_82000040', 'loc_82000050', 'loc_82000040', 'loc_82000060'], 'the real cases, a filler takes the first')
        i = new.index('#else\n'); j = new.index('#endif\n', i)
        self.assertIn(new[i + 6:j], old, 'every other compiler keeps the switch')
        self.behind('i5315', JUMP)
        two = JUMP.replace('\tcase 3: goto loc_82000060;', '\tcase 3: goto loc_82000050;')
        old, new, _ = self.run_rule('i5315', two)
        self.assertEqual(old, new, 'two targets are no table')
        gap = JUMP.replace('\tcase 1: goto loc_82000050;\n', '')
        old, new, _ = self.run_rule('i5315', gap)
        self.assertEqual(old, new, 'a number the switch does not name')

    def test_5311v_a_reload_wanted_behind_the_loop(self):
        loop = ('loc_82000040:\n\ts.Hit(1);\n\t{ if (s.Open()) return; ctx.r1 = l_r1; REX_CARD_FLUSH(); sub_82000300(ctx, base); l_r3 = ctx.r3; }\n%s'
                '\tr31.s64 = r31.s64 + -1;\n\tcr6.compare<int32_t>(r31.s32, 0, xer);\n\tif (__builtin_expect_with_probability(!cr6.eq, 1, 0.970)) goto loc_82000040;\n\ts.Hit(2);\n\tr11.u64 = l_r3.u64;\n\tl_r3.u64 = r11.u64 + 1;\n')
        old, new, _ = self.run_rule('i5311v', loop % '')
        self.assertEqual((old.count('l_r3 = ctx.r3;'), new.count('l_r3 = ctx.r3;')), (2, 1), 'the load at the entry waits as well')
        self.assertGreater(new.index('l_r3 = ctx.r3;'), new.index('goto loc_82000040'), 'it stands behind the loop')
        old, new, _ = self.run_rule('i5311v', loop % '\tr11.u64 = l_r3.u64;\n')
        self.assertEqual(new, old, 'every pass reads it')

    def test_5356_a_later_target_seldom_called(self):
        first, last = PROMOTED.split('} else [[unlikely]] {')
        arm = '} else if (REX_PROMOTED_IS(ctr.u32, 0x%su)) [[unlikely]] {' + (CALL % ('', '%s')).strip()[1:-1]
        body = (first + arm % (('82000400',) * 2) + arm % (('82000500',) * 2) + '} else [[unlikely]] {' + last).replace('_FUNC_AT(', '_FUNC_AT_COLD(')
        pch = PCH + COLD_FORM
        old, new, _ = self.run_rule('i5356b', body, pch=pch, bulk='82000400 12 console samples\n82000500 1 console samples\n')
        self.assertEqual(new, old.replace(arm % (('82000500',) * 2), ''))
        old, new, _ = self.run_rule('i5356b', body, pch=pch, bulk='82000600 3 console samples\n')
        self.assertEqual(new, old.replace(arm % (('82000400',) * 2) + arm % (('82000500',) * 2), ''), 'nobody saw them')
        self.assertIn('REX_PROMOTED_IS(ctr.u32, 0x82000300u)', new, 'the first target stays')
        old, new, _ = self.run_rule('i5356b', body, pch=pch)
        self.assertEqual(new, old, 'a tree without lists')
        old, new, _ = self.run_rule('i5356b', body.replace('_FUNC_AT_COLD(', '_FUNC_AT('), pch=pch, bulk='82000600 3 console samples\n')
        self.assertEqual(new, old, 'a last arm that keeps a word of its own for what comes')

    def by_table(self, rule, body, **kw):
        kw.setdefault('read_only', (0x82000000, 0x82010000))
        return self.run_rule(rule, body, pch=PCH.replace('#endif\n', SHARED + '#endif\n'), **kw)

    def test_5357_a_call_by_the_class_table(self):
        for rule, name, kind in (('i5357', 'TABLE', ''), ('i5358', 'SLOT', '_NC')):
            body = '\tr12.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 0);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r12), 24);\n\tl_r4.u64 = r12.u64;\n\tctr.u64 = r11.u64;\n' + (POINTER % (A, 3)).replace('_AT(', '_AT%s(' % kind) + '\tr11.s64 = 0;\n'
            old, new, pch = self.by_table(rule, body)
            call = re.search(r'REX_CALL_INDIRECT_%s_AT\(0x%s, 3, (\w+), 24u\);' % (name, A), new)
            self.assertTrue(call, new)
            self.assertIn('uint32_t %s; %s = r12.u32;' % ((call.group(1),) * 2), new)
            self.assertNotIn('ctr.u64 =', new)
            self.assertNotIn('r11.u64 = REX_LOAD', new)
            self.assertEqual(hand_overs(new), hand_overs(old))
            self.assertIn('#ifndef REX_CALL_INDIRECT_%s_AT' % name, pch, 'the form for a build without words')
            self.assertIn('0x82000000u < 0x10000u', pch)
            for a, b, why in (('\tctr.u64', '\tBANJO_HOT_STORE_D_U32(l_r4.u32, 0, r12.u32);\n\tctr.u64', 'a store in between'), ('\tr11.s64 = 0;\n', '\tl_r3.u64 = r11.u64;\n', 'the address is read behind the call'),
                              ('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r12), 24);', '\tr11.u64 = l_r4.u64;', 'no slot'), ('\tctr.u64', 'loc_82000040:\n\tctr.u64', 'a way in between'), ('l_r4.u64 = r12.u64', 'l_r4.u64 = r11.u64', 'handed over')):
                self.assertIn(a, body)
                old, new, _ = self.by_table(rule, body.replace(a, b, 1) + ('\tif (cr6.eq) goto loc_82000040;\n' if 'loc_' in b else ''))
                self.assertEqual(new, old, why)
            old, new, _ = self.by_table(rule, '\tuint32_t rex_tb_4; rex_tb_4 = r12.u32;\n' + body)
            self.assertEqual(sorted(re.findall(r'uint32_t (\w+);', new)), ['rex_tb_4', 'rex_tb_5'], 'the other rule was in this function before')
            old, new, _ = self.by_table(rule, body, read_only=(0, 0) and None)
            self.assertEqual(new, old, 'no image')
            old, new, _ = self.run_rule(rule, body, read_only=(0x82000000, 0x82010000))
            self.assertEqual(new, old, 'a tree whose calls have another form')

    def test_5359_shuffles_by_two_permutes(self):
        import itertools
        import random
        lanes = {'v0': 'abcd', 'v1': 'efgh'}
        one = re.compile(r'const float32x4_t (\w+) = (?:REX_SHUF_HALF\()?__builtin_shufflevector\((\w+), (\w+), (\d), (\d), (\d), (\d)\)\)?;')
        single = [[0, 4, 2, 6], [1, 5, 3, 7], [0, 4, 1, 5], [2, 6, 3, 7], [0, 2, 4, 6], [1, 3, 5, 7], [1, 2, 3, 4], [2, 3, 4, 5], [3, 4, 5, 6], [1, 0, 3, 2]] + [[k] * 4 for k in range(4)]
        random.seed(1)
        masks = [(2, 2, 2, 6), (1, 1, 5, 5), (3, 7, 7, 7), (0, 0, 4, 4), (0, 4, 2, 6), (4, 5, 6, 7), (2, 1, 1, 2), (0, 0, 0, 1)] + random.sample(list(itertools.product(range(8), repeat=4)), 120)
        body = '\t{\n' + ''.join('\tconst float32x4_t x%d = __builtin_shufflevector(v0, %s, %d, %d, %d, %d);\n' % ((k, 'v0' if max(m) < 4 else 'v1') + m) for k, m in enumerate(masks)) + '\t}\n'
        for rule in ('i5359',):
            old, new, pch = self.run_rule(rule, body)
            self.assertIn('#define REX_SHUF_HALF(v) (v)', pch)
            for text in (old, new):
                have = dict(lanes)
                for r, a, b, *k in one.findall(text):
                    k = [int(x) for x in k]
                    have[r] = ''.join((have[a] + have[b])[x] for x in k)
                    if text is new and (r.endswith('_t') or a.endswith('_t') or b.endswith('_t')):
                        k = [x & 3 for x in k] if a == b else k
                        self.assertTrue(k in (single if a != b else [[x & 3 for x in v] for v in single]) or sum(x != n for n, x in enumerate(k)) == 1 or sum(x - 4 != n for n, x in enumerate(k)) == 1, (r, a, b, k))
                if text is old: want = have
            self.assertEqual({r: v for r, v in have.items() if not r.endswith('_t')}, want)
            self.assertGreater(new.count('REX_SHUF_HALF('), 0 if rule == 'i5361' else 30)

    def test_5326_a_register_a_member_seldom_touches(self):
        old, new, _ = self.run_rule('i5326', SELDOM, more=SELDOM_MEMBER)
        self.assertIn('f_sub_%s(ctx, base, s, l_r3, ctx.r7, t_r8);' % M, new)
        self.assertNotIn('t_r7', new)
        self.assertIn('PPCRegister t_r8 = ctx.r8;', new, 'used on every way: a local pays')
        self.assertIn('ctx.r8 = t_r8;', new)
        k = SELDOM.index(' ctx.r7 = t_r7;')
        old, new, _ = self.run_rule('i5326', SELDOM[:k] + BEHIND + SELDOM[k:], more=SELDOM_MEMBER)
        self.assertEqual(hand_overs(old) - hand_overs(new), collections.Counter())

    def cold_sites(self, rule, body, **kw):
        old, new, _ = self.run_rule(rule, body, pch=PCH + COLD_FORM, **kw)
        self.assertEqual(new.replace('_AT_COLD(', '_AT(').replace('_AT_NC(', '_AT('), old.replace('_AT_NC(', '_AT('), 'nothing but the name of the call')
        return [int(x) for x in re.findall(r'FUNC_AT_COLD\(0x%s, (\d+), ' % A, new)]

    def test_5336_calls_behind_a_failed_check(self):
        self.assertEqual(self.cold_sites('i5336', FAILED), [0, 1, 4], 'index past its bound, null pointer, one certain number; not: small numbers, signed bounds, tail jumps, the usual way')
        self.assertEqual(self.cold_sites('i5336', TWO_WAYS), [], 'another way leads there too')
        old, new, _ = self.run_rule('i5336', FAILED)
        self.assertEqual(old, new, 'a tree without the cold form')

    def test_5342_calls_without_a_promotion(self):
        seldom = FAILED.replace('(cr6.lt) goto loc_82000070', '(__builtin_expect_with_probability(cr6.lt, 1, 0.900)) goto loc_82000070'); marked = seldom.replace('0.900', '0.980')
        self.assertEqual(self.cold_sites('i5342', marked), [], 'no call of the tree is promoted: nobody has looked')
        self.assertIn(3, self.cold_sites('i5342', marked + PROMOTED))
        if '_marked_rare' not in open(os.path.join(RULES, 'ca.py'), encoding='utf-8').read():
            return
        self.assertNotIn(6, self.cold_sites('i5342', marked + PROMOTED), 'the usual way')
        self.assertNotIn(3, self.cold_sites('i5342', seldom + PROMOTED), 'odds alone are no word about how often it runs (27 December 2026: a call that ran 334 times a frame)')
        asked = lambda rule, body, lines: self.cold_sites(rule, body, files={'/app/indirect_busy.txt': '# busy\n' + lines})
        self.assertIn(3, asked('i5342', seldom + PROMOTED, ''), 'the census has looked, and it is not busy')
        self.assertNotIn(3, asked('i5342', seldom + PROMOTED, '%s 3   # 334 a frame\n' % A), 'busy')
        self.assertEqual(asked('i5336', FAILED, '%s 1   # busy\n' % A), [0, 4], 'a busy call behind a failed check')

    def test_5346_listed_calls_on_rare_ways(self):
        rare = FAILED.replace('(cr6.lt) goto loc_82000070', '(__builtin_expect_with_probability(cr6.lt, 1, 0.980)) goto loc_82000070').replace('FUNC_AT(', 'FUNC_AT_NC(')
        self.assertIn(3, self.cold_sites('i5346', rare))
        for x, why in ((6, 'the usual way'), (1000, 'a tail jump')):
            self.assertNotIn(x, self.cold_sites('i5346', rare), why)
        self.assertEqual(self.cold_sites('i5346', rare.replace('0.980', '0.800')), [x for x in self.cold_sites('i5346', rare) if x != 3], 'one run in five is not rare')
        self.assertEqual(self.cold_sites('i5346', rare.replace('FUNC_AT_NC(', 'FUNC_AT(')), [], 'the plain form is idea 5342\'s')

    def test_5369_a_native_gets_numbers(self):
        site = '\t{ ctx.r1 = l_r1; ctx.r3 = l_r3; ctx.r4 = l_r4; ctx.r9 = l_r9; REX_CARD_FLUSH(); if (!::banjo::hand::n_%s::Native(ctx, base, s)) { REX_DECLINED(f_sub_%s, base, s); } l_r3 = ctx.r3; }\n' % (M, M)
        made = '\tl_r3.s64 = l_r1.s64 + 80;\n\tl_r4.s64 = 64;\n\tBANJO_HOT_STORE_D_U32(r11.u32, 0, r12.u32);\n\tif (s.Stopped()) return;\n'
        numbers = 'ctx.r1.u64 = %s.u64; ctx.r3.u64 = %s; ctx.%s; ctx.r9.u64 = l_r9.u64;'
        plain = numbers % ('l_r1', 'l_r3.u64', 'r4.u64 = l_r4.u64')
        def sites(text):
            return re.findall(r'ctx\.r1(?:\.\w+)? = .*?ctx\.r9(?:\.\w+)? = \w+(?:\.\w+)?;', text)
        old, new, pch = self.run_rule('i5369', made + site)
        self.assertEqual(sites(new), [numbers % ('rex_sp', 'REX_FRAME_ARG(rex_sp, 80)', 'r4.s64 = 64')])
        self.assertIn('{ const PPCRegister rex_sp = l_r1; REX_STACK_RANGE(rex_sp); ctx.r1', new)
        self.assertEqual(new.replace('const PPCRegister rex_sp = l_r1; REX_STACK_RANGE(rex_sp); ' + sites(new)[0], sites(old)[0]), old, 'nothing else')
        self.assertEqual(pch.count('#define REX_FRAME_ARG(sp, k)'), 2)
        for r1 in (0x10000, 0x7EFFFFF0, 0x70001230):
            for add in (80, -8, 32000, -32768):
                self.assertEqual((r1 + add) & (1 << 64) - 1, (r1 + add) & 0xFFFFFFFF, 'the 32-bit sum')
        for text, want, why in ((made.replace('\tBANJO', 'loc_82000040:\n\tBANJO'), plain, 'another way comes in'),
                                (made + '\tl_r1.s64 = l_r1.s64 + 16;\n', numbers % ('l_r1', 'l_r3.u64', 'r4.s64 = 64'), 'r1 moved behind it'),
                                (made + '\tl_r3.u64 = l_r3.u64 + 4;\n', numbers % ('l_r1', 'l_r3.u64', 'r4.s64 = 64'), 'the argument moved on'),
                                (made + CALL % ('', '82000300'), plain, 'a call in between'), ('', plain, 'nothing known')):
            old, new, _ = self.run_rule('i5369', text + site); self.assertEqual(sites(new)[-1:], [want], why)
        old, new, _ = self.run_rule('i5369', made + CALL % ('', '82000300')); self.assertEqual(new, old, 'no native')

    def test_5371_a_note_names_no_memory(self):
        clear = '\\n\\tand %0, %0, #0xfffffffffff7ffff'
        def note(k):
            return ('  __asm__("ldr %0, %1' + ''.join('\\n\\tstr %%w%d, [%%0], #4' % (2 + i) + clear for i in range(k)) + '\\n\\tstr %0, %1"\n                       : "=&r"(p), "+m"(c.trail)\n                       : '
                    + ', '.join('"r"(e%d)' % i for i in range(k)) + ');\n')
        fns = ''.join('extern "C" __attribute__((noinline)) void note%d(PPCContext& c%s) {\n  uint64_t p;\n%s}\n' % (k, ''.join(', unsigned e%d' % i for i in range(k)), note(k)) for k in range(1, 5))
        _, _, pch = self.run_rule('i5371', CALL % ('', '82000300'), pch=PCH + fns)
        self.assertEqual(pch.count('"+m"(c.trail)'), 0)
        self.assertEqual(pch.count('*const_cast<decltype(c.trail) volatile*>(&c.trail) = reinterpret_cast<decltype(c.trail)>(p);'), 4)
        odd = fns.replace('str %w2, [%0], #4', 'str %w3, [%0], #4', 1)
        self.assertEqual(self.run_rule('i5371', CALL % ('', '82000300'), pch=PCH + odd)[2].count('"+m"(c.trail)'), 1, 'another form stays')
        bin_ = os.environ.get('DEVKITPRO_WIN', 'C:/devkitPro') + '/devkitA64/bin/aarch64-none-elf-'
        tests = os.path.join(TOOLS, 'tests')
        if not os.path.isfile(bin_ + 'g++.exe') or not os.path.isfile(tests + '/a64_run.py'):
            self.skipTest('no devkitA64 or no tools/tests/a64_run.py')
        sys.path[:0] = [tests]
        import subprocess
        import a64_run
        seen = []
        for text in (fns, pch[len(PCH):]):
            src, out = self.tmp + '/n.cpp', self.tmp + '/n.elf'
            with open(src, 'w', newline='') as f:
                f.write('#include <cstdint>\nstruct PPCContext { uint64_t r[4]; uint32_t* trail; };\n' + text)
            for c in (['g++.exe', '-O3', '-mcpu=cortex-a57', '-w', '-c', src, '-o', out + '.o'], ['ld.exe', '-Ttext=0x10000000', '-e', '0', out + '.o', '-o', out]):
                r = subprocess.run([bin_ + c[0], *c[1:]], capture_output=True, text=True, errors='replace')
                self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            img = a64_run.Image(out, bin_ + 'objdump.exe')
            CTX, RING = 0x41000000, 0x50000000
            for k in range(1, 5):
                for at in (0, 4, 0x7FFF0, 0x7FFF4, 0x7FFFC):
                    mem = dict(img.mem)
                    mem.update((CTX + i, i + 1) for i in range(48))
                    mem.update((CTX + 32 + i, (RING + at) >> 8 * i & 255) for i in range(8))
                    before = dict(mem)
                    img.run('note%d' % k, mem, {0: CTX, **{1 + i: 0x01020304 * (i + 1) for i in range(k)}}, 0x60000000)
                    changed = {a: v for a, v in mem.items() if before.get(a) != v and not 0x5FFF0000 <= a <= 0x60000000}
                    end = int.from_bytes(bytes(mem[CTX + 32 + i] for i in range(8)), 'little')
                    self.assertEqual(end, RING + (at + 4 * k) % 0x80000)
                    for i in range(k):
                        self.assertEqual(int.from_bytes(bytes(mem[RING + (at + 4 * i) % 0x80000 + j] for j in range(4)), 'little'), 0x01020304 * (i + 1))
                    seen.append(changed)
        self.assertEqual(seen[:len(seen) // 2], seen[len(seen) // 2:], 'the same bytes changed')

    def on_the_switch(self, source, flags=()):
        """the source compiled for the Switch and linked by itself: (a64_run's image, its assembly by function)"""
        bin_ = os.environ.get('DEVKITPRO_WIN', 'C:/devkitPro') + '/devkitA64/bin/aarch64-none-elf-'
        tests = os.path.join(TOOLS, 'tests')
        if not os.path.isfile(bin_ + 'g++.exe') or not os.path.isfile(tests + '/a64_run.py'):
            self.skipTest('no devkitA64 or no tools/tests/a64_run.py')
        sys.path[:0] = [tests]
        import subprocess
        import a64_run
        src, out = self.tmp + '/n.cpp', self.tmp + '/n.elf'
        with open(src, 'w', newline='') as f:
            f.write(source)
        for c in (['g++.exe', '-std=gnu++20', '-O3', '-mcpu=cortex-a57', '-w', *flags, '-c', src, '-o', out + '.o'], ['ld.exe', '-Ttext=0x10000000', '-e', '0', out + '.o', '-o', out]):
            r = subprocess.run([bin_ + c[0], *c[1:]], capture_output=True, text=True, errors='replace')
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        d = subprocess.run([bin_ + 'objdump.exe', '-d', '--no-show-raw-insn', out], capture_output=True, text=True, check=True).stdout

        class Calls(a64_run.Image):
            def step(self, pc, mn, o):
                if mn == 'bl':
                    self.X[30] = pc + 4
                    return int(o[0].split()[0], 16)
                if mn == 'ret':
                    return self.X[30] or None
                if mn == 'br':
                    return self.X[int(o[0][1:])]
                if mn in ('dmb', 'mrs'):
                    return pc + 4
                return super().step(pc, mn, o)
        img = Calls(out, bin_ + 'objdump.exe')
        nm = subprocess.run([bin_ + 'nm.exe', out], capture_output=True, text=True, check=True).stdout
        img.data = {m.group(2): int(m.group(1), 16) for m in re.finditer(r'(?m)^([0-9a-f]+) \w (\S+)$', nm)}
        return img, {m.group(1): m.group(2) for m in re.finditer(r'<(\w+)>:\n(.*?)(?:\n\n|\Z)', d, re.S)}

    LOOP = """#include <cstdint>
#define __SWITCH__ 1
#ifndef REX_LOOP_BARRIER
#if defined(REX_LOOP_BARRIER_FULL)
#define REX_LOOP_BARRIER() __asm__ __volatile__("" ::: "memory")
#else  // the guest window only (marathon-nx): ctx and the host stack keep their registers
#define REX_LOOP_BARRIER() __asm__ __volatile__("" : "+m"(*(uint8_t (*)[0x100000000ull])base))
#endif
#endif
"""

    def test_5372_the_loop_barrier_is_a_fence(self):
        if not self.has('i5372'):
            return
        _, _, pch = self.run_rule('i5372', CALL % ('', '82000300'), pch=self.LOOP)
        self.assertEqual(pch.count('__atomic_signal_fence(__ATOMIC_SEQ_CST)'), 1)
        self.assertEqual(pch.count('"+m"'), 1, "the PC's form stays")
        body = """union Reg { uint64_t u64; uint32_t u32; };
struct Ctx { Reg r3, r4; };
extern "C" void wait(Ctx& ctx, uint8_t* __restrict base) { Reg l = ctx.r3; loc_1:; BARRIER; Reg v; v.u64 = *(uint32_t*)(base + l.u32); if (v.u32 == 0) goto loc_1; ctx.r4 = v; }
extern "C" void post(Ctx& ctx, uint8_t* __restrict base) { Reg l = ctx.r3, n; n.u64 = 0; loc_1:; BARRIER; *(uint32_t*)(base + l.u32) = n.u32; ++n.u64; if (n.u32 < 1000) goto loc_1; }
"""
        def in_loop(asm, what):
            L = [(int(m.group(1), 16), m.group(2)) for m in re.finditer(r'^\s*([0-9a-f]+):\t(.*)$', asm, re.M)]
            for a, i in L:
                m = re.match(r'(?:b\.\w+|b|cbn?z|tbn?z)\s.*?\b([0-9a-f]{8}) <', i)
                if m and int(m.group(1), 16) <= a and any(int(m.group(1), 16) <= b <= a and j.startswith(what) and '[' in j for b, j in L):
                    return True
            return False
        for barrier, stays in (('REX_LOOP_BARRIER()', True), ('(void)0', False)):
            _, asm = self.on_the_switch(pch + body.replace('BARRIER', barrier))
            self.assertEqual((in_loop(asm['wait'], 'ldr'), in_loop(asm['post'], 'str')), (stays, stays), barrier + str(asm))

    def test_5375_to_5379_forget(self):
        """each rule puts the empty asm where it says and nothing else; the macro is nothing on the PC and no instruction on the Switch"""
        F, native = 'REX_FORGET();', '\t{ ctx.r3 = l_r3; if (!::banjo::hand::n_%s::Native(ctx, base, s)) { REX_DECLINED(f_sub_%s, base, s); if (s.Stopped()) return; } else if (s.Stopped()) return;%%s l_r3 = ctx.r3; }\n' % (M, M)
        loop = 'loc_82000010:\n%s\tr11.u64 = r11.u64 + 1;\n%sloc_82000020:\n%s\tif (cr6.eq) goto loc_82000010;\n\tif (cr6.lt) goto loc_82000030;\nloc_82000030:\n%s\tl_r3.u64 = r11.u64;\n'
        call = CALL.replace('sub_%s(ctx, base); ', 'sub_%s(ctx, base); {F}') % ('', '82000300')
        rare = '\tif (cr6.eq) [[unlikely]] { %sl_r3.u64 = 1; }\n'
        body = loop + call.replace('%', '%%') + rare + native
        barrier = '\tREX_LOOP_BARRIER();\n'
        def text(first='', call_='', second='', third='', arm='', behind='', b=''):
            return body.replace('{F}', call_) % (b + first, '', second, third, arm, behind)
        line = '\t' + F + '\n'
        for rule, want in (('i5375', text(first=line)), ('i5376', text(call_=F + ' ')), ('i5377', text(first=line, second=line, third=line)), ('i5378', text(arm=F + ' ')), ('i5379', text(behind=' ' + F))):
            if not self.has(rule):
                continue
            old, new, pch = self.run_rule(rule, text(), pch=self.LOOP)
            self.assertEqual(new, old.replace(text(), want), rule)
            self.assertEqual(pch.count('#define REX_FORGET()'), 2)
        for rule, want in (('i5375', text(b=barrier)), ('i5377', text(second=line, third=line, b=barrier))):
            if not self.has(rule):
                continue
            old, new, _ = self.run_rule(rule, text(b=barrier), pch=self.LOOP)
            self.assertEqual(new, old.replace(text(b=barrier), want), 'a loop with a barrier has it already')
        old, new, _ = self.run_rule('i5375', text())
        self.assertEqual(new, old, 'a header without the barrier is left alone')
        fn = """extern "C" uint64_t f(uint64_t a, uint8_t* base) { %s*(uint32_t*)(base + (uint32_t)a) = 5; %sreturn a * 3; }
"""
        codes = [self.on_the_switch(pch + fn % x)[1]['f'] for x in (('', ''), ('REX_FORGET(); ', 'REX_FORGET(); '))]
        self.assertEqual(codes[0], codes[1], 'no instruction')

    def test_5396_card_pages(self):
        """the stub's machine code against CardPages': the same cards, the barrier's groups at least, every register but x16 and x30 as before"""
        if not self.has('i5396'):
            return
        import random

        def text(p):
            with open(p, encoding='utf-8') as f:
                return f.read()
        repo = os.path.dirname(TOOLS)
        for r in (repo, os.environ.get('RENUT_REPO', '')):
            if os.path.isfile(r + '/sdk/src/core/quiet_calls_switch.cpp') and 'rex_card_pages' not in text(r + '/app/src/cpu/banjo_hot_common.h'):
                break
        else:
            self.skipTest('no tree without the rule beside this file')
        head = text(r + '/app/src/cpu/banjo_hot_common.h')
        quiet = text(r + '/sdk/src/core/quiet_calls_switch.cpp')
        self.run_rule('i5396', CALL % ('', '82000300'), files={'/app/src/cpu/banjo_hot_common.h': head})
        new = step_text(self, '/app/src/cpu/banjo_hot_common.h')
        self.assertNotEqual(new, head)
        code = {}
        for k, t in (('old', head), ('new', new)):
            cut = t[t.index('#if !defined(BLUR_CARD_RUN_ALL_PAGES)'):]
            cut = cut[:cut.index('#else\n[[gnu::always_inline]] inline void Card(')] + '#endif\n'
            code[k] = self.on_the_switch('#include <cstdint>\n#define __SWITCH__ 1\n#define REX_QUIET_CARDS 1\n#define REX_CARD_BIT_TEST 1\n#define REX_CARD_STRAIGHT 1\n#define REX_PLATFORM_SWITCH 1\n'
                                         'extern "C" { unsigned char* rex_quiet_base = (unsigned char*)0x100000000ull; unsigned char rex_card_groups[0x4000]; }\nnamespace rex::memory { using ::rex_card_groups; }\n'
                                         'namespace banjo { namespace hot {\n' + cut + '} }\n' + re.sub(r'(?m)^#include <rex[^\n]*\n', '', quiet).replace('extern "C" [[gnu::visibility("hidden")]] unsigned char* rex_quiet_base;', '').replace('unsigned char* rex_quiet_base = nullptr;', '')
                                         + '\nextern "C" __attribute__((noinline)) void mark(uint8_t* base, unsigned a, unsigned n) { banjo::hot::Card(base, a, n); }\n')
        BASE, rng = 0x100000000, random.Random(5396)
        for _ in range(60):
            n = rng.choice((1, 4, 100, 4096, 4097, 9000, 70000, 600000)); a = rng.choice((0x40001000, 0x9FFFF000, 0x82B0F000, 0xFFFFF000 - 0x1000 * rng.randrange(3))) + rng.randrange(4096)
            first, last = a >> 12, min((a + n - 1) >> 12, 0xFFFFF); cards = {BASE + q: rng.choice((0, 0, 1, 255)) for q in range(max(first - 2, 0), min(last + 3, 0x100000))}
            got = {}
            for k in code:
                img, _ = code[k]; g = img.data['rex_card_groups']; mem = {**img.mem, **cards, **{g + i: 7 for i in range(0x4000)}}
                X, V = img.run('mark', mem, {0: BASE, 1: a, 2: n, 27: 0x41000000}, 0x60000000, limit=20000)
                got[k] = ({q: mem[q] for q in cards}, {i for i in range(0x4000) if mem[g + i] == 0}, X[18:30])
            want = {q: 0 if first <= q - BASE <= last else v for q, v in cards.items()}
            self.assertEqual(got['old'][0], want); self.assertEqual(got['new'][0], want)
            self.assertLessEqual({q - BASE >> 6 for q, v in cards.items() if v and first <= q - BASE <= last}, got['new'][1])
            self.assertLessEqual(got['old'][1], got['new'][1]); self.assertLessEqual(got['new'][1], set(range(first >> 6, (last >> 6) + 1)))
        asm = code['new'][1]['mark']
        self.assertRegex(asm, r'bl\s+\w+ <rex_card_pages_x\d+>')

    def test_5397_the_clock(self):
        if not self.has('i5397'):
            return
        pch = PCH + '#define REX_QUERY_TIMEBASE() rex::chrono::ReadGuestClock()  // inline\n'
        out = self.run_rule('i5397', CALL % ('', '82000300'), pch=pch)[2]
        self.assertEqual((out.count('#define REX_QUERY_TIMEBASE() RexGuestTicks()\n'), out.count('#define REX_QUERY_TIMEBASE() rex::chrono::ReadGuestClock()')), (1, 1))
        top = """#include <cstdint>
#include <atomic>
#define __SWITCH__ 1
namespace rex::chrono { struct Clock { static uint64_t QueryGuestTickCount(); }; struct Line { uint64_t a; }; extern std::atomic<const Line*> g_guest_clock_line; extern int g_ok;
inline bool GuestClockAt(const Line& l, uint64_t now, uint64_t& out) { out = l.a + (now & 0); return g_ok; }
__attribute__((noinline)) uint64_t Clock::QueryGuestTickCount() { __asm__ volatile("" : : : "x1", "x9", "x17", "x18", "v0", "v31"); return 0x1122334455667788; }
Line line{77}; std::atomic<const Line*> g_guest_clock_line{&line}; __attribute__((section(".data"))) int g_ok = 0; }
"""
        cut = out[out.index('#if defined(__SWITCH__) && defined(__aarch64__) && !defined(RENUT_CLOCK_CALL)'):].replace('mrs %0, cntpct_el0', 'mov %0, #5')
        img, asm = self.on_the_switch(top + cut + 'extern "C" uint64_t ask() { return REX_QUERY_TIMEBASE(); }\n')
        mem = {}
        old = {1: 0x101, 2: 0x202, 9: 0x909, 17: 0x1717, 18: 0x1818, 27: 0x2727}
        X, V = img.run('rex_guest_ticks_kept', mem, dict(old), 0x60000000)
        self.assertEqual(X[0], 0x1122334455667788)
        self.assertEqual({r: X[r] for r in old}, old)
        self.assertEqual(V, [0x5A5A << 64 | i for i in range(32)])
        self.assertEqual(img.run('ask', {}, {}, 0x60000000)[0][0], 0x1122334455667788)

    CARDS = r"""#define REX_CARD_ASM1(ea) __asm__(".subsection 1\n8:\tadr x17, 9f\n\tb RexQuietCardMark_%w1\n\t.previous\n\tlsr w16, %w1, #12\n\tldrb w16, [%x2, x16]\n\tcbnz w16, 8b\n9:" \
  : "+m"(*(unsigned char(*)[0x100000])base) : "r"((ea)), "r"(base), "m"(*(const unsigned char(*)[])base) : "x16", "x17")
#define REX_CARD(ea) ({ REX_CARD_ASM1(ea); (void)0; })
#define REX_CARDS2(a, b) 0
#define REX_CARDS3(a, b, c) 0
#define REX_CARDS4(a, b, c, d) 0
#if defined(REX_CARD_ASM1) && !defined(REX_CARD_ASM2)
#define REX_CARD_ASM2(a, b) __asm__(".subsection 1\n8:\tadr x17, 7f\n\tb RexQuietCardMark_%w1\n7:\tadr x17, 9f\n\tb RexQuietCardMark_%w2\n\t.previous\n\tlsr w16, %w1, #12\n\tlsr w17, %w2, #12\n\tldrb w16, [%x3, x16]\n\tldrb w17, [%x3, x17]\n\torr w16, w16, w17\n\tcbnz w16, 8b\n9:" \
  : "+m"(*(unsigned char(*)[0x100000])base) : "r"((a)), "r"((b)), "r"(base), "m"(*(const unsigned char(*)[])base) : "x16", "x17")
#undef REX_CARDS2
#undef REX_CARDS3
#undef REX_CARDS4
#define REX_CARDS2(a, b) REX_CARD_ASM2(a, b)
#define REX_CARDS3(a, b, c) do { REX_CARD_ASM2(a, b); REX_CARD(c); } while (0)
#define REX_CARDS4(a, b, c, d) do { REX_CARD_ASM2(a, b); REX_CARD_ASM2(c, d); } while (0)
#endif
"""

    def test_5399_three_and_four_cards_by_one_look(self):
        """the macros' machine code, run: every way the cards can lie (set, clear, the same page): a set card has the group marked, nothing else changes, no register but the two scratch ones"""
        if not self.has('i5399'):
            return
        out = self.run_rule('i5399', CALL % ('', '82000300'), pch=PCH + self.CARDS)[2]
        self.assertEqual([out.count('#define REX_CARDS%d(' % k) for k in (2, 3, 4)], [2, 2, 2])
        self.assertIn('#define REX_CARDS4(a, b, c, d) REX_CARD_ASM4(a, b, c, d)\n', out)
        self.assertEqual(self.run_rule('i5399', CALL % ('', '82000300'), pch=PCH)[2].count('REX_CARD_ASM'), 0, 'a tree without 842i is left alone')
        top = '#include <cstdint>\ntypedef uint32_t u32;\n' + ''.join('__asm__(".text\\n.globl RexQuietCardMark_w%d\\nRexQuietCardMark_w%d:\\n\\tmov x16, #0x100000000\\n\\tadd x16, x16, x%d, lsr #12\\n\\tstrb wzr, [x16]\\n\\tbr x17\\n");\n' % (i, i, i)
                                                                      for i in range(16))
        fns = ''.join('extern "C" __attribute__((noinline)) unsigned g%d(uint8_t* base, unsigned a, unsigned b, unsigned c, unsigned d) { REX_CARDS%d(%s); return a ^ b ^ c ^ d; }\n' % (k, k, ', '.join('abcd'[:k])) for k in (3, 4))
        img, asm = self.on_the_switch(top + out[len(PCH):] + fns)
        self.assertEqual([len(re.findall(r'\tcbn?z', asm['g%d' % k])) for k in (3, 4)], [1, 1], 'one branch')
        BASE, P = 0x100000000, (0x40001010, 0x40002020, 0x9FFFF000, 0xFFFFFFF0)
        import itertools
        for k in (3, 4):
            for same in (False, True):
                a = [P[0] if same and i == k - 1 else P[i] for i in range(4)]
                for bits in itertools.product((0, 1), repeat=k):
                    mem = {**img.mem, **{BASE + (p >> 12) + j: 5 for p in P for j in (-1, 1) if (p >> 12) + j < 0x100000}}
                    mem.update({BASE + (p >> 12): 0 for p in P}); mem.update({BASE + (P[i] >> 12): b for i, b in enumerate(bits) if not (same and i == k - 1)})
                    before = dict(mem)
                    X, V = img.run('g%d' % k, mem, {0: BASE, **{1 + i: x for i, x in enumerate(a)}}, 0x60000000)
                    group = {BASE + (x >> 12) for x in a[:k]}; hit = any(before[q] for q in group)
                    self.assertEqual({q: v for q, v in mem.items() if before.get(q) != v}, {q: 0 for q in group if before[q]} if hit else {})
                    self.assertEqual(X[0], a[0] ^ a[1] ^ a[2] ^ a[3], "the four addresses behind the look")

    HELD = ('\tr31.u64 = l_r1.u64 + 96;\n\tr28.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 0);\nloc_82000040:\n\ts.Hit(1);\n\tREX_LOOP_BARRIER();\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 88);\n'
            '\tr10.u64 = REX_LOAD_D_U32(REX_RQ(r28), 8);\n\tcr6.compare<uint32_t>(r11.u32, r10.u32, xer);\n\tif (__builtin_expect_with_probability(!cr6.eq, 1, 0.980)) goto loc_82000060;\n\ts.Hit(2);\n%s\tr9.s64 = 1;\nloc_82000060:\n\ts.Hit(3);\n%s'
            '\tcr6.compare<uint32_t>(r28.u32, r26.u32, xer);\n\tif (!cr6.eq) goto loc_82000040;\n\ts.Hit(4);\n')

    def test_5804_a_word_held_over_a_loop(self):
        if not self.has('i5804'):
            return
        step = '\tr28.u64 = REX_LOAD_I_U32(REX_RQ(r28));\n'; far = '\tBANJO_HOT_STORE_D_U32(REX_RQ(r28), 12, r26.u32);\n'; own = '\tBANJO_HOT_STORE_D_U32(REX_RQ(r31), %d, r26.u32);\n'
        get = 'rex_held0_ = REX_LOAD_D_U32(REX_RQ(r31), 88);'
        new = self.run_rule('i5804', self.HELD % (far, step))[1]
        self.assertEqual(new.count(get), 2, 'in front of the loop and behind the store')
        self.assertIn('\t%s\nloc_82000040:' % get, new); self.assertIn('{ BANJO_HOT_STORE_D_U32(REX_RQ(r28), 12, r26.u32); %s }' % get, new); self.assertIn('\tr11.u64 = rex_held0_;\n', new)
        self.assertEqual(self.run_rule('i5804', self.HELD % (own % 92, step))[1].count(get), 1, 'a store beside the word')
        self.assertEqual(self.run_rule('i5804', self.HELD % (own % 86, step))[1].count(get), 2, 'a store that touches it')
        call = '\t{ ctx.r3 = l_r3; REX_CARD_FLUSH(); sub_82000300(ctx, base); l_r3 = ctx.r3; }\n'
        self.assertEqual(self.run_rule('i5804', self.HELD % (call, step))[1].count(get), 2, 'a call')
        for body, why in ((self.HELD % (far, ''), 'no step: it could wait for another thread'), (self.HELD % (far, step + '\tr31.u64 = r31.u64 + 4;\n'), 'the address moves'),
                          (self.HELD % (far, step + call), 'a call on every turn'), (self.HELD.replace('r31.u64 = l_r1.u64 + 96', 'r31.u64 = l_r3.u64').replace('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 88);\n', '')
                          .replace('\ts.Hit(3);\n', '\ts.Hit(3);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 88);\n').replace('0.980)) goto', '0.980)) goto') % (far, step), 'no frame, and not read on the first turn whatever happens')):
            old, new, _ = self.run_rule('i5804', body)
            self.assertEqual(old, new, why)
        self.assertNotEqual(*self.run_rule('i5804', self.HELD.replace('r31.u64 = l_r1.u64 + 96', 'r31.u64 = l_r3.u64') % (far, step))[:2], 'no frame, but the first turn reads it first')
        # a loop that can wait for another thread or the GPU stays as it is
        wait = '\tr28.s64 = 1000;\nloc_82000040:\n\ts.Hit(1);\n\tREX_LOOP_BARRIER();\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 88);\n\tcr6.compare<uint32_t>(r11.u32, 0, xer);\n%s\ts.Hit(4);\n'
        plain = '\tif (cr6.eq) goto loc_82000040;\n'; count = '\tif (!cr6.eq) goto loc_82000060;\n\ts.Hit(2);\n\tr28.s64 = r28.s64 + -1;\n\tcr6.compare<int32_t>(r28.s32, 0, xer);\n\tif (!cr6.eq) goto loc_82000040;\nloc_82000060:\n'
        for body, why in ((wait % plain, 'it waits for the word'), (wait % count, 'it waits for the word and counts its turns'),
                          (self.HELD % (far + '\tr28.u64 = r26.u64;\n', step), 'the word decides whether the loop is left'),
                          (self.HELD.replace('\tcr6.compare<uint32_t>(r28.u32, r26.u32, xer);', '\tcr6.compare<uint32_t>(r28.u32, r11.u32, xer);') % (far, step), 'the loop is left by the word'),
                          (self.HELD % (far, step + '\tREX_GUEST_EIEIO();\n'), 'eieio'),
                          (self.HELD % (far, step + '\tr27.u64 = REX_LOADV_D_U32(r28.u32, 24);\n'), 'a word another thread writes is read in the loop'),
                          (self.HELD % (far, step + '\treserved.u32 = *(uint32_t*)REX_RAW_ADDR(r28.u32);\n'), 'lwarx')):
            old, new, _ = self.run_rule('i5804', body)
            self.assertEqual(old, new, why)

    def test_5805_the_stack_pointer_kept(self):
        if not self.has('i5805'):
            return
        back = 'l_r1 = ctx.r1;'; frame = '\tl_r1.u64 = l_r1.u64 - 96;\n'; call = CALL % ('', '82000300')
        def left(body): return self.run_rule('i5805', body)[1].count(back) - 1    # the copy's own first load stays
        self.assertEqual(left(frame + call), 1, 'a call by name is loaded back only where the tree has no proof: it stays')
        self.assertEqual(left(frame + call.replace(' sub_8', ' __imp__sub_8')), 1, 'the same by the name of its body')
        call = POINTER % (A, 0)
        self.assertEqual(left(frame + call), 0, 'a call by a pointer')
        self.assertEqual(left(frame + CALL % ('', '82000300') + call), 1, 'the first stays, the second goes')
        self.assertEqual(left(frame + (CALL % ('', '82000300')).replace(' l_r1 = ctx.r1;', '') + call), 0, 'a call with the proof (no reload) changes nothing')
        self.assertEqual(left(frame + call.replace(' ctx.r1 = l_r1;', '')), 1, 'the frame was never told: the load brings the old value')
        self.assertEqual(left(call + '\tctx.r1.u64 = l_r3.u64;\n\tl_r1 = ctx.r1;\n'), 1, 'another stack')
        self.assertEqual(left('\tcr6.compare<uint32_t>(l_r3.u32, 0, xer);\n\tif (cr6.eq) goto loc_82000040;\n' + frame + 'loc_82000040:\n' + call.replace(' ctx.r1 = l_r1;', '')), 1, 'known on one of two ways only')
        many = ''.join('\tPPCRegister r%d{};\n\tr%d.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), %d);\n' % (r, r, 4 * r) for r in range(20, 28)); use = ''.join('\tBANJO_HOT_STORE_D_U32(REX_RQ(l_r3), %d, r%d.u32);\n' % (4 * r, r) for r in range(20, 28))
        self.assertEqual(left(frame + many + call + use), 1, 'eight values live over the call: no register to spare')
        self.assertEqual(left(frame + many + use + call), 0, 'the same values, none of them over the call')

    def test_541e_a_jump_back_to_a_shared_return_is_no_loop(self):
        if not self.has('i541e', 'p'):
            return
        B = '82000300'; other = HEAD.replace(A, B); zero = 'loc_82000308:\n\ts.Hit(1);\n\tl_r3.s64 = 0;\n\t{ ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }\n'
        ask = '\tcr6.compare<uint32_t>(l_r3.u32, 0, xer);\n\tif (!cr6.eq) goto loc_82000310;\n'
        small = other + ask + zero + ('loc_82000310:\n\ts.Hit(2);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 8);\n\tcr6.compare<uint32_t>(r11.u32, 0, xer);\n\tif (cr6.eq) goto loc_82000308;\n\ts.Hit(3);\n'
                                      '\tl_r3.u64 = r11.u64;\n') + '\t{ ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }\n}\n' + (
            'inline void Entry(PPCContext& REX_CTX_NAME, uint8_t* base) {\n  ::banjo::hot::Fast s;\n  f_sub_%s(ctx, base, s);\n}\n}\n' % B)
        turns = small.replace('if (cr6.eq) goto loc_82000308;', 'if (!cr6.eq) goto loc_82000310;')    # the same jump back, but into the code that leads to it
        body = CALL % ('', B)
        def run(rule, callee): return self.run_rule(rule, body, files={'/app/generated/hot/n_%s.h' % B: callee})[:2]
        old, new = run('i541e', small)
        self.assertIn('sub_%s(ctx, base);' % B, old); self.assertNotIn(' sub_%s(ctx, base);' % B, new); self.assertIn(' f_sub_%s(ctx, base, s, ' % B, new)
        self.assertIn('ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); f_sub_', new, 'the stores in front of the call stay')
        self.assertIn('\tif (cr6.eq) goto loc_82000308;\n', new); self.assertIn('\tl_r3.s64 = 0;\n\t{ ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }\n', new, 'its own way out, with its write-back')
        self.assertEqual(*run('i541c', small), 'by the order of the text alone it was a loop')
        self.assertEqual(*run('i541e', turns), 'a true loop stays a call')

    def test_541e_no_ring_of_inlined_members(self):
        if not self.has('i541e', 'p'):
            return
        # the copy has the member M, and in it a real call of B; B's copy has M as a member, too: with B built in, M would call B and B would call M (Table Tennis's 821851A8 and 8227D7C8: GCC refuses that)
        B = '82000300'; other = HEAD.replace(A, B); inner = '\tl_r3.u64 = l_r3.u64 + 8;\n'
        member = lambda x: 'template <class S>\n' + SIG % (M, ', PPCRegister& l_r1, PPCRegister& l_r3') + '\tPPCRegister r11{};\n' + x + '\treturn;\n}\n'
        use = '\t{ f_sub_%s(ctx, base, s, l_r1, l_r3); if (s.Stopped()) return; }\n' % M
        tail = '\t{ ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }\n}\ninline void Entry(PPCContext& REX_CTX_NAME, uint8_t* base) {\n  ::banjo::hot::Fast s;\n  f_sub_%s(ctx, base, s);\n}\n}\n' % B
        def run(in_m, in_b, body):
            put = lambda h, x: h.replace('template <class S>\n', member(x) + 'template <class S>\n', 1)
            head = globals()['HEAD']
            globals()['HEAD'] = put(head, in_m)
            try: return self.run_rule('i541e', body, files={'/app/generated/hot/n_%s.h' % B: put(other, in_b) + use + tail})[:2]
            finally: globals()['HEAD'] = head
        call = CALL % ('', B); built = ' f_sub_%s(ctx, base, s, ' % B
        old, new = run(call, call, use)
        self.assertEqual(new, old, 'M calls B and B calls M')
        old, new = run(inner, inner, use + call)
        self.assertIn(built, new, 'the same members, and nothing comes back')
        self.assertEqual(new.count('void f_sub_%s(' % M), 1, 'one text of the member both have')

    WALK = ('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\nloc_82000040:\n\ts.Hit(1);\n\tREX_LOOP_BARRIER();\n%s\tr11.u64 = REX_VALUE_LOAD(REX_LOAD_U32(%s.u32));\n\tcr6.compare<uint32_t>(r11.u32, r31.u32, xer);\n'
            '\tif (!cr6.eq) goto loc_82000040;\n\ts.Hit(2);\n%s')

    def test_5800_a_walk_nobody_reads(self):
        if not self.has('i5800'):
            return
        old, new, _ = self.run_rule('i5800', self.WALK % ('', 'r11', ''))
        self.assertNotIn('REX_LOAD_U32(r11.u32)', new); self.assertNotIn('goto', new); self.assertIn('\ts.Hit(2);\n', new)
        old, new, _ = self.run_rule('i5800', self.WALK % ('', 'r11', '\tl_r3.u64 = r11.u64;\n'))
        self.assertIn('\tr11.u64 = r31.u32;\n\ts.Hit(2);\n\tl_r3.u64 = r11.u64;\n', new, 'the pointer is the end of the list')
        old, new, _ = self.run_rule('i5800', self.WALK % ('\tr12.s64 = r12.s64 + 1;\n', 'r11', ''))
        self.assertNotIn('goto', new, 'a count nobody reads')
        for work, at, behind, why in (('', 'r31', '', 'the same word at every turn: a wait for another thread'), ('\tr12.s64 = r12.s64 + 1;\n', 'r11', '\tl_r3.u64 = r12.u64;\n', 'the count is read'),
                                      ('', 'r11', '\tif (cr6.lt) goto loc_82000050;\n\tl_r3.s64 = 1;\nloc_82000050:\n\ts.Hit(3);\n', 'the condition is read'),
                                      ('\tBANJO_HOT_STORE_D_U32(REX_RQ(r11), 8, r12.u32);\n', 'r11', '', 'a store'), (CALL % ('', '82000300'), 'r11', '', 'a call'),
                                      ('\tr12.u64 = REX_LOADV_D_U32(r11.u32, 8);\n', 'r11', '', 'a load another thread answers'), ('\tl_r3.u64 = REX_LOAD_D_U32(REX_RQ(r11), 8);\n', 'r11', '', 'the last object\'s word is the result')):
            old, new, _ = self.run_rule('i5800', self.WALK % (work, at, behind))
            self.assertEqual(old, new, why)

    def test_5801_a_loop_that_halves(self):
        if not self.has('i5801'):
            return
        def loop(shift, k, read, step=1):
            return ('loc_82000040:\n\ts.Hit(1);\n\tr11.%s;\n\tr12.s64 = r12.s64 + %d;\n\tcr6.compare<int32_t>(r11.%s, %d, xer);\n\tif (!cr6.eq) goto loc_82000040;\n\ts.Hit(2);\n\tl_r3.u64 = r11.u64 + r12.u64;\n' % (shift, step, read, k))
        U = 'u64 = (r11.u32 >> 1)'; S = 's64 = r11.s32 >> 1'
        clz = lambda x: 32 - x.bit_length()
        for body, k, xs in ((loop(U, 0, 's32'), 0, [0, 1, 2, 3, 4, 7, 8, 255, 256, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]), (loop(U, 0, 's32', 3), 0, [0, 1, 5, 0xFFFFFFFF]), (loop(S, 1, 's32'), 1, [2, 3, 4, 5, 1023, 1024, 0x7FFFFFFF])):
            old, new, _ = self.run_rule('i5801', body)
            self.assertNotIn('goto', new)
            m = re.search(r'\tr12\.u64 = r12\.u64 \+ uint64_t(\(.*\)(?: \* \d+u)?);\n\tr11\.u64 = (\d)u;\n\tcr6\.compare<int32_t>\(r11\.s32, %d, xer\);\n\ts\.Hit\(2\);' % k, new); self.assertTrue(m, new)
            step = int(re.search(r'r12\.s64 \+ (\d+);', body)[1])
            for x in xs:
                y, n = x, 0
                while True:
                    y >>= 1; n += step
                    if y == k: break
                    self.assertLess(n, 200)
                self.assertEqual((eval(m[1].replace('__builtin_clz', 'clz').replace('r11.u32', str(x)).replace('1u', '1').replace('%du' % step, str(step))), int(m[2])), (n, y), x)
        for body, why in ((loop(S, 0, 's32'), 'a negative number never gets there'), (loop(U, 0, 's32').replace('\ts.Hit(1);\n', '\ts.Hit(1);\n\tBANJO_HOT_STORE_D_U32(REX_RQ(r31), 8, r12.u32);\n'), 'a store'),
                          (loop(U, 2, 's32'), 'another way out'), (loop(U, 0, 's32').replace('r12', 'r11'), 'the count is the number')):
            old, new, _ = self.run_rule('i5801', body)
            self.assertEqual(old, new, why)

    def test_5803_the_code_of_the_next_calls(self):
        if not self.has('i5803b'):
            return
        work = ''.join('\tr%d.u64 = REX_LOAD_D_U32(REX_RQ(r31), %d);\n' % (11 + k % 2, 4 * k) for k in range(12)); top = '\tREX_FUNC_PROLOGUE();\n'
        old, new, pch = self.run_rule('i5803b', top + work + CALL % ('', '82000300') + CALL % ('', '82000400'))
        self.assertIn(top + '\tREX_PF_CODE(sub_82000300); REX_PF_CODE(sub_82000400);', new)
        self.assertEqual(re.sub(r'\tREX_PF_CODE[^\n]*\n', '', new), old, 'nothing else')
        self.assertIn('#define REX_PF_CODE(f) ((void)0)', pch); self.assertTrue(pch.startswith(PCH.rstrip('\n')))
        maybe = '\tcr6.compare<int32_t>(r11.s32, 0, xer);\n\tif (cr6.eq) goto loc_82000040;\n' + CALL % ('', '82000300') + 'loc_82000040:\n\ts.Hit(1);\n'
        for body, why in ((top + CALL % ('', '82000300'), 'nothing in front of it'), (top + work + maybe, 'one run in two'), (work + CALL % ('', '82000300'), 'no place for it'), (top + work + CALL % ('', A), 'itself'),
                          (top + work + 'loc_82000040:\n\ts.Hit(1);\n' + CALL % ('', '82000300') + '\tcr6.compare<int32_t>(r12.s32, 0, xer);\n\tif (!cr6.eq) goto loc_82000040;\n', 'a loop')):
            old, new, _ = self.run_rule('i5803b', body)
            self.assertEqual(old, new, why)

    def test_5312_hand_overs_nobody_reads(self):
        F = '\nDEFINE_REX_FUNC(sub_%s) {\n\tREX_FUNC_PROLOGUE();\n%s\treturn;\n}\n'
        me = F % (A, '\tctx.r9.s64 = 1;\n\tsub_82000300(ctx, base);\n')
        no = me + F % ('82000300', '\tctx.r3.u64 = ctx.r4.u64;\n\tctx.r9.s64 = 5;\n')
        yes = me + F % ('82000300', '\tctx.r3.u64 = ctx.r9.u64;\n')
        loop = me + F % ('82000300', '\tREX_LOOP_LOCAL(PPCRegister, l_r9);\n\tREX_LOOP_IN(l_r9, ctx.r9);\n\tctx.r3.u64 = l_r9.u64;\n')
        body = CALL % (' ctx.r9 = l_r9;', '82000300')
        old, new, _ = self.run_rule('i5312', body, guest=no, localized='82000300\n')
        self.assertNotIn('ctx.r9 = l_r9;', new)
        self.assertIn('ctx.r1 = l_r1;', new)
        for g in (yes, loop):
            old, new, _ = self.run_rule('i5312', body, guest=g, localized='82000300\n')
            self.assertIn('ctx.r9 = l_r9;', new, 'the callee reads it')
        old, new, _ = self.run_rule('i5312', body, guest=no)
        self.assertIn('ctx.r9 = l_r9;', new, 'not a localized function: a hook may stand there, and that may read every argument')


if __name__ == '__main__':
    unittest.main(verbosity=2)
