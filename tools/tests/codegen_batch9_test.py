"""Port 1291 (tools/codegen_batch9.py): the step that runs batch 9's codegen edits over the hot copies in several processes.

    python tools/tests/codegen_batch9_test.py            (about 20 s)

The driver, with small rules of its own on a small tree: the same text from one process and from several; a rule that reads every copy sees
the others' changes; a rule that fails, or whose processes make different texts of a shared file, is taken back as a whole and the next ones
go on; a rule that takes a loop from tools/reset_guard.py gives that copy back; a file outside app/generated is never written; a file that a
rule makes is written; a second run changes nothing; the switches.
The real rules: every one that order.txt names is there once and its file loads. Whether they are exact was tested on the generated code
itself (docs/game-code-ideas.md, batch 9): RENUT_B9_TREE=<folder with app/generated in front of the step> compares one process with
several on it (some minutes).
"""
import glob
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
TOOL = os.path.join(TOOLS, 'codegen_batch9.py')

HELPERS = """import glob, re
def rd(p): return open(p, encoding='utf-8', newline='').read()
def wr(p, s): open(p, 'w', encoding='utf-8', newline='').write(s)
def HOT(root): return sorted(glob.glob(root + '/app/generated/hot/n_*.h'))
PCH = lambda root: root + '/app/generated/renut_pch.h'
"""
A = HELPERS + """
def i1_plus(root):
    n = 0
    for p in HOT(root):
        s = rd(p); t = s.replace('a = 1;', 'a = 2;'); n += s != t
        if s != t: wr(p, t)
    print('i1_plus: %d places' % n)
def i2_fails(root):
    for p in HOT(root): wr(p, 'broken')
    wr(PCH(root), 'broken')
    if any('n_7' in p for p in HOT(root)): raise ValueError('here')
def i3_shared(root):
    wr(PCH(root), rd(PCH(root)) + '#define THREE 3\\n'); print('i3_shared: 1 places')
def i4_clash(root):
    for p in HOT(root): wr(p, rd(p) + 'four\\n')
    wr(PCH(root), rd(PCH(root)) + '// %s\\n' % HOT(root)[0].rsplit('/', 1)[1])
"""
B = HELPERS + """
def i5_all(root):
    n = sum(rd(p).count('a = 2;') for p in EVERY(root))
    for p in HOT(root): wr(p, rd(p) + 'all %d\\n' % n)
    print('i5_all: %d places' % len(HOT(root)))
def i6_outside(root):
    wr(root + '/app/src/own.h', 'changed'); print('i6_outside: 1 places')
def i7_new_file(root):
    wr(root + '/app/generated/made.h', '#define MADE 7\\n'); print('i7_new_file: 1 places')
"""
ORDER = '# a note\ni1 a\ni2 a\ni3 a\ni4 a\ni5 b all\ni6 b\ni7 b\n'


def md5s(folder):
    return {os.path.relpath(p, folder).replace(os.sep, '/'): hashlib.md5(open(p, 'rb').read()).hexdigest()
            for p in glob.glob(folder + '/**/*', recursive=True) if os.path.isfile(p)}


def run(gen, *args, **env):
    e = {k: v for k, v in os.environ.items() if not k.startswith('RENUT_CODEGEN_BATCH9')}
    e.update({k: str(v) for k, v in env.items()})
    r = subprocess.run([sys.executable, TOOL, '--gen', gen] + list(args), capture_output=True, text=True, env=e)
    return r.returncode, r.stdout + r.stderr


