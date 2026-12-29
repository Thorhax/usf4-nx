#!/usr/bin/env python3
"""Test of tools/port_natives.py (the SDK library natives ported from Project Gotham Racing 4 to Katamari).

    python tools/tests/port_natives_test.py

Synthetic function pairs and headers (no game data) for the address map and the porter, and a check of the ported headers
that are in the tree (app/src/cpu/hot/sdk/katamari_sdk_*.h, the hand.txt block, the stored map of
tools/tests/data/port_natives_pgr4_katamari_map.json).
"""
import glob
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.dirname(HERE))
import port_natives as pn  # noqa: E402

MAP_JSON = os.path.join(HERE, 'data', 'port_natives_pgr4_katamari_map.json')
SDK_DIR = os.path.join(ROOT, 'app', 'src', 'cpu', 'hot', 'sdk')
HAND = os.path.join(ROOT, 'app', 'src', 'cpu', 'hot', 'hand.txt')


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def ins(*rows):
    return [(r[0], r[1] if len(r) > 1 else '') for r in rows]


class AddressMap(unittest.TestCase):
    def test_calls_and_branches_pair(self):
        s = ins(('mflr', 'r12'), ('cmplwi', 'cr6,r3,0'), ('beq', 'cr6,0x82001040'), ('bl', '0x82003000'),
                ('li', 'r3,1'), ('blr',))
        t = ins(('mflr', 'r12'), ('cmplwi', 'cr6,r3,0'), ('beq', 'cr6,0x82A01040'), ('bl', '0x82A03000'),
                ('li', 'r3,1'), ('blr',))
        amap, exact, inexact = pn.build_map({'82001000': s}, {'82A01000': t}, [('82001000', '82A01000')])
        self.assertEqual(exact, [('82001000', '82A01000')])
        self.assertEqual(inexact, {})
        self.assertEqual(amap.to, {0x82001000: 0x82A01000, 0x82001040: 0x82A01040, 0x82003000: 0x82A03000})
        self.assertEqual(amap.conflicts, {})

    def test_lis_addi_pairs_as_a_whole(self):
        # source: 0x82A7 0000 - 0x1234 = 0x82A6EDCC; target: 0x82B1 0000 + 0x10 = 0x82B10010
        s = ins(('lis', 'r11,-32089'), ('addi', 'r3,r11,-4660'), ('bl', '0x82003000'), ('blr',))
        t = ins(('lis', 'r11,-32079'), ('addi', 'r3,r11,16'), ('bl', '0x82004000'), ('blr',))
        amap, exact, inexact = pn.build_map({'82001000': s}, {'82002000': t}, [('82001000', '82002000')])
        self.assertEqual(inexact, {})
        self.assertEqual(amap.to[0x82A6EDCC], 0x82B10010)
        self.assertEqual(amap.to[0x82003000], 0x82004000)
        self.assertNotIn(0x82A70000, amap.to)  # the lis alone is no address of its own

    def test_lis_plus_displacement_pairs(self):
        s = ins(('lis', 'r11,-32089'), ('lwz', 'r3,29128(r11)'), ('blr',))
        t = ins(('lis', 'r11,-32079'), ('lwz', 'r3,48(r11)'), ('blr',))
        amap, exact, inexact = pn.build_map({'82001000': s}, {'82002000': t}, [('82001000', '82002000')])
        self.assertEqual(inexact, {})
        self.assertEqual(amap.to[(0x82A7 << 16) + 29128], (0x82B1 << 16) + 48)

    def test_same_data_address_maps_to_itself(self):
        s = ins(('lis', 'r3,-32089'), ('addi', 'r3,r3,100'), ('bl', '0x82003000'), ('blr',))
        t = ins(('lis', 'r3,-32089'), ('addi', 'r3,r3,100'), ('bl', '0x82004000'), ('blr',))
        amap, exact, inexact = pn.build_map({'82001000': s}, {'82002000': t}, [('82001000', '82002000')])
        self.assertEqual(amap.to[(0x82A7 << 16) + 100], (0x82A7 << 16) + 100)

    def test_conflict_is_not_used(self):
        # two pairs call 0x82003000; one pair says 0x82A03000, the other 0x82A09000
        s1 = ins(('bl', '0x82003000'), ('blr',))
        t1 = ins(('bl', '0x82A03000'), ('blr',))
        s2 = ins(('li', 'r3,1'), ('bl', '0x82003000'), ('blr',))
        t2 = ins(('li', 'r3,1'), ('bl', '0x82A09000'), ('blr',))
        s3 = ins(('bl', '0x82005000'), ('blr',))
        t3 = ins(('bl', '0x82A05000'), ('blr',))
        amap, exact, inexact = pn.build_map({'82001000': s1, '82001100': s2, '82001200': s3},
                                            {'82A01000': t1, '82A01100': t2, '82A01200': t3},
                                            [('82001000', '82A01000'), ('82001100', '82A01100'),
                                             ('82001200', '82A01200')])
        self.assertNotIn(0x82003000, amap.to)
        self.assertEqual(amap.conflicts[0x82003000], {0x82A03000, 0x82A09000})
        self.assertEqual(amap.to[0x82005000], 0x82A05000)
        self.assertEqual(len(exact), 3)

    def test_not_exact_pairs_are_dropped(self):
        a = ins(('li', 'r3,1'), ('bl', '0x82003000'), ('blr',))
        for other in (ins(('li', 'r3,2'), ('bl', '0x82A03000'), ('blr',)),  # a constant differs
                      ins(('li', 'r4,1'), ('bl', '0x82A03000'), ('blr',)),  # a register differs
                      ins(('li', 'r3,1'), ('b', '0x82A03000'), ('blr',)),  # an instruction differs
                      ins(('li', 'r3,1'), ('bl', '0x82A03000'))):  # a length differs
            amap, exact, inexact = pn.build_map({'82001000': a}, {'82A01000': other}, [('82001000', '82A01000')])
            self.assertEqual(exact, [])
            self.assertIn(('82001000', '82A01000'), inexact)
            self.assertEqual(amap.to, {})

    def test_verify_pair_against_the_map(self):
        s = ins(('bl', '0x82003000'), ('blr',))
        t = ins(('bl', '0x82A03000'), ('blr',))
        amap, _, _ = pn.build_map({'82001000': s}, {'82A01000': t}, [('82001000', '82A01000')])
        self.assertEqual(pn.verify_pair(s, t, amap.to), '')
        wrong = dict(amap.to)
        wrong[0x82003000] = 0x82A04000
        self.assertNotEqual(pn.verify_pair(s, t, wrong), '')

    def test_small_functions_without_a_loop_are_left_out(self):
        getter = [('lwz', 'r11,48(r3)'), ('stw', 'r11,0(r4)'), ('li', 'r3,0'), ('blr', '')]
        self.assertIn('small (4', pn.small_problem(getter, 0x82531A08, 45))
        self.assertIsNone(pn.small_problem(getter, 0x82531A08, 0))
        self.assertIsNone(pn.small_problem(getter, 0x82531A08, 4))
        loop = [('lhz', 'r11,0(r3)'), ('addi', 'r3,r3,2'), ('cmplwi', 'cr6,r11,0'), ('bne', 'cr6,0x82531a08'), ('blr', '')]
        self.assertIsNone(pn.small_problem(loop, 0x82531A08, 45))
        forward = [('cmplwi', 'cr6,r3,0'), ('beq', 'cr6,0x82531a14'), ('bl', '0x82531000'), ('blr', '')]  # (a call further up is no loop)
        self.assertIn('small (4', pn.small_problem(forward, 0x82531A08, 45))

    def test_read_functions_stops_at_the_function_end(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'x_init.cpp'), 'w') as f:
                f.write('{ 0x82001000, sub_82001000 },\n')
            with open(os.path.join(d, 'x_recomp.0.cpp'), 'w') as f:
                f.write('DEFINE_REX_FUNC(sub_82001000) {\n\t// li r3,1\n\tr3.s64 = 1;\n\t// blr \n\treturn;\n}\n'
                        'static inline void inl_sub_82009000(PPCContext& c) {\n\t// li r3,2\n}\n')
            got = pn.read_functions(d, ['82001000'])
            self.assertEqual(got, {'82001000': [('li', 'r3,1'), ('blr', '')]})


