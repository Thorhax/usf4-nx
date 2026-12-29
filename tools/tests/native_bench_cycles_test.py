#!/usr/bin/env python3
"""Port 2076 (tabletennis-nx, 2026-12-29): tools/native_bench/cycles.py without a game: its A64 interpreter on a few instructions, the function
table's place from the generated header, and a recording in the registers' old order (before port 1424) turned when it is read.
  python tools/tests/native_bench_cycles_test.py
"""
import os
import re
import struct
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = open(ROOT + '/tools/native_bench/cycles.py', encoding='utf-8').read()
HEADER = '#define REX_IMAGE_BASE 0x82000000ull\n#define REX_IMAGE_SIZE 0x780000ull\n#define REX_CODE_BASE 0x820C0000ull\n#define REX_CODE_SIZE 0x4F07BCull\n'


def tool():
    """the module's text up to where it opens a program, with a bench that has none"""
    d = tempfile.mkdtemp(prefix='cycles_')
    open(d + '/pch.h', 'w').write(HEADER)
    nb = types.ModuleType('nb')
    nb.ROOT, nb.COPY_ELF, nb.A64, nb.CONFIG, nb.symbols = d, '', '', {'pch': 'pch.h', 'hooks': ''}, lambda elf: []
    keep, sys.modules['nb'] = sys.modules.get('nb'), nb
    try:
        m = types.ModuleType('cycles')
        text = SRC[:SRC.index("WITHOUT = sys.argv")]
        assert text.count('\nELF = Elf(nb.COPY_ELF)\n') == 1
        m.__file__ = ROOT + '/tools/native_bench/cycles.py'
        exec(compile(text.replace('\nELF = Elf(nb.COPY_ELF)\n', '\nELF = None\n'), 'cycles.py', 'exec'), m.__dict__)
    finally:
        if keep is None: del sys.modules['nb']
        else: sys.modules['nb'] = keep
    return m


C = tool()


class Interpreter(unittest.TestCase):
    def cpu(self):
        m = C.Mem()
        for a in (C.CTX, C.STACK + 0x80000): m.p[a >> 12] = bytearray(4096)
        return C.Cpu(m, {})

    def test_the_call_table_is_no_result(self):
        """two programs' function addresses differ, so the table the tool lays into the memory is left out where the results are compared"""
        loop = SRC[SRC.index("for i, p in a[0].m.p.items():"):]
        self.assertIn('if BASE + TABLE <= i << 12 < BASE + TABLE + 2 * TCODE: continue', loop[:loop.index('q = b[0].m.p.get(i)')])

    def test_place(self):
        self.assertEqual((C.TABLE, C.TCODE, C.CODE_BASE), (0x82780000, 0x4F07BC + 0x10000, 0x820C0000))
        self.assertEqual(C.HOOKS, set())

    def test_whole_numbers(self):
        c = self.cpu(); c.x[1] = C.CTX; c.x[2] = 0x11223344
        c.step(0x100, 'str\tw2, [x1, #24]')
        c.step(0x104, 'ldr\tw3, [x1, #24]')
        c.step(0x108, 'rev\tw4, w3')
        self.assertEqual(c.x[4], 0x44332211)
        c.step(0x10C, 'add\tx5, x3, w4, uxtw #1')
        self.assertEqual(c.x[5], 0x11223344 + 2 * 0x44332211)
        c.step(0x110, 'subs\tw6, w3, w3')
        self.assertEqual(c.step(0x114, 'b.eq\t200'), 0x200)
        self.assertEqual(c.step(0x114, 'b.ne\t200'), 0x118)
        self.assertEqual(c.step(0x118, 'cbz\tw6, 300'), 0x300)

    def test_vectors(self):
        c = self.cpu(); c.x[9] = 0x0123456789ABCDEF
        c.v[28] = 5
        c.step(0, 'fmov\tv28.d[1], x9')
        self.assertEqual(c.v[28], (0x0123456789ABCDEF << 64) | 5)
        c.step(4, 'fmov\tx10, v28.d[1]')
        self.assertEqual(c.x[10], 0x0123456789ABCDEF)
        f = lambda *x: int.from_bytes(struct.pack('<4f', *x), 'little')
        c.v[0], c.v[1], c.v[2] = f(1, 2, 3, 4), f(10, 20, 30, 40), f(1, 1, 1, 1)
        c.step(8, 'fmla\tv2.4s, v0.4s, v1.4s')
        self.assertEqual(c.v[2], f(11, 41, 91, 161))


class Recording(unittest.TestCase):
    def write(self, order, words):
        body = struct.pack('<33Q', *words) + bytes(4096 - 264)
        f = tempfile.NamedTemporaryFile(suffix='.bin', delete=False)
        f.write(struct.pack('<4I', 0x31435454, 4096, 1, order) + body + body + struct.pack('<2I', 0x82000, 0) + b'\1' * 4096 + b'\2' * 4096); f.close()
        self.addCleanup(os.remove, f.name)
        return f.name

    def test_orders(self):
        # now: r0 lr r1 r3 r4 .. r31 r2; before port 1424: r3 r0 r1 r2 r4 .. r31 lr
        rest = list(range(104, 132))
        now, pages = C.load(self.write(1, [100, 999, 101, 103, *rest, 102]))
        old, _ = C.load(self.write(0, [103, 100, 101, 102, *rest, 999]))
        self.assertEqual(now[:264], old[:264])
        self.assertEqual(pages[0x82000][:1], b'\1')  # the page as it was before the call

    def test_recorder_says_the_order(self):
        h = open(ROOT + '/tools/native_bench/game/tabletennis_capture.h', encoding='utf-8').read()
        self.assertEqual(int(re.search(r'kOrder = (\d+);', h)[1]), 1)
        self.assertIn('uint32_t(g.pages.size()), kOrder}', h)


if __name__ == '__main__':
    unittest.main()