class TestDriver(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='b9_')
        self.rules = os.path.join(self.tmp, 'rules')
        os.makedirs(self.rules)
        for n, t in (('a.py', A), ('b.py', B), ('order.txt', ORDER)):
            open(os.path.join(self.rules, n), 'w', newline='\n').write(t)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def tree(self, name, nl='\n'):
        gen = os.path.join(self.tmp, name, 'app', 'generated')
        os.makedirs(gen + '/hot')
        os.makedirs(os.path.join(self.tmp, name, 'app', 'src'))
        open(os.path.join(self.tmp, name, 'app', 'src', 'own.h'), 'w').write('own')
        open(gen + '/renut_pch.h', 'w', newline='').write('#pragma once' + nl)
        for i in range(9):
            open(gen + '/hot/n_%d.h' % i, 'w', newline='').write('x' * (10 * i) + nl + ('a = 1;' if i % 2 else 'b = 1;') + nl)
        return gen

    def test_one_process_and_several(self):
        got = []
        for jobs in (1, 2, 5):
            gen = self.tree('t%d' % jobs)
            rc, out = run(gen, '--jobs', str(jobs), RENUT_CODEGEN_BATCH9_RULES=self.rules, RENUT_CODEGEN_BATCH9_OFF='i4')
            self.assertEqual(rc, 0, out)
            self.assertIn('TAKEN BACK: i2', out)
            self.assertIn('own.h: left as they are', out)
            got.append(md5s(os.path.dirname(gen)))
            self.assertEqual(open(gen + '/hot/n_1.h').read(), 'x' * 10 + '\na = 2;\nall 4\n')
            self.assertEqual(open(gen + '/made.h').read(), '#define MADE 7\n')
            self.assertEqual(open(gen + '/renut_pch.h').read().split('\n')[1:3], ['#define THREE 3', '// port 1291: tools/codegen_batch9.py has run'])
            self.assertEqual(open(os.path.dirname(gen) + '/src/own.h').read(), 'own')
        self.assertEqual(got[0], got[1])
        self.assertEqual(got[0], got[2])

    def test_different_texts_of_a_shared_file_are_taken_back(self):
        gen = self.tree('c')
        rc, out = run(gen, '--jobs', '3', '--only', 'i4,i3', RENUT_CODEGEN_BATCH9_RULES=self.rules)
        self.assertEqual(rc, 0, out)
        self.assertIn('different texts of renut_pch.h', out)
        self.assertNotIn('four', open(gen + '/hot/n_1.h').read())
        self.assertIn('#define THREE 3', open(gen + '/renut_pch.h').read())

    def test_second_run_and_switches(self):
        gen = self.tree('s', '\r\n')
        before = md5s(gen)
        rc, out = run(gen, RENUT_CODEGEN_BATCH9=0, RENUT_CODEGEN_BATCH9_RULES=self.rules)
        self.assertEqual((rc, md5s(gen)), (0, before), out)
        rc, out = run(gen, '--jobs', '2', RENUT_CODEGEN_BATCH9='i1', RENUT_CODEGEN_BATCH9_RULES=self.rules)
        after = md5s(gen)
        self.assertEqual({k for k in after if after[k] != before[k]}, {'renut_pch.h'} | {'hot/n_%d.h' % i for i in (1, 3, 5, 7)})
        self.assertIn(b'// port 1291: tools/codegen_batch9.py has run\r\n', open(gen + '/renut_pch.h', 'rb').read())
        rc, out = run(gen, RENUT_CODEGEN_BATCH9_RULES=self.rules)
        self.assertEqual((rc, md5s(gen)), (0, after), out)
        self.assertIn('has run on this tree already', out)

    def test_strict(self):
        rc, out = run(self.tree('x'), '--jobs', '2', '--only', 'i2', RENUT_CODEGEN_BATCH9_RULES=self.rules, RENUT_POST_CODEGEN_STRICT=1)
        self.assertEqual(rc, 1, out)

    def test_not_a_generated_folder(self):
        os.makedirs(self.tmp + '/other')
        rc, out = run(self.tmp + '/other')
        self.assertEqual(rc, 0)
        self.assertIn('nothing changed', out)


