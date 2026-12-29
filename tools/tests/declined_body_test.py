"""Port 1550 (tools/batch9/mo.py, rule i5600): the generated body behind a hand native that is off, or often declines, is no cold code.

    python tools/tests/declined_body_test.py            (a second)

A small tree: natives on, off by the settings file, off by the key's default, with two keys, with an id= of their own, often declining, prefetching;
what each body's head and call become, and that nothing else in the copy changes. Then this tree's own files: with every key turned off, every
native that asks a key must be found (the header's form still is the one the rule reads), and the settings file as it is gives what CMake fixes.
"""
import glob
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings

sys.dont_write_bytecode = True
warnings.simplefilter("ignore", ResourceWarning)  # (the rules open files the short way: codegen_batch9.py gives them another open)
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
BASE = os.path.dirname(TOOLS)
RULE = os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9')


def rules():
    spec = importlib.util.spec_from_file_location('batch9_mo', os.path.join(RULE, 'mo.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.HOT = lambda root: sorted(p.replace('\\', '/') for p in glob.glob(root + '/app/generated/hot/n_*.h'))
    return m


NATIVE = '''namespace n_%s {
template <class S>
[[gnu::always_inline]] inline bool Native(PPCContext& __restrict ctx, uint8_t* base, S& s) {
  // if (!On(kOff)) return false; in a comment is no test
  %s
  const uint32_t a = ctx.r3.u32;
  if (a & 15u) [[unlikely]] return false;
  return true;
}
}  // namespace
'''
HEADER = 'namespace x {\nenum : uint32_t {\n  kOn = 0,\n  kOff = 1,\n  kDefaultOff = 2,  // a note\n  kTable = 3,\n  kNatives = 4\n};\n' + ''.join(
    NATIVE % x for x in (('82000010', 'if (!katamari::KOn(kOn)) [[unlikely]] return false;'), ('82000020', 'if (!katamari::KOn(kOff)) [[unlikely]] return false;'),
                         ('S5', 'if (!On(kDefaultOff)) return false;'), ('82000040', 'if (!KOn(kOn) || !KOn(kOff)) [[unlikely]] return false;'),
                         ('82000050', 'if (!KOn(kTable)) [[unlikely]] return false;'), ('82000060', 'if (!KOn(kOn) && ctx.r3.u32) return false;'),
                         ('82000070', 'if (!KOn(kOff) && ctx.r3.u32) return false;'), ('82000080', ''), ('82000090', '')))
KEYS = 'constexpr const char* kKeys[kNatives] = {"hand_on", "hand_off",\n   "hand_default_off", "hand_table"};\n' \
       'REXCVAR_DEFINE_BOOL(hand_on, true, "x", "y");\nREXCVAR_DEFINE_BOOL(hand_off, true, "x", "y");\n' \
       'REXCVAR_DEFINE_BOOL(hand_default_off,\n    false, "x", "y");\nREXCVAR_DEFINE_BOOL(hand_table, true, "x", "y");\n'
TOML = 'hand_on = true\n  hand_off = false\n[input_p1]\nhand_table = false\n'
LIST = '# runs in a comment\n82000010 exact=r3 # runs\n82000020\n82000030 id=S5 exact=r3\n82000040\n82000050\n82000060\n82000070\n82000080 runs exact=r3\n82000090 prefetch\n'
COLD, STUB = '[[gnu::noinline, gnu::cold]] static', '\t{ if (!::banjo::hand::n_%s::Native(ctx, base, s)) { REX_DECLINED(f_sub_%s, base, s); if (s.Stopped()) return; } else if (s.Stopped()) return; }\n'
WANT = {'82000010': (COLD, 1), '82000020': ('static', 0), '82000030': ('static', 0), '82000040': ('static', 0), '82000050': (COLD, 1), '82000060': (COLD, 1),
        '82000070': (COLD, 1), '82000080': ('[[gnu::noinline]] static', 0), '82000090': ('static', 0)}


def copy_text():
    ids = {'82000030': 'S5'}
    s = '#pragma once\n'
    for end in (';\n', ' {\n\tctx.r3.u64 = 1;\n}\n'):
        for a in WANT:
            s += 'template <class S>\n%s void f_sub_%s(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s)%s' % ('static' if a == '82000090' else COLD, a, end)
    return s + 'template <class S>\nstatic void f_sub_82000000(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, S& s) {\n' + ''.join(STUB % (ids.get(a, a), a) for a in WANT) + '}\n'


def tree(folder, files):
    for name, text in files.items():
        p = os.path.join(folder, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
    return folder.replace('\\', '/')


class DeclinedBody(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.m = rules()
        self.files = {self.m.NATIVES: HEADER, self.m.KEYS: KEYS, self.m.HAND: LIST, 'app/game_switch_defaults.toml': TOML,
                      'app/generated/hot/n_82000000.h': copy_text()}

    def tearDown(self):
        shutil.rmtree(self.dir)

    def run_rule(self, **change):
        root = tree(self.dir, dict(self.files, **change))
        self.m.i5600_declined_body_that_runs(root)
        return self.m.rd(root + '/app/generated/hot/n_82000000.h')

    def test_each_kind(self):
        for nl in ('\n', '\r\n'):
            t = self.run_rule(**{k: v.replace('\n', nl) for k, v in self.files.items() if '/generated/' not in k})
            for a, (how, stub) in WANT.items():
                heads = re.findall(r'(?m)^(.*) void f_sub_%s\(' % a, t)
                self.assertEqual(heads, [how, how], a)
                self.assertEqual(('REX_DECLINED(f_sub_%s, base, s);' % a in t, '{ f_sub_%s(ctx, base, s); if' % a in t), (bool(stub), not stub), a)
            back = re.sub(r'(?m)^(?:\[\[gnu::noinline\]\] )?static (void f_sub_82000(?:020|030|040|080)\()', COLD.replace('\\', '') + r' \1', t)
            back = re.sub(r'(Native\(ctx, base, s\)\) \{ )(f_sub_\w+)\(ctx, base, s\);', r'\1REX_DECLINED(\2, base, s);', back)
            self.assertEqual(back, copy_text())  # nothing else has changed

    def test_twice_is_once(self):
        t = self.run_rule()
        self.assertEqual(self.run_rule(**{'app/generated/hot/n_82000000.h': t}), t)

    def test_nothing_known_nothing_done(self):
        """two settings files, no list, or another form of the keys: only what the copy itself says (a body that is not cold already)"""
        only_prefetch = copy_text().replace('REX_DECLINED(f_sub_82000090, base, s);', 'f_sub_82000090(ctx, base, s);')
        self.assertEqual(self.run_rule(**{self.m.HAND: ''}), only_prefetch)
        self.assertEqual(self.run_rule(**{self.m.HAND: LIST.replace(' runs', ''), self.m.KEYS: 'none'}), only_prefetch)
        self.assertEqual(self.run_rule(**{self.m.HAND: LIST.replace(' runs', ''), 'app/other_switch_defaults.toml': TOML}), only_prefetch)

    def test_a_games_own(self):
        """port 2079: the list by another name, and a game's own natives, off by their addresses in the settings file or by the key's default"""
        want = lambda **change: self.m.switched_off(tree(self.dir, dict(self.files, **change)))
        base, other = want(), KEYS.replace('kKeys[kNatives]', 'kKeys[kBaseNatives]')
        self.assertEqual(base, {'82000020', 'S5', '82000040'})
        self.assertEqual(want(**{self.m.KEYS: other}), base)
        for default, line, more in (('', '', set()), ('82000050', '', {'82000050'}), ('82000050', 'some_hand_off = "82000060 82000010"\n', {'82000060', '82000010'}),
                                    ('82000050', 'some_hand_off = ""\n', set()), ('', 'some_hand_off = "82000099"\n', set())):
            keys = other + 'REXCVAR_DEFINE_BOOL(some_hand_natives, true, "x", "y");\nREXCVAR_DEFINE_STRING(some_hand_off, "%s", "x", "y");\n' % default
            self.assertEqual(want(**{self.m.KEYS: keys, 'app/game_switch_defaults.toml': line + TOML}), base | more, (default, line))

    def test_this_tree(self):
        read = lambda p: self.m.rd(os.path.join(BASE, p))
        T = glob.glob(os.path.join(BASE, 'app', '*_switch_defaults.toml'))
        if len(T) != 1:
            self.skipTest('no settings file of its own')
        h, toml = read(self.m.NATIVES), self.m.rd(T[0])
        keys = re.findall(r'"([a-z0-9_]+)"', re.search(r'kKeys\[\w+\] = \{([^}]*)\}', read(self.m.KEYS))[1])
        files = {self.m.NATIVES: h, self.m.KEYS: read(self.m.KEYS), self.m.HAND: read(self.m.HAND)}
        root = tree(self.dir, dict(files, **{'app/a_switch_defaults.toml': ''.join(k + ' = false\n' for k in keys)}))
        found, listed = self.m.switched_off(root), self.m.hand_list(root)
        text = re.sub(r'//[^\n]*', '', h.replace('\r', ''))
        asks = set()
        for part in re.split(r'\nnamespace n_', text)[1:]:
            at = part.find('bool Native(')
            if at >= 0 and re.search(r'\bK?On\(k[A-Z]', part[at:at + 600]):
                asks.add(re.match(r'\w+', part)[0])
        self.assertTrue(asks & set(listed))
        self.assertEqual({x for x in asks if x in listed} - found, set())
        root = tree(self.dir, {'app/a_switch_defaults.toml': toml})
        off = {k for k in keys if re.search(r'(?m)^[ \t]*%s[ \t]*=[ \t]*false' % k, re.split(r'(?m)^[ \t]*\[', toml)[0])}
        self.assertEqual(bool(self.m.switched_off(root)), bool(off) and bool(asks))

    def test_what_the_console_ran(self):
        """tools/declined_bodies.py on a small profile: by thread, only bodies behind natives, only what is not marked yet is asked for"""
        nm = ''.join('%016x %016x t %s\n' % x for x in (
            (0x1000, 0x100, '_ZN5banjo3hot10n_82000000L14f_sub_82000010INS0_4FastEEEvR10PPCContextPhRT_.isra.0'),
            (0x1100, 0x100, '_ZN5banjo3hot10n_82000000L14f_sub_82000080INS0_4FastEEEvR10PPCContextPhRT_'),
            (0x1200, 0x100, '_ZN5banjo3hot10n_82000000L14f_sub_82000000INS0_4FastEEEvR10PPCContextPhRT_'), (0x1300, 0x40, 'RexKeptCall'),
            (0x1400, 0x100, '_ZN5banjo3hot10n_82000100L14f_sub_82000050INS0_4FastEEEvR10PPCContextPhRT_')))
        log = '==== 30.0 s | mode: normal | game 60.0 fps\n'
        for name, pcs in (('A #1', ((0x1010, 40), (0x1110, 20), (0x1210, 900), (0x1310, 5), (0x1341, 30), (0x1410, 5))), ('B', ((0x1210, 1000),))):
            log += '-- thread 7 "%s": CPU 50.0%%\n' % name + ''.join('  1.0%%  pc image+0x%x x%d\n' % x for x in pcs)
        root = tree(self.dir, {'nm.txt': nm, 'rex_profile.log': log + '== other\n  1.0%  pc image+0x1010 x9999\n', 'hand.txt': LIST})
        p = subprocess.run([sys.executable, os.path.join(TOOLS, 'declined_bodies.py'), root + '/nm.txt', root + '/rex_profile.log', '--hand', root + '/hand.txt', '--least', '1'],
                           capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stderr), (1, ''))
        self.assertIn('A : 1000 samples, 7.00 % behind declined natives', p.stdout)
        self.assertRegex(p.stdout, r'82000010 +4\.00 %  <-\n +82000080 +2\.00 %  runs\n')
        self.assertRegex(p.stdout, r'RexKeptCall +0\.50 %  \n')
        self.assertEqual(re.findall(r'(?m)^(\w{8}): write', p.stdout), ['82000010'])
        self.assertNotIn('B:', p.stdout)

    def test_last_in_the_order(self):
        order = [l.split() for l in open(os.path.join(RULE, 'order.txt'), encoding='utf-8') if l.strip() and not l.startswith('#')]
        names = [x[0] for x in order]
        self.assertIn('i5600', names)
        self.assertLess(names.index('i3505'), names.index('i5600'))


if __name__ == '__main__':
    unittest.main(warnings='ignore')
