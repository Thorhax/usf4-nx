#!/usr/bin/env python3
"""Port 611: test of tools/acted_census.py on synthetic log lines in the formats the engine prints (no game data).

    python tools/tests/acted_census_test.py
"""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import acted_census as ac  # noqa: E402

P = '[2026-12-08 10:00:00.000] [info] [core] [t1] '
# render/draw.cpp ActedCensusReport's forms (the first as a deko3d run prints it, the second as a PC run does).
LIVE = P + ('[census] acted since the start (tools/acted_census.py): renut_edram_stencil 0 (0 skipped, 0 depth-only '
            'stencil draws); sasrt_gpu_skip_cull_both 0 (0 cull-both pipelines)')
PC = P + ('[census] acted since the start (tools/acted_census.py): renut_edram_stencil off (not deko3d); '
          'sasrt_gpu_skip_cull_both 0 (12 cull-both pipelines)')
ACTED = P + ('[census] acted since the start (tools/acted_census.py): renut_edram_stencil 48 (2 skipped, 60 depth-only '
             'stencil draws); sasrt_gpu_skip_cull_both 1500 (3 cull-both pipelines)')
SKIPPED_ONLY = P + ('[census] acted since the start (tools/acted_census.py): renut_edram_stencil 0 (5 skipped, 9 '
                    'depth-only stencil draws); sasrt_gpu_skip_cull_both off (key off)')
# Before port 611 (sasrt_gpu_round.cpp UntestedReport, draw.cpp EsReport and its first lines, the deko3d report).
UNTESTED = P + ('[renut] untested GPU rows (port 82; sasrt-nx\'s rows 1, 2 and 4), since the start: 378 no-op stencil '
                'pipelines built off (sasrt_gpu_stencil_noop), 0 depth marks dropped (sasrt_gpu_precise_stencil_write, '
                'deko3d), 0 cull-both pipelines (banjo_renut_cull_both), {} cull-both draws skipped '
                '(sasrt_gpu_skip_cull_both{}; 0 in the last 10 s)')
DEKO3D = P + '[renut] deko3d: 12 pipelines'
ES_TAKEN = P + '[estencil] depth 1A2B3000 (1280x720) at EDRAM 000: stencil taken from colour 1A2C0000\'s red'
ES_10S = P + '[estencil] 10 s: 7 stencils taken from the colour over their EDRAM, 1 skipped (renut_edram_stencil)'


class ParseLog(unittest.TestCase):
    def test_live_zero(self):
        seen = ac.read_log([LIVE])
        self.assertEqual((seen['renut_edram_stencil'].n, seen['renut_edram_stencil'].off), (0, None))
        self.assertEqual(seen['sasrt_gpu_skip_cull_both'].n, 0)

    def test_off_reason(self):
        seen = ac.read_log([PC])
        self.assertEqual(seen['renut_edram_stencil'].off, 'not deko3d')
        self.assertEqual(seen['sasrt_gpu_skip_cull_both'].n, 0)

    def test_last_line_wins(self):  # totals since the start: the last line is the log's
        seen = ac.read_log([LIVE, ACTED])
        self.assertEqual(seen['renut_edram_stencil'].n, 48)
        self.assertEqual(seen['renut_edram_stencil'].skipped, 2)
        self.assertEqual(seen['sasrt_gpu_skip_cull_both'].n, 1500)

    def test_census_line_beats_old_lines(self):
        seen = ac.read_log([UNTESTED.format(9, ''), ES_TAKEN, LIVE])
        self.assertEqual(seen['sasrt_gpu_skip_cull_both'].n, 0)
        self.assertEqual(seen['renut_edram_stencil'].n, 0)

    def test_old_log(self):
        seen = ac.read_log([DEKO3D, UNTESTED.format(0, ''), UNTESTED.format(4, '')])
        self.assertEqual(seen['sasrt_gpu_skip_cull_both'].n, 4)
        self.assertTrue(seen['renut_edram_stencil'].assumed)
        self.assertEqual(seen['renut_edram_stencil'].n, 0)
        seen = ac.read_log([UNTESTED.format(0, ' off')])
        self.assertEqual(seen['sasrt_gpu_skip_cull_both'].off, 'key off')
        self.assertNotIn('renut_edram_stencil', seen)  # not deko3d: nothing known

    def test_old_estencil(self):
        self.assertEqual(ac.read_log([ES_TAKEN])['renut_edram_stencil'].n, 1)
        seen = ac.read_log([ES_10S, ES_10S])['renut_edram_stencil']
        self.assertEqual((seen.n, seen.skipped), (14, 2))

    def test_bad_entries_left_out(self):
        seen = ac.parse_entries('renut_edram_stencil many; sasrt_gpu_skip_cull_both 3')
        self.assertEqual(list(seen), ['sasrt_gpu_skip_cull_both'])

    def test_not_a_renut_log(self):
        self.assertEqual(ac.read_log(['hello', P + '[renut] something else']), {})


class Verdicts(unittest.TestCase):
    def keys(self, *logs):
        return ac.summarise([(f'log{i}', ac.read_log(lines)) for i, lines in enumerate(logs)])

    def test_never_acted(self):
        k = self.keys([LIVE], [LIVE], [PC])
        word, text = ac.verdict('renut_edram_stencil', k['renut_edram_stencil'])
        self.assertEqual(word, 'NEVER ACTED')
        self.assertIn('never acted in 2 logs', text)
        self.assertIn('renut_edram_stencil = false', text)
        word, text = ac.verdict('sasrt_gpu_skip_cull_both', k['sasrt_gpu_skip_cull_both'])
        self.assertEqual(word, 'NEVER ACTED')
        self.assertIn('3 logs', text)

    def test_one_log_acted_keeps_it(self):
        k = self.keys([LIVE], [ACTED], [LIVE])
        word, text = ac.verdict('renut_edram_stencil', k['renut_edram_stencil'])
        self.assertEqual(word, 'ACTED')
        self.assertIn('1 of 3 logs', text)

    def test_skipped_warns(self):
        k = self.keys([SKIPPED_ONLY], [LIVE])
        word, text = ac.verdict('renut_edram_stencil', k['renut_edram_stencil'])
        self.assertEqual(word, 'NEVER ACTED')
        self.assertIn('came up 5 times', text)

    def test_no_evidence(self):
        k = self.keys([PC], [PC])
        word, text = ac.verdict('renut_edram_stencil', k['renut_edram_stencil'])
        self.assertEqual(word, 'NO EVIDENCE')
        self.assertIn('2 not deko3d', text)

    def test_assumed_noted(self):
        k = self.keys([DEKO3D, UNTESTED.format(0, '')], [LIVE])
        self.assertIn('1 of them older than port 611', ac.verdict('renut_edram_stencil', k['renut_edram_stencil'])[1])


class Main(unittest.TestCase):
    def test_folder(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'run2'))
            for name, lines in (('renut_001.log', [LIVE]), (os.path.join('run2', 'renut_001.log'), [PC]),
                                ('other.txt', [ACTED]), ('empty.log', ['nothing'])):
                with open(os.path.join(d, name), 'w', encoding='utf-8') as f:
                    f.write('\n'.join(lines) + '\n')
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(ac.main([d]), 0)
            text = out.getvalue()
            self.assertIn('2 logs with a census line, 1 without', text)  # other.txt is not a .log
            self.assertIn('renut_edram_stencil: NEVER ACTED: never acted in 1 logs', text)
            self.assertIn('sasrt_gpu_skip_cull_both: NEVER ACTED: never acted in 2 logs', text)

    def test_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(ac.main([d]), 1)


if __name__ == '__main__':
    unittest.main()