# A loop that tools/reset_guard.py takes, as tools/silent_stores.py leaves it, and one that it does not (no count).
LOOP = """#pragma once
static void f_sub_%s(PPCContext& ctx, uint8_t* base, S& s) {
\tr11.u64 = 0;
\t{  // game-code idea 272: the list and its count stay
\tu32 rex_keep_0 = REX_LOAD_D_U32(r31.u32, 16);
\tu32 rex_keep_1 = REX_LOAD_D_U32(r31.u32, 12);
loc_82000010:
\ts.Hit(1);
\tr9.u64 = REX_LOAD_U32(r8.u32 + r11.u32);
\tr10.s64 = r10.s64 + 1;
\tr11.s64 = r11.s64 + 4;
\tif (__builtin_expect((REX_CHANGED_D_U32(r9.u32, 48, r30.u32)) != 0, 0)) {
\t\tif (REX_SILENT_D_U32(r9.u32, 48, r30.u32)) BANJO_HOT_STORE_D_U32(r9.u32, 48, r30.u32);
\t\tif (s.Stopped()) return;
\t\tREX_CARD((u32)(r9.u32) + (u32)(48));
\t}
\tcr6.compare<int32_t>(r10.s32, rex_keep_1, xer);
\tif (cr6.lt) goto loc_82000010;
\t}
\tr12.s64 = r10.s64 + 1;
}
"""
G = HELPERS + r"""
def each(root, what, to, pch):
    n = 0
    for p in HOT(root):
        s = rd(p); t = s.replace(what, to); n += s != t
        if s != t: wr(p, t)
    if n: wr(PCH(root), pch(rd(PCH(root))))
    print('%d places' % n)
def i1_beside_the_loop(root): each(root, 'r12.s64 = r10.s64 + 1;', 'r12.u64 = r10.u64 + 1;', lambda s: s)
def i2_the_counter_in_a_macro(root): each(root, 'r10.s64 = r10.s64 + 1;', 'r10.u64 = REX_ONE_SUM(r10.s64 + 1);', lambda s: s if 'REX_ONE_SUM' in s else s + '#define REX_ONE_SUM(x) (x)\n')
def i3_and_a_macro_changed(root): each(root, 'r11.s64 = r11.s64 + 4;', 'r11.u64 = REX_LOW_FOUR(r11.s64);', lambda s: s.replace('REX_LOW_FOUR(x) (x)', 'REX_LOW_FOUR(x) ((x) + 4)'))
def i5_one_changes_the_text_another_the_macro(root):
    each(root, 'r11.s64 = r11.s64 + 4;', 'r11.u64 = REX_LOW_FOUR(r11.s64);', lambda s: s.replace('REX_LOW_FOUR(x) (x)', 'REX_LOW_FOUR(x) ((x) + 4)') if any('n_82000100' in p for p in HOT(root)) else s)
def i4_the_loop_s_end_gone(root): each(root, '\tif (cr6.lt) goto loc_82000010;\n\t}\n', '\tif (cr6.lt) goto loc_82000010;\n', lambda s: s)
"""


