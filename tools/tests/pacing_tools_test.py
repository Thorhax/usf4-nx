"""Port 954 (hydro-thunder-nx 92606f50): the profile and pacing tools it brought, on made-up inputs.

  - pacing_windows.py: one line a window from a log's "frame pacing" and "[display]" lines, the totals, --first / --last;
  - startup_trace_reads.py: a made-up RXSTRC01 trace (the layout of sdk/src/filesystem/devices/startup_trace.cpp), its checksum, a
    corrupt one refused;
  - map_old_profile.py / translate_profile.py: an old "NRO" whose code sits 400 bytes later in the new one; the samples' offsets come
    out shifted by 400, a file that is no NRO is refused;
  - hook_arg_audit.py: compiles, and without the generated code stops with its message (when app/generated has it, only compiles);
  - banjo_display_sync_image_gaps: the key, its report text (which pacing_windows.py parses) and the counters' reset in display_sync.cpp.
Run: python tools/tests/pacing_tools_test.py
"""
import os
import random
import re
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = os.path.join(ROOT, 'tools')


def run(*args):
    return subprocess.run([sys.executable, '-I', *args], capture_output=True, text=True)


PACING = ('[renut] frame pacing (blur-nx, for 1 % lows), 10.0 s: @N@ game frames, mean 33.33 ms (30.00 fps); 1 % low 29.00 fps '
          '(the slowest 1 %: 34.50 ms), 0.1 % low 28.00 fps (35.70 ms); the 50th / 90th / 99th / 99.9th percentiles '
          '33.30 / 33.60 / @P99@ / 40.00 ms, the longest 41.00 ms; render thread busy: mean 6.00, 99th 9.00, longest 12.00 ms')
DISPLAY = ('[display] refresh 16.667 ms, 600 refreshes (300 with a new image); present -> display 5.0 ms (max 9.0), input -> '
           'display 52.5 ms (max 60.0), release -> display 3.0 ms; refreshes between ready images (1 / 2 / 3 / 4+) %d / %d / %d / %d')


def pacing(n, p99):
    return PACING.replace('@N@', str(n)).replace('@P99@', p99)


class PacingWindows(unittest.TestCase):
    def test_windows_and_totals(self):
        lines = [pacing(300, '36.00'), DISPLAY % (2, 290, 8, 0),
                 pacing(300, '45.00'), DISPLAY % (5, 280, 14, 1),
                 pacing(300, '33.60')]  # a window with no [display] line
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'net.log')
            with open(p, 'w') as f:
                f.write('\n'.join(lines) + '\n')
            r = run(os.path.join(TOOLS, 'pacing_windows.py'), p)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('2/290/8/0', r.stdout)
            self.assertIn('5/280/14/1', r.stdout)
            self.assertIn('36.00', r.stdout)
            self.assertIn('7/570/22/1', r.stdout)  # the total of the two windows with counts
            r = run(os.path.join(TOOLS, 'pacing_windows.py'), '--first', '2', '--last', '2', p)
            self.assertIn('5/280/14/1', r.stdout)
            self.assertNotIn('2/290/8/0', r.stdout)


def fnv(data):
    h = 1469598103934665603
    for b in data:
        h = ((h ^ b) * 1099511628211) & ((1 << 64) - 1)
    return h


def make_trace(files, events, corrupt=False):
    out = bytearray(struct.pack('<8sIIII', b'RXSTRC01', 1, len(files), len(events), 0))
    for name, size in files:
        out += struct.pack('<H', len(name)) + name.encode() + struct.pack('<QQ', size, 0)
    for kind, f, off, ln, us in events:
        out += struct.pack('<BxHIQII', kind, 0, f, off, ln, us)
    out += struct.pack('<Q', fnv(out) ^ (1 if corrupt else 0))
    return bytes(out)


class StartupTrace(unittest.TestCase):
    def test_reads(self):
        t = make_trace([('a.bin', 1 << 20), ('b.dat', 4096)],
                       [(1, 0, 0, 0, 10), (0, 0, 0, 4096, 20), (0, 0, 4096, 4096, 30), (0, 1, 0, 100, 40)])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 't.bin')
            open(p, 'wb').write(t)
            r = run(os.path.join(TOOLS, 'startup_trace_reads.py'), p)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('a.bin', r.stdout)
            self.assertIn('b.dat', r.stdout)
            open(p, 'wb').write(make_trace([('a.bin', 10)], [(0, 0, 0, 4, 1)], corrupt=True))
            r = run(os.path.join(TOOLS, 'startup_trace_reads.py'), p)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('checksum', r.stderr)

    def test_layout_is_the_sdks(self):
        src = open(os.path.join(ROOT, 'sdk', 'src', 'filesystem', 'devices', 'startup_trace.cpp'), encoding='utf-8').read()
        self.assertIn('char     magic[8]  = "RXSTRC01"', src)
        self.assertIn('event_count x 24 bytes', src)
        self.assertEqual(struct.calcsize('<BxHIQII'), 24)


