#!/usr/bin/env python3
"""Port 688: test of tools/branch_thunks.py on a synthetic image (no game data).

    python tools/tests/branch_thunks_test.py
"""
import os
import struct
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import branch_thunks as bt  # noqa: E402

BASE = 0x82000000


def b(from_va, to_va, link=0, absolute=0):
    return (18 << 26) | ((to_va - from_va) & 0x03FFFFFC) | (absolute << 1) | link


def image(words):
    """words: {address: 32-bit word}; the image is 0x100 bytes."""
    data = bytearray(0x100)
    for va, w in words.items():
        struct.pack_into('>I', data, va - BASE, w)
    return bytes(data)


class Find(unittest.TestCase):
    def test_vtable_entry_pointing_at_a_branch(self):
        # 0x82000020: a vtable word holding 0x82000040, which is `b 0x82000010`; 0x82000010 is a function.
        img = image({0x82000020: 0x82000040, 0x82000040: b(0x82000040, 0x82000010), 0x82000010: 0x4E800020})
        thunks, skipped = bt.find_thunks(img, BASE, {0x82000010}, 0x82000000, 0x82000100)
        self.assertEqual(thunks, {0x82000040: 0x82000010})

    def test_backward_branch(self):
        img = image({0x82000020: 0x82000008, 0x82000008: b(0x82000008, 0x82000000)})
        thunks, _ = bt.find_thunks(img, BASE, {0x82000000}, 0x82000000, 0x82000100)
        self.assertEqual(thunks, {0x82000008: 0x82000000})

    def test_left_out_and_counted(self):
        img = image({
            0x82000020: 0x82000040, 0x82000040: b(0x82000040, 0x82000010, link=1),   # bl
            0x82000024: 0x82000044, 0x82000044: 0x38600000,                          # not a branch
            0x82000028: 0x82000048, 0x82000048: b(0x82000048, 0x82000080),           # target is no function
            0x8200002C: 0x82000010,                                                  # already a function
            0x82000030: 0x82000050, 0x82000050: b(0x82000050, 0x82000010, absolute=1),  # ba
        })
        thunks, skipped = bt.find_thunks(img, BASE, {0x82000010}, 0x82000000, 0x82000100)
        self.assertEqual(thunks, {})
        self.assertEqual(skipped['b with link or absolute'], 2)
        self.assertEqual(skipped['not an unconditional b'], 1)
        self.assertEqual(skipped['target is no function'], 1)
        self.assertEqual(skipped['already a function'], 1)

    def test_words_outside_the_code_range_or_unaligned_are_ignored(self):
        img = image({0x82000020: 0x82000041, 0x82000024: 0x90000000})
        thunks, skipped = bt.find_thunks(img, BASE, {0x82000010}, 0x82000000, 0x82000100)
        self.assertEqual((thunks, sum(skipped.values())), ({}, 0))

    def test_render_and_known_functions(self):
        names = bt.known_functions('\t{ 0x82210000, sub_82210000 },\n\t{ 0x82210008, rex_memcpy },\n')
        self.assertEqual(names, {0x82210000: 'sub_82210000', 0x82210008: 'rex_memcpy'})
        self.assertIn('RENUT_BRANCH_THUNK(0x82000040, sub_82000010)\n', bt.render({0x82000040: 0x82000010}))
        self.assertIn('RENUT_BRANCH_THUNK(0x82000040, rex_memcpy)\n', bt.render({0x82000040: 0x82210008}, names))


if __name__ == '__main__':
    unittest.main()