class TestResetGuard(unittest.TestCase):
    """27 December: twice a rule wrote a loop so that tools/reset_guard.py did not know it any more (-1.94 % of the main thread lost, and
    nothing said so)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='b9g_')
        os.makedirs(self.tmp + '/rules')
        for n, t in (('g.py', G), ('order.txt', 'i1 g\ni2 g\ni3 g\ni4 g\ni5 g\n')):
            with open(self.tmp + '/rules/' + n, 'w', newline='\n') as f:
                f.write(t)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def go(self, name, only, jobs, **env):
        """The texts of the loop's copy, of the copy without one and of the pch behind the step; what it said"""
        gen = '%s/%s/app/generated' % (self.tmp, name)
        os.makedirs(gen + '/hot')
        plain = LOOP.replace('{  // game-code idea 272: the list and its count stay', '{')
        for n, t in (('renut_pch.h', '#pragma once\n#define REX_LOW_FOUR(x) (x)\n'), ('hot/n_82000000.h', LOOP % '82000000'), ('hot/n_82000100.h', plain % '82000100')):
            with open(gen + '/' + n, 'w', newline='\n') as f:
                f.write(t)
        rc, out = run(gen, '--jobs', str(jobs), '--only', only, RENUT_CODEGEN_BATCH9_RULES=self.tmp + '/rules', **env)
        self.assertEqual(rc, 0, out)
        got = []
        for n in ('hot/n_82000000.h', 'hot/n_82000100.h', 'renut_pch.h'):
            with open(gen + '/' + n, newline='') as f:
                got.append(f.read())
        return got + [out]

    def test_a_copy_that_would_lose_its_loop_is_given_back(self):
        for jobs in (1, 2):
            loop, plain, pch, out = self.go('a%d' % jobs, 'i1,i2', jobs)
            self.assertIn("AS BEFORE, for the reset guard's loops: n_82000000.h", out)
            self.assertIn("the reset guard's loops: 1 before, 1 now", out)
            self.assertIn('r10.s64 = r10.s64 + 1;', loop)
            self.assertIn('r12.u64 = r10.u64 + 1;', loop)       # the rule before it keeps its work there
            self.assertIn('r10.u64 = REX_ONE_SUM(r10.s64 + 1);', plain)  # and it works where there is no such loop
            self.assertIn('#define REX_ONE_SUM(x) (x)', pch)

    def test_a_rule_that_changes_a_macro_too_is_taken_back(self):
        for jobs, rule in ((1, 'i3'), (2, 'i3'), (1, 'i5'), (2, 'i5')):
            loop, plain, pch, out = self.go('b%d%s' % (jobs, rule), rule, jobs)
            self.assertIn('TAKEN BACK: ' + rule, out)
            self.assertIn('r11.s64 = r11.s64 + 4;', loop)
            self.assertIn('r11.s64 = r11.s64 + 4;', plain)
            self.assertIn('#define REX_LOW_FOUR(x) (x)', pch)

    def test_a_text_the_tool_cannot_read_to_its_end(self):
        loop, plain, pch, out = self.go('c', 'i4', 1)
        self.assertIn('AS BEFORE', out)
        self.assertEqual(loop, LOOP % '82000000')

    def test_its_switch(self):
        loop, plain, pch, out = self.go('d', 'i2,i3', 1, RENUT_RESET_GUARD=0)
        self.assertNotIn('AS BEFORE', out)
        self.assertNotIn("reset guard's loops", out)
        self.assertIn('REX_ONE_SUM(r10.s64 + 1)', loop)
        self.assertIn('REX_LOW_FOUR(x) ((x) + 4)', pch)