SYNTH = '''#pragma once
#include <cstdint>
namespace banjo::hand {
namespace pgr4crt {
[[gnu::always_inline]] inline uint32_t R8(uint8_t* base, uint32_t a) { return base[a]; }
inline constexpr uint32_t kBad = 0x82A7FEF4u;
[[gnu::always_inline]] inline uint32_t UsesBad(uint32_t a) { return a + kBad; }
}  // namespace pgr4crt

// sub_82001000 mentions 82009999 in a comment
namespace n_82001000 {
template <class C, class S>
inline bool Native(PPCContext& ctx, uint8_t* base, S& s) {
  C::sub_82003000(ctx, base, s);
  return pgr4crt::R8(base, 0x82003000u) != 0;
}
}  // namespace n_82001000

namespace n_82001100 {
template <class S>
inline bool Native(PPCContext& ctx, uint8_t* base, S& s) { return pgr4crt::UsesBad(ctx.r3.u32) != 0; }
}  // namespace n_82001100

namespace n_82001200 {
template <class C, class S>
inline bool Native(PPCContext& ctx, uint8_t* base, S& s) { C::sub_82009999(ctx, base, s); return true; }
}  // namespace n_82001200

namespace n_82001300 {
template <class S>
inline bool Native(PPCContext& ctx, uint8_t* base, S& s) { return ::banjo::hand::n_82001200::Native<int>(ctx, base, s); }
}  // namespace n_82001300

namespace n_82001400 {
template <class S>
inline bool Native(PPCContext& ctx, uint8_t* base, S& s) { return true; }
}  // namespace n_82001400
}  // namespace banjo::hand
'''


