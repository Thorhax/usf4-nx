#!/usr/bin/env python3
"""Port 1168: tools/abi_breakers.py, tools/leftover_addresses.py, ult_port_sync.py --one-step and pointer_fixpoint.py's --module,
each on made-up files.   python tools/tests/porting_tools_test.py"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = os.path.join(ROOT, 'tools')
sys.path.insert(0, TOOLS)
import abi_breakers as abi  # noqa: E402
import leftover_addresses as left  # noqa: E402


def write(root, files):
    for name, text in files.items():
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        open(path, 'w', newline='').write(text)


class Abi(unittest.TestCase):
    def scan(self, *body):
        return abi.scan(['DEFINE_REX_FUNC(sub_82000000) {'] + list(body) + ['}'])[0].get('sub_82000000')

    def test_unsaved(self):
        self.assertEqual(self.scan('\t// mr r30,r3', '\tctx.r30.u64 = ctx.r3.u64;'), {('r', 30): 'mr r30, r3'})
        self.assertEqual(list(self.scan('\t// vspltisb v64,0', '\tstore((simde__m128i*)ctx.v64.u8, zero);')), [('v', 64)])

    def test_saved(self):
        write_r30 = ['\t// mr r30,r3', '\tctx.r30.u64 = ctx.r3.u64;']
        self.assertIsNone(self.scan('\t// bl 0x82000100', '\t__savegprlr_29(ctx, base);', *write_r30))
        self.assertIsNone(self.scan('\t// std r30,-16(r1)', '\tREX_STORE_U64(ctx.r1.u32 - 16, ctx.r30.u64);', *write_r30))
        self.assertTrue(self.scan('\t// bl 0x82000100', '\t__savegprlr_31(ctx, base);', *write_r30))  # r31 only
        self.assertIsNone(self.scan('\t// bl 0x1', '\t__savevmx_126(ctx, base);', '\t// vor v127,v1,v1', '\tctx.v127 = ctx.v1;'))

    def test_local(self):  # the generated function's own copy: the caller's register is untouched
        self.assertIsNone(self.scan('\t// mr r30,r3', '\tr30.u64 = ctx.r3.u64;', '\t\tconst auto s_r30 = ctx.r30; ctx.r30 = r30;',
                                    '\t\tr30 = ctx.r30;', '\t\tctx.r30 = s_r30;'))
        self.assertIsNone(self.scan('\t// stw r30,0(r3)', '\tREX_STORE_U32(ctx.r3.u32, ctx.r30.u32);',
                                    '\t// cmpwi cr6,r30,0', '\tcr6.compare<int32_t>(ctx.r30.s32, 0, xer);'))


class Leftover(unittest.TestCase):
    def test_lines(self):
        with tempfile.TemporaryDirectory() as d:
            write(d, {'base/app/src/a.cpp': 'REX_HOOK(sub_82100000, F);\nREX_IMPORT(sub_82200000, G, void());\n',
                      'base/app/src/b.cpp': 'x(0x82300000);\n',
                      'port/app/src/a.cpp': '// sub_82100000 was here\nlog("sub_82100000");\n/* 0x82200000\n */'
                                            'REX_IMPORT(sub_82200000, G, void());\nREX_HOOK(sub_82111110, F);\n',
                      'port/app/src/b.cpp': 'x(0x82300000);\n', 'port/app/src/c.cpp': 'x(0x82300000);\n',
                      'port/app/generated/g_init.cpp': '\t{ 0x82200000, sub_82200000 },\n\t{ 0, nullptr }\n'})
            port, base = os.path.join(d, 'port'), os.path.join(d, 'base')
            self.assertEqual([f[:3] for f in left.leftovers(port, base)],
                             [('app/src/a.cpp', 4, 0x82200000), ('app/src/b.cpp', 1, 0x82300000)])
            self.assertEqual([f[0] for f in left.leftovers(port, base, {'b.cpp'})], ['app/src/b.cpp'])
            r = subprocess.run([sys.executable, os.path.join(TOOLS, 'leftover_addresses.py'), '--base', base, '--port', port,
                                '--quiet'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn('82200000 a function here, BOUND', r.stdout)
            self.assertNotIn('82300000', r.stdout)


class OneStep(unittest.TestCase):
    def git(self, *a):
        env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.invalid', GIT_COMMITTER_NAME='t',
                   GIT_COMMITTER_EMAIL='t@example.invalid')
        return subprocess.run(['git', '-C', self.base, '-c', 'core.autocrlf=false', *a], capture_output=True, text=True, env=env,
                              check=True).stdout.strip()

    def commit(self, files, remove=()):
        write(self.base, files)
        for f in remove:
            os.remove(os.path.join(self.base, f))
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'Port 1: x')
        return self.git('rev-parse', 'HEAD')

    def test_range(self):
        with tempfile.TemporaryDirectory() as d:
            self.base, port = os.path.join(d, 'base'), os.path.join(d, 'port')
            os.makedirs(self.base)
            self.git('init', '-q')
            text = ''.join('line %d\n' % i for i in range(20))
            first = self.commit({'a.txt': text, 'b.txt': 'b\n', 'gone.txt': 'g\n', 'kept.txt': 'k\n', 'docs/x.md': 'x\n'})
            write(port, {'a.txt': text.replace('line 2\n', 'mine 2\n').replace('\n', '\r\n'), 'b.txt': 'mine\n',
                         'gone.txt': 'g\r\n', 'kept.txt': 'mine\n'})
            self.commit({'a.txt': text.replace('line 2\n', 'tried 2\n')})  # a conflict on its own, taken back below
            last = self.commit({'a.txt': text.replace('line 15\n', 'theirs 15\n'), 'b.txt': 'theirs\n', 'new.txt': 'n\n',
                                'docs/x.md': 'y\n'}, remove=['gone.txt', 'kept.txt'])

            def run(*a):
                return subprocess.run([sys.executable, os.path.join(TOOLS, 'ult_port_sync.py'), '--base', self.base, '--port',
                                       port, *a], capture_output=True, text=True)
            self.assertEqual(run('--range', first + '..' + last, '--one-step', '--skip', '3').returncode, 2)
            self.assertEqual(run('--range', 'nothing..' + last, '--one-step').returncode, 2)
            r = run('--range', first + '..' + last, '--one-step')
            self.assertEqual(r.returncode, 0, r.stderr)

            def read(name):
                return open(os.path.join(port, name), newline='').read()
            self.assertEqual(read('a.txt'), text.replace('line 2\n', 'mine 2\n').replace('line 15\n', 'theirs 15\n')
                             .replace('\n', '\r\n'))
            self.assertIn('<<<<<<< ours', read('b.txt'))
            self.assertIn('>>>>>>> base at ' + last, read('b.txt'))
            self.assertEqual((read('new.txt'), read('kept.txt')), ('n\n', 'mine\n'))
            self.assertFalse(os.path.exists(os.path.join(port, 'gone.txt')) or os.path.exists(os.path.join(port, 'docs')))
            self.assertIn('HAND (deleted in the base) kept.txt', r.stdout)


class Module(unittest.TestCase):
    def test_entry(self):
        import pointer_fixpoint as pf
        saved = pf.GEN, pf.OVERRIDES, pf.FUNCS, pf.XEX, pf.IMAGE_BASE
        try:
            with tempfile.TemporaryDirectory() as d:
                write(d, {'app/renut_manifest.toml': '[project]\nname = "x"\n[entrypoint]\nfile_path = "assets/default.xex"\n'
                          '[[modules]]\nfile_path = "assets/lv/lv.xex"\nout_directory_path = "generated/lv"\n'
                          'includes = ["config_lv.toml"]\n[[modules]]\nfile_path = "assets/two.xex"\n'
                          'out_directory_path = "generated/two"\nincludes = ["overrides.toml"]\n',
                          'app/config_lv.toml': 'includes = ["config/lv/funcs.toml", "config/lv/overrides.toml"]\n',
                          'app/config/lv/funcs.toml': '[functions]\n"0x88000100" = { }\n',
                          'app/config/lv/overrides.toml': '[functions]\n', 'app/overrides.toml': '[functions]\n',
                          'app/generated/lv/x_pch.h': '#define REX_IMAGE_BASE 0x88000000ull\n'})
                app = os.path.join(d, 'app')
                image = pf.select_module('lv', os.path.join(app, 'renut_manifest.toml'))
                self.assertEqual(os.path.normpath(image), os.path.join(d, 'out', 'renut_image.lv.bin'))
                self.assertEqual(pf.IMAGE_BASE, 0x88000000)
                self.assertEqual(pf.OVERRIDES, os.path.join(app, 'config', 'lv', 'overrides.toml'))
                self.assertEqual([os.path.basename(f) for f in pf.FUNCS], ['config_lv.toml', 'funcs.toml'])
                # the scratch run's files (the generator replaced by a program that does nothing)
                scratch = os.path.join(d, 'scratch')
                os.makedirs(scratch)
                pf.scratch_codegen(sys.executable, scratch, {0x88000100: None, 0x88000200: None})
                body = open(os.path.join(scratch, 'overrides.toml')).read()
                self.assertEqual((body.count('0x88000100'), body.count('0x88000200')), (1, 1))
                self.assertIn('assets/lv/lv.xex"', open(os.path.join(scratch, 'renut_manifest.toml')).read())
                for name in ('two', 'three'):  # the main module's own overrides.toml; no such module
                    with self.assertRaises(SystemExit):
                        pf.select_module(name, os.path.join(app, 'renut_manifest.toml'))
        finally:
            pf.GEN, pf.OVERRIDES, pf.FUNCS, pf.XEX, pf.IMAGE_BASE = saved


if __name__ == '__main__':
    unittest.main(warnings='ignore')