class TestRules(unittest.TestCase):
    def test_every_rule_is_there(self):
        folder = os.path.join(TOOLS, 'batch9')
        order = [l.split() for l in open(os.path.join(folder, 'order.txt'), encoding='utf-8') if l.strip() and not l.startswith('#')]
        self.assertEqual(len({r[0] for r in order}), len(order))
        mods = {}
        for r in order:
            if r[1] not in mods:
                spec = importlib.util.spec_from_file_location('b9_' + r[1], os.path.join(folder, r[1] + '.py'))
                m = importlib.util.module_from_spec(spec)
                m.HOT = m.EVERY = lambda root=None: []
                m.IDEAS = {}
                spec.loader.exec_module(m)
                mods[r[1]] = m
            fn = [n for n in vars(mods[r[1]]) if re.match(re.escape(r[0]) + r'(_|$)', n) and callable(getattr(mods[r[1]], n))]
            self.assertEqual(len(fn), 1, (r, fn))
            with open(os.path.join(folder, r[1] + '.py'), encoding='utf-8') as f:
                text = f.read()
            self.assertNotRegex(text, r"[A-Z]:[/\\\\](?:renut|Users)", r[1])

    def test_no_label_in_a_comment(self):
        """27 December: a rule left `/* loc_X: */` behind a loop as a note, the next one's flow analysis took it for the label, and a search
        (823F2EB8) read the first 8 of its 32 bytes four times. No rule writes a comment line of its own with a label in it."""
        for q in glob.glob(os.path.join(TOOLS, 'batch9', '*.py')):
            with open(q, encoding='utf-8') as f:
                self.assertNotRegex(f.read(), r"""['"]/\*['"], ?['"]loc_""", os.path.basename(q))

    def test_a_native_that_calls_through_a_macro(self):
        """27 December, a crash on the Switch: sub_823D0130's native deletes an object through G1_VCALL(fn), a macro that calls any guest
        function; its text named only ctx.r3 and ctx.r4, so i500d left out hand-overs that call had made necessary."""
        import importlib.util as iu
        spec = iu.spec_from_file_location('b9_p', os.path.join(TOOLS, 'batch9', 'p.py'))
        p = iu.module_from_spec(spec)
        spec.loader.exec_module(p)
        d = tempfile.mkdtemp()
        try:
            os.makedirs(d + '/app/src/cpu/hot')
            os.makedirs(d + '/app/generated')
            head = 'template <class S> inline bool Native(PPCContext& __restrict ctx, uint8_t* base, S& s) { '
            cases = {'82000000': 'ctx.r3.u64 = R16(base, ctx.r4.u32); return true; ',       # a function: named fields only
                     '82000010': 'ctx.r4.s64 = 1; X_VCALL(fn); return true; ',               # a macro that calls (through another one)
                     '82000020': 'X_ENTER(112); ctx.r3.u64 = 0; return true; ',              # a macro that names the context
                     '82000030': 'ctx.r3.u64 = X_ADD(ctx.r3.u32, 4); return true; ',         # a macro of its arguments only
                     '82000040': 'X_NOBODY_KNOWS(1); return true; ',                         # a macro without a text
                     '82000050': 'ctx.r5.u64 = 0; return sub_82000060(ctx, base); '}          # the context handed on
            with open(d + '/app/src/cpu/hot/x.h', 'w') as f:
                f.write('#define X_CALL(t) REX_CALL_INDIRECT_FUNC(t)\n#define X_VCALL(t) do { \\\n  X_CALL(t); } while (0)\n'
                        '#define X_ENTER(N) const uint32_t sp0 = ctx.r1.u32\n#define X_ADD(a, b) ((a) + (b))\n'
                        'inline uint32_t R16(uint8_t* base, uint32_t a) { return base[a]; }\n')
                for a, b in cases.items():
                    f.write('namespace n_%s {\n%s}\n}  // namespace n_%s\n' % (a, head + b, a))
            t = p.native_touch(d)
            self.assertEqual(t['82000000'], {'r3', 'r4'})
            self.assertEqual(t['82000030'], {'r3'})
            for a in ('82000010', '82000020', '82000040', '82000050'):
                self.assertIsNone(t[a], a)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    @unittest.skipUnless(os.environ.get('RENUT_B9_TREE'), 'RENUT_B9_TREE is not set')
    def test_real_tree(self):
        got = []
        for jobs in (1, 0):
            tmp = tempfile.mkdtemp(prefix='b9r_')
            shutil.copytree(os.environ['RENUT_B9_TREE'] + '/app/generated', tmp + '/app/generated')
            shutil.copytree(os.environ['RENUT_B9_TREE'] + '/app/src', tmp + '/app/src')
            rc, out = run(tmp + '/app/generated', *(['--jobs', '1'] if jobs else []))
            self.assertEqual(rc, 0, out)
            self.assertNotIn('TAKEN BACK', out)
            got.append(md5s(tmp + '/app/generated'))
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual(got[0], got[1])


if __name__ == '__main__':
    unittest.main(verbosity=2)
