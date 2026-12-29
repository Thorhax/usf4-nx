#!/usr/bin/env python3
"""renut-ultimate (2026-12-17, PGR4's SDK natives ported to Katamari): tools/localize_native.py declares every Calls_ struct
of a copy header before any of them (CALLS_FORWARD, RENUT_CALLS_FORWARD=0: as before). Katamari's sub_82533278 has its
struct first and names those of sub_82534508 and sub_82532EC0, which came after it: 'undeclared identifier'.
  1. the writer emits the forward declarations under the switch, before the structs;
  2. the pattern (data/localize_calls_forward.cpp: a struct naming a later one inside a member template) fails without
     them and compiles with them, on the PC's clang and the Switch's GCC where present, and runs the later struct's call.
  python tools/tests/localize_calls_forward_test.py
"""
import os, re, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(HERE, 'data', 'localize_calls_forward.cpp')
COMPILERS = [c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe')
             if os.path.isfile(c)]


def errors(cxx, *extra):
    r = subprocess.run([cxx, '-std=gnu++23', '-fsyntax-only', *extra, SRC], capture_output=True, text=True)
    return r.returncode != 0


class Writer(unittest.TestCase):
    def test_forward_declarations_before_the_structs(self):
        s = open(os.path.join(ROOT, 'tools', 'localize_native.py'), encoding='utf-8').read()
        self.assertRegex(s, r"CALLS_FORWARD = os\.environ\.get\('RENUT_CALLS_FORWARD', '1'\) != '0'")
        fw = s.find("'struct Calls_%s;' % hand[m]['id']")
        st = s.find('calls_struct(hand[m], member_set, externs, hand, member_refs)')
        self.assertTrue(0 < fw < st, 'the forward declarations come before the structs')
        self.assertIn('if CALLS_FORWARD and len(with_calls) > 1:', s)


@unittest.skipUnless(COMPILERS, 'no compiler here')
class Pattern(unittest.TestCase):
    def test_fails_without_compiles_with(self):
        for cxx in COMPILERS:
            with self.subTest(cxx=os.path.basename(cxx)):
                self.assertTrue(errors(cxx), 'the pattern must fail without the declarations (else it tests nothing)')
                self.assertFalse(errors(cxx, '-DFORWARD'))

    def test_runs_the_later_struct(self):
        clang = [c for c in COMPILERS if 'clang' in c]
        if not clang:
            self.skipTest('no host clang')
        with tempfile.TemporaryDirectory() as d:
            exe = os.path.join(d, 'fw.exe')
            subprocess.run([clang[0], '-std=gnu++23', '-static', '-DFORWARD', SRC, '-o', exe], check=True)
            self.assertEqual(subprocess.run([exe]).returncode, 10)


if __name__ == '__main__':
    unittest.main()