def fake_nro(words, size=None):
    code = b''.join(struct.pack('<I', w) for w in words)
    head = bytearray(0x100)
    head[0x10:0x14] = b'NRO0'
    struct.pack_into('<I', head, 0x24, (size if size is not None else len(head) + len(code)))
    return bytes(head) + code


class MapProfile(unittest.TestCase):
    def test_shift(self):
        rnd = random.Random(7)
        old = [rnd.getrandbits(32) | 0x80000000 for _ in range(600)]  # none of them a branch, an ADR, a load: unmasked
        old = [w & ~0x1F000000 | 0xA0000000 for w in old]
        new = [rnd.getrandbits(32) | 0xA0000000 for _ in range(100)] + old  # the old code, 100 words (400 bytes) later
        with tempfile.TemporaryDirectory() as d:
            po, pn, log, out = (os.path.join(d, n) for n in ('old.nro', 'new.nro', 'log.txt', 'out.txt'))
            # the NRO's text starts at the header's end here: offsets are into the text as text() cuts it (from 0)
            open(po, 'wb').write(fake_nro(old, size=0x100 + 4 * len(old)))
            open(pn, 'wb').write(fake_nro(new, size=0x100 + 4 * len(new)))
            # offsets in the sampled lines are into the cut text, which includes the 0x100 header's 64 zero words
            at = 0x100 + 4 * 300
            open(log, 'w').write('[cpu profile] 30.0 s, module base 0x0\n  thread main: 10 samples\n   50.0%% +0x%x x5\n' % at)
            r = run(os.path.join(TOOLS, 'translate_profile.py'), po, pn, log, out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('samples kept 5, dropped 0', r.stdout)
            self.assertIn('image+0x%x x5' % (at + 400), open(out).read())
            # not an NRO
            open(po, 'wb').write(b'\0' * 0x200)
            r = run(os.path.join(TOOLS, 'translate_profile.py'), po, pn, log, out)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('not an NRO', r.stderr)
            r = run(os.path.join(TOOLS, 'translate_profile.py'))
            self.assertNotEqual(r.returncode, 0)  # the usage, not a traceback of an unpacking


class HookAudit(unittest.TestCase):
    def test_compiles_and_guards(self):
        path = os.path.join(TOOLS, 'hook_arg_audit.py')
        compile(open(path, encoding='utf-8').read(), path, 'exec')
        gen = os.path.join(ROOT, 'app', 'generated')
        if not any(n.startswith('renut_recomp.') for n in (os.listdir(gen) if os.path.isdir(gen) else [])):
            r = run(path)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('no app/generated/renut_recomp', r.stderr)


class Wiring(unittest.TestCase):
    def test_display_sync(self):
        t = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'display_sync.cpp'), encoding='utf-8', newline='').read().replace('\r\n', '\n')
        self.assertIn('REXCVAR_DEFINE_BOOL(banjo_display_sync_image_gaps, true,', t)
        self.assertIn('refreshes between ready images (1 / 2 / 3 / 4+) {} / {} / {} / {}', t)
        self.assertIn('for (uint64_t &count : g_image_gaps)', t)
        # the bucket index never leaves the array: at least 1, at most 4
        self.assertIn('std::min<uint64_t>(refresh - g_previous_image_refresh, 4) - 1', t)
        self.assertIn('refresh > g_previous_image_refresh', t)
        tools = open(os.path.join(TOOLS, 'pacing_windows.py'), encoding='utf-8').read()
        self.assertIn('refreshes between ready images \\(1 / 2 / 3 / 4\\+\\)', tools)

    def test_pacing_only(self):
        t = open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'banjo_renut_tuning.cpp'), encoding='utf-8', newline='').read().replace('\r\n', '\n')
        self.assertIn('REXCVAR_DEFINE_BOOL(renut_report_pacing_only, false,', t)
        a = t.index('static const bool pacing_only')
        self.assertIn('g_stats.last_report = now;\n    return;', t[a:a + 500])  # the next report is a whole interval away


if __name__ == '__main__':
    unittest.main()
