"""codegen_batch9_named_functions_test.py: the rules of tools/codegen_batch9.py on a program whose functions partly have names (a port's functions toml: banjo-nx names 4,700).

    python tools/tests/codegen_batch9_named_functions_test.py            (some seconds)

The proofs over the whole program looked for DEFINE_REX_FUNC(sub_<address>) only: what a function with a name reads on entry, or behind a call, was nobody's read, and i5312 stopped
with a KeyError at the first copy that calls one (it was taken back as a whole). Each case stands beside the same program without a name, which must give the same.
"""
import os
import re
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codegen_batch9_calls_test as calls  # noqa: E402

step, A, CALL = calls.step, calls.A, calls.CALL
F = '\nDEFINE_REX_FUNC(%s) {\n\tREX_FUNC_PROLOGUE();\n%s\treturn;\n}\n'
NAMED = 'audioMainPlay_1'
INIT = 'PPCFuncMapping PPCFuncMappings[] = {\n\t{ 0x82000000, sub_82000000 },\n\t{ 0x82000300, sub_82000300 },\n\t{ 0x82000500, %s },\n\t{ 0x82000800, __savegprlr_14 },\n};\n' % NAMED


class Named(calls.TestCalls):
    def program(self, text, named):
        return text.replace('NAMED', NAMED if named else 'sub_82000500')

    def rule(self, rule, body, guest, named, **kw):
        body = self.program(body, named)
        old, new, _ = self.run_rule(rule, body, guest=self.program(guest, named), files={'/app/generated/renut_init.cpp': INIT if named else INIT.replace(NAMED, 'sub_82000500')}, **kw)
        return old, new

    def test_the_text_by_address(self):
        os.makedirs(self.tmp + '/app/generated')
        with open(self.tmp + '/app/generated/renut_init.cpp', 'w') as f:
            f.write(INIT)
        names = step.function_names(self.tmp + '/app/generated')
        self.assertEqual(names, {NAMED: '82000500'})
        self.assertEqual(step.by_address('DEFINE_REX_FUNC(%s) {\n\t%s(ctx, base);\n\t__imp__%s(ctx, base); REX_R1_ASSUMED();\n' % ((NAMED,) * 3), names),
                         'DEFINE_REX_FUNC(sub_82000500) {\n\tsub_82000500(ctx, base);\n\t__imp__sub_82000500(ctx, base); REX_R1_ASSUMED();\n')
        same = 'DEFINE_REX_FUNC(sub_82000300) {\n\tx%s(ctx, base);\n\t__imp__KeTlsGetValue(ctx, base);\n\t__savegprlr_14(ctx, base);\n\t// %s\n\t(ctx, base);\n}\nDEFINE_REX_FUNC(' % (NAMED, NAMED)
        self.assertEqual(step.by_address(same, names), same)

    def test_the_files_stay(self):
        """a rule reads the plain file by address; the file, and the bytes, are as they were"""
        text = F % (NAMED, '\tsub_82000300(ctx, base);\r\n')
        os.makedirs(self.tmp + '/app/generated')
        for p, t in (('renut_init.cpp', INIT), ('renut_recomp.0.cpp', text)):
            with open(self.tmp + '/app/generated/' + p, 'w', newline='') as f:
                f.write(t)
        tree = step.Tree(self.tmp)
        p = tree.root + '/app/generated/renut_recomp.0.cpp'
        self.assertEqual(tree.open(p, newline='').read(), text.replace(NAMED, 'sub_82000500'))
        self.assertEqual(tree.open(p).read(), text.replace(NAMED, 'sub_82000500').replace('\r\n', '\n'))
        self.assertEqual(tree.read(p).decode(), text)
        self.assertEqual(tree.changed, {})

    def test_5312_a_named_caller_reads(self):
        me = F % ('sub_' + A, '\tctx.r9.s64 = 1;\n\tsub_82000300(ctx, base);\n') + F % ('sub_82000300', '\tctx.r3.u64 = ctx.r4.u64;\n')
        body = '\tl_r9.s64 = 1;\n\tif (s.Open()) { ctx.r9 = l_r9; ctx.r3 = l_r3; ctx.r1 = l_r1; return; }\n'
        for named in (False, True):
            reads = F % ('NAMED', '\tsub_%s(ctx, base);\n\tctx.r3.u64 = ctx.r9.u64;\n' % A)
            old, new = self.rule('i5312', body, me + reads, named, localized='%s\n' % A)
            self.assertIn('ctx.r9 = l_r9;', new, 'a caller reads it (named: %s)' % named)
            quiet = F % ('NAMED', '\tsub_%s(ctx, base);\n\tctx.r9.s64 = 0;\n\tctx.r3.u64 = ctx.r9.u64;\n' % A)
            old, new = self.rule('i5312', body, me + quiet, named, localized='%s\n' % A)
            self.assertNotIn('ctx.r9 = l_r9;', new, 'the rule still acts (named: %s)' % named)

    def test_5312_a_named_callee(self):
        guest = F % ('sub_' + A, '\tctx.r9.s64 = 1;\n\tNAMED(ctx, base);\n') + F % ('NAMED', '\tctx.r3.u64 = ctx.r9.u64;\n')
        body = (CALL % (' ctx.r9 = l_r9;', '82000300')).replace('sub_82000300', 'NAMED')
        for named in (False, True):
            old, new = self.rule('i5312', body, guest, named, localized='82000500\n')
            self.assertIn('ctx.r9 = l_r9;', new, 'the callee reads it (named: %s)' % named)

    def test_4103_a_named_function_takes_the_vector(self):
        """v9 is an argument of the function with the name only"""
        many = ''.join(F % ('sub_8300%04X' % (4 * i), '\t// blr \n') for i in range(1001))
        guest = many + F % ('sub_' + A, '\t// bl 0x82000500\n\tNAMED(ctx, base);\n\t// blr \n') + F % ('NAMED', '\t// vaddfp v1,v9,v9\n\tsimde_mm_store_ps(ctx.v1.f32, ctx.v9.f32);\n\t// blr \n')
        body = ('\tPPCVRegister l_v9 = ctx.v9;\n\tPPCVRegister l_v10 = ctx.v10;\n' + CALL % (' ctx.v9 = l_v9; ctx.v10 = l_v10;', '82000300')).replace('sub_82000300', 'NAMED')
        for named in (False, True):
            old, new = self.rule('i4103', body, guest, named, module='n')
            self.assertIn('ctx.v9 = l_v9;', new, 'the callee takes it (named: %s)' % named)
            self.assertNotIn('ctx.v10 = l_v10;', new, 'nobody takes it (named: %s)' % named)

    def test_5805_a_named_function_without_a_proof(self):
        body = '\tl_r1.u64 = l_r1.u64 - 96;\n' + (CALL % ('', '82000300')).replace('sub_82000300', 'NAMED')
        for named in (False, True):
            old, new = self.rule('i5805', body, '', named)
            self.assertEqual(new.count('l_r1 = ctx.r1;'), old.count('l_r1 = ctx.r1;'), 'the reload stands where nothing proves r1 kept (named: %s)' % named)

    def test_1225_the_answer_of_a_named_copy(self):
        """banjo-nx's work queue, sub_822F6988: a pointer is tested, a copy with a name is asked about it and answers in the same register; the test behind it is not answered by the first"""
        ask = '\t{ f_CALLEE(ctx, base, s, l_r3, l_r4, rex_card_run); if (s.Stopped()) return; }\n'
        body = ('loc_82000010:\n\ts.Hit(1);\n\tl_r3.u64 = REX_LOAD_U32(l_r4.u32);\n\tcr6.compare<uint32_t>(l_r3.u32, 0, xer);\n\tif (cr6.eq) goto loc_82000040;\n\ts.Hit(2);\nASK'
                '\tgoto loc_82000050;\nloc_82000040:\n\ts.Hit(3);\n\tl_r3.s64 = 1;\nloc_82000050:\n\ts.Hit(4);\n\tcr6.compare<int32_t>(l_r3.s32, 0, xer);\n\tif (cr6.eq) goto loc_82000010;\n\ts.Hit(5);\n')
        for callee in ('sub_82000500', 'NAMED'):
            old, new = self.rule('i1225', body.replace('ASK', ask.replace('CALLEE', callee)), '', callee == 'NAMED', module='rn')
            self.assertIn('goto loc_82000010;', new, 'the loop goes on (%s)' % callee)
        old, new = self.rule('i1225', body.replace('ASK', ''), '', True, module='rn')
        self.assertNotIn('goto loc_82000010;', new, 'without the call the test is answered')

    def test_the_whole_step_gives_the_names_back(self):
        """the files of a copy with names are those of the same copy with addresses, but for the names; one that no rule changes is not written"""
        body = CALL % (' ctx.r9 = l_r9;', '82000300') + '\t{ f_NAMED(ctx, base, s, l_r3, rex_card_run); if (s.Stopped()) return; }\n' + CALL.replace('sub_%s', '%s') % ('', 'NAMED')
        text = calls.HEAD + body + calls.TAIL % ''
        out = {}
        for named in (False, True):
            gen = self.tmp + '/app/generated'
            os.makedirs(gen + '/hot', exist_ok=True)
            quiet = '// nothing for a rule: o_%s\n' % self.program('NAMED', named)
            for p, t in (('renut_init.cpp', INIT if named else INIT.replace(NAMED, 'sub_82000500')), ('renut_pch.h', calls.PCH), ('hot/n_%s.h' % A, self.program(text, named)), ('hot/n_82000300.h', quiet)):
                with open(gen + '/' + p, 'w', newline='') as f:
                    f.write(t)
            changed, _ = step.run_all(self.tmp, [r for r in step.chosen() if r[1] not in ('w', 'ca', 'n')], 1, say=lambda *_: None)
            out[named] = {os.path.basename(k): v.decode() for k, v in changed.items()}
        self.assertNotIn('n_82000300.h', out[True])
        copy = out[True]['n_%s.h' % A]
        self.assertIn('f_%s(ctx, base, s' % NAMED, copy)
        self.assertNotIn('sub_82000500', copy)
        self.assertEqual({k: v.replace(NAMED, 'sub_82000500') for k, v in out[True].items()}, out[False])


def load_tests(loader, tests, pattern):  # (not the other file's own cases once more)
    return unittest.TestSuite(Named(n) for n in sorted(vars(Named)) if n.startswith('test_'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