class Porter(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'synth_natives.h')
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write(SYNTH)
        self.sdk = {0x82001000, 0x82001100, 0x82001200, 0x82001300, 0x82001400}
        self.hs = pn.HeaderSet([self.path], self.sdk)
        self.amap = {0x82001000: 0x82A01000, 0x82003000: 0x82A03000, 0x82001100: 0x82A01100, 0x82001200: 0x82A01200,
                     0x82001300: 0x82A01300, 0x82001400: 0x82A01400}

    def tearDown(self):
        self.dir.cleanup()

    def test_refuses_what_has_an_unmapped_address_and_what_uses_it(self):
        ported, refused = pn.decide_all(self.hs, self.sdk, self.amap)
        self.assertIn(0x82001000, ported)
        self.assertIn(0x82001400, ported)
        self.assertNotIn(0x82001100, ported)  # a helper with 0x82A7FEF4, which the map has not
        self.assertIn('82A7FEF4', refused[0x82001100])
        self.assertNotIn(0x82001200, ported)  # calls sub_82009999: unmapped
        self.assertIn('82009999', refused[0x82001200])
        self.assertNotIn(0x82001300, ported)  # names the refused native
        self.assertIn('n_82001200', refused[0x82001300])

    def test_ported_text_has_the_target_addresses_only(self):
        ported, refused = pn.decide_all(self.hs, self.sdk, self.amap)
        need = pn.needed_units(self.hs)
        text, mask, units = self.hs.files[self.path]
        out = pn.emit_units(self.hs, self.path, units, need, self.amap, ported, '// from %s')
        self.assertIn('namespace n_82A01000', out)
        self.assertIn('C::sub_82A03000(ctx, base, s)', out)
        self.assertIn('0x82A03000u', out)
        self.assertIn('namespace n_82A01400', out)
        self.assertNotIn('UsesBad', out)  # the unmapped helper is left out, nothing that used it is in
        self.assertNotIn('kBad', out)
        self.assertIn('R8', out)  # the helper that maps comes along once
        self.assertEqual(out.count('inline uint32_t R8'), 1)
        self.assertNotIn('82001000', out.replace('// from 82001000', ''))
        self.assertNotIn('82009999', out.replace('....', ''))  # the comment's unmapped address is cut
        for a in pn.addrs_in(pn.mask_text(out)):
            self.assertIn(a, set(self.amap.values()))

    def test_a_native_that_maps_to_a_missing_target_function_is_refused(self):
        ported, refused = pn.decide_all(self.hs, self.sdk, self.amap, dst_addrs={'82A03000'} - {'82A03000'},
                                        dst_names=set())
        self.assertNotIn(0x82001000, ported)
        self.assertIn('not a function of the target', refused[0x82001000])


def write_gen(d, funcs):
    """A tiny generated tree: {address: [(mnemonic, operands)]}."""
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'x_init.cpp'), 'w') as f:
        f.write(''.join('{ 0x%s, sub_%s },\n' % (a, a) for a in funcs))
    with open(os.path.join(d, 'x_recomp.0.cpp'), 'w') as f:
        for a, ins_ in funcs.items():
            f.write('DEFINE_REX_FUNC(sub_%s) {\n' % a)
            for m, o in ins_:
                f.write('\t// %s %s\n' % (m, o))
            f.write('}\n')


class Rules(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.src, self.dst = os.path.join(self.dir.name, 's'), os.path.join(self.dir.name, 'd')

    def tearDown(self):
        self.dir.cleanup()

    def args(self):
        import argparse
        return argparse.Namespace(src_gen=self.src, dst_gen=self.dst)

    def test_a_callee_that_is_not_the_same_code_refuses_the_native(self):
        caller_s = ins(('bl', '0x82002000'), ('blr',))
        caller_d = ins(('bl', '0x82A02000'), ('blr',))
        write_gen(self.src, {'82001000': caller_s, '82002000': ins(('li', 'r3,1'), ('blr',))})
        write_gen(self.dst, {'82A01000': caller_d, '82A02000': ins(('li', 'r3,2'), ('blr',))})
        why = pn.closure_problem(self.args(), '82001000', '82A01000', '', {})
        self.assertIn('call closure', why)
        self.assertIn('82002000', why)

    def test_an_exact_closure_passes_and_is_followed_through_tail_calls(self):
        write_gen(self.src, {'82001000': ins(('bl', '0x82002000'), ('blr',)),
                             '82002000': ins(('li', 'r3,1'), ('b', '0x82003000')),
                             '82003000': ins(('blr',))})
        write_gen(self.dst, {'82A01000': ins(('bl', '0x82A02000'), ('blr',)),
                             '82A02000': ins(('li', 'r3,1'), ('b', '0x82A03000')),
                             '82A03000': ins(('blr',))})
        cache = {}
        self.assertEqual(pn.closure_problem(self.args(), '82001000', '82A01000', '', cache), '')
        self.assertEqual([x for x, y in cache[('closure', '82001000')]], ['82001000', '82002000', '82003000'])
        # a tail callee that differs is found too
        write_gen(self.dst, {'82A01000': ins(('bl', '0x82A02000'), ('blr',)),
                             '82A02000': ins(('li', 'r3,1'), ('b', '0x82A03000')),
                             '82A03000': ins(('nop',), ('blr',))})
        self.assertIn('82003000', pn.closure_problem(self.args(), '82001000', '82A01000', '', {}))

    def test_frame_saves_the_native_does_not_write(self):
        fn = ins(('mflr', 'r12'), ('stw', 'r12,-8(r1)'), ('stwu', 'r1,-96(r1)'), ('blr',))
        write_gen(self.src, {'82001000': fn})
        write_gen(self.dst, {'82A01000': fn})
        cache = {}
        self.assertEqual(pn.closure_problem(self.args(), '82001000', '82A01000', '', cache), '')
        path = os.path.join(self.dir.name, 'h.h')
        for body, hand, expect in (('return true;', '82001000', 'does not write'),
                                   ('REX_DEAD_LR_SAVE(x); return true;', '82001000', ''),
                                   ('return true;', '82001000 inexact', '')):
            with open(path, 'w') as f:
                f.write('namespace banjo::hand {\nnamespace n_82001000 {\ntemplate <class S>\ninline bool Native(S& s) { %s }\n'
                        '}\n}\n' % body)
            hs = pn.HeaderSet([path], {0x82001000})
            got = pn.frame_problem(hs, 0x82001000, self.args(), pn.all_functions(self.src, cache)['82001000'], cache, hand)
            if expect:
                self.assertIn(expect, got)
            else:
                self.assertEqual(got, '')

    def test_a_native_without_frame_saves_is_not_held_to_the_rule(self):
        fn = ins(('li', 'r3,1'), ('blr',))
        write_gen(self.src, {'82001000': fn})
        self.assertFalse(pn.frame_stores(fn))


class Localized(unittest.TestCase):
    def run_port(self, src_lines, dst_text, amap, ported, target_of):
        import argparse
        with tempfile.TemporaryDirectory() as d:
            sp, dp = os.path.join(d, 's.txt'), os.path.join(d, 'd.txt')
            with open(sp, 'w') as f:
                f.write(src_lines)
            with open(dp, 'w') as f:
                f.write(dst_text)
            a = argparse.Namespace(src_localized=sp, dst_localized=dp)
            rep = pn.port_localized(a, ported, amap, target_of, {})
            with open(dp) as f:
                return rep, f.read()

    def test_options_remap_and_unmappable_option_is_refused(self):
        amap = {0x82001000: 0x82A01000, 0x82001100: 0x82A01100, 0x82001200: 0x82A01200, 0x82003000: 0x82A03000}
        tof = {0x82001000: 0x82A01000, 0x82001100: 0x82A01100, 0x82001200: 0x82A01200}
        src = ('82001000 native in front of its copy\n82001100 key=x closure=82003000 with an option\n'
               '82001200 member=82009999 unmappable\n')
        rep, out = self.run_port(src, '82A01000 already here\n', amap, {0x82001000, 0x82001100, 0x82001200}, tof)
        self.assertEqual(rep['added'], ['82A01100'])
        self.assertIn('82A01100 key=x closure=82A03000 with an option', out)
        self.assertIn('already lists', rep['skipped']['82001000'])  # the target's own line wins
        self.assertIn('82009999', rep['skipped']['82001200'])
        rep, out = self.run_port(src, '', amap, {0x82001200}, tof)
        self.assertIn('82009999', rep['skipped']['82001200'])
        self.assertNotIn('82A01200 ', out)

    def test_block_is_replaced_not_doubled(self):
        amap = {0x82001000: 0x82A01000}
        rep, out = self.run_port('82001000 x\n', '82A09999 own\n', amap, {0x82001000}, {0x82001000: 0x82A01000})
        rep2, out2 = self.run_port('82001000 x\n', out, amap, {0x82001000}, {0x82001000: 0x82A01000})
        self.assertEqual(out, out2)


class Tree(unittest.TestCase):
    """The ported headers in the tree."""

    @classmethod
    def setUpClass(cls):
        with open(MAP_JSON, encoding='utf-8') as f:
            cls.data = json.load(f)
        cls.src = {int(k, 16) for k in cls.data['map']}
        cls.dst = {int(v, 16) for v in cls.data['map'].values()}
        cls.headers = sorted(glob.glob(os.path.join(SDK_DIR, 'katamari_sdk_*.h')))

    def test_headers_exist(self):
        self.assertTrue(self.headers)
        self.assertTrue(os.path.isfile(os.path.join(SDK_DIR, 'katamari_sdk_natives.h')))

    def test_no_conflicting_address_is_in_the_map(self):
        for k in self.data['conflicts']:
            self.assertNotIn(k, self.data['map'])

    def test_no_source_game_address_is_left(self):
        pat = re.compile(r'(?<![0-9A-Za-z])(?:0[xX])?(8[0-9A-Fa-f]{7})(?![0-9A-Za-z])|(?<=_)(8[0-9A-Fa-f]{7})(?![0-9A-Za-z])'
                         r'|(?<=_S)(8[0-9A-Fa-f]{7})(?![0-9A-Za-z])')
        seen = 0
        for p in self.headers:
            with open(p, encoding='utf-8') as f:
                lines = f.read().splitlines()
            for n, line in enumerate(lines, 1):
                if 'port_natives.py' in line:  # the provenance comments name the source game's native
                    continue
                for m in pat.finditer(line):
                    a = int(m.group(1) or m.group(2) or m.group(3), 16)
                    seen += 1
                    if a in self.dst:
                        continue
                    # a constant that is no address of the image (an HRESULT such as 0x80004001) is not a guest address
                    self.assertFalse(0x82000000 <= a <= 0x82FFFFFF or a in self.src,
                                     '%s:%d: %08X is no address of a mapped pair' % (os.path.basename(p), n, a))
        self.assertGreater(seen, 100)

    def test_every_ported_native_has_its_target_pair_and_wrapper(self):
        umbrella = read(os.path.join(SDK_DIR, 'katamari_sdk_natives.h'))
        hand = read(HAND)
        block = re.search(r'# >>> katamari SDK natives.*?# <<< katamari SDK natives', hand, re.S).group(0)
        targets = set()
        for src, dst in self.data['ported_target'].items():
            targets.add(dst)
            self.assertEqual(self.data['map'][src], dst)
            self.assertIn('namespace n_S%s {' % dst, umbrella)
            self.assertIn('id=S%s' % dst, block)
            self.assertIn('[ported from PGR4 %s ' % src, block)
        self.assertEqual(len(targets), len(self.data['ported_target']))  # two sources never share a target
        for line in block.splitlines():
            body = line.split('#')[0]
            for a in re.findall(r'(?<![0-9A-Fa-f])82[0-9A-Fa-f]{6}(?![0-9A-Za-z])', body):
                self.assertIn(int(a, 16), self.dst, line)

    def test_localized_block_matches_the_map(self):
        text = read(os.path.join(os.path.dirname(HAND), 'localized.txt'))
        m = re.search(r'# >>> katamari SDK natives.*?# <<< katamari SDK natives', text, re.S)
        self.assertTrue(m)
        added = set(self.data['localized']['added'])
        lines = [l for l in m.group(0).splitlines() if l and not l.startswith('#')]
        self.assertEqual({l.split()[0] for l in lines}, added)
        ported_t = set(self.data['ported_target'].values())
        for l in lines:
            self.assertIn(l.split()[0], ported_t)
            for a in re.findall(r'(?<![0-9A-Fa-f])82[0-9A-Fa-f]{6}(?![0-9A-Za-z])', l.split('[ported from')[0]):
                self.assertIn(int(a, 16), self.dst, l)  # no source-game address
            src = re.search(r'\[ported from PGR4 ([0-9A-F]{8}) ', l).group(1)
            self.assertEqual(self.data['map'][src], l.split()[0])
        self.assertEqual(len(added) + len(self.data['localized']['skipped']), len(ported_t))

    def test_hand_txt_keeps_the_games_own_lines_first(self):
        all_lines = read(HAND).splitlines()
        block_at = next(i for i, l in enumerate(all_lines) if l.startswith('# >>> katamari SDK natives'))
        # ('# out ': a native kept in the headers and not used, port 2077)
        before = [m.group(1) for l in all_lines[:block_at] if (m := re.match(r'(?:# out )?([0-9A-F]{8}\b.*)', l))]
        self.assertEqual(len(before), 21)
        self.assertTrue(before[0].startswith('82759C98'))
        ported = {int(t, 16) for t in self.data['ported_target'].values()}
        own = {int(l.split()[0], 16) for l in before}
        self.assertFalse(ported & own)  # none of the game's own addresses is taken twice


if __name__ == '__main__':
    unittest.main()
