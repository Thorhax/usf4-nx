#!/usr/bin/env python3
"""Ports 1151 and 1152: the PowerPC instruction tests on this computer (tools/ppc_tests/build_ppc_tests.py --host).

  1. the test template's memory macros are the game's (sdk/resources/templates: test/ppc_config_h.inja and
     codegen/pch_h.inja): a macro the generator writes and the tests do not define is a build that stops;
  2. gen_spec_cases.py's reference functions, on values worked out by hand or by the host's own arithmetic;
  3. with a code generator (sdk/out/win-amd64/rexglue, or REXGLUE) and clang++: the cases computed from the
     architecture and this project's own through the generator with every accuracy key on, in the x64 and in the AArch64
     forms of the helpers. Everything passes except ACCEPTED (nothing is fetched; about a minute and a half).

  python tools/tests/ppc_tests_host_test.py [--no-build]
"""
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, 'tools', 'ppc_tests', 'build_ppc_tests.py')
sys.path.insert(0, os.path.dirname(SCRIPT))
import gen_spec_cases as spec  # noqa: E402

# What the raw generated code computes differently from the architecture with every key on, and why that stands.
ACCEPTED = (
    # Rounded twice (double, then single): tools/fma_single.py makes them one rounding in the game's code afterwards.
    r'spec_fpu\.test_fn?m(add|sub)s_halfway_\d+$',
    # An lfs or stfs alone goes through a host conversion, which quiets a signalling NaN; an lfs + stfs pair keeps the bits.
    r'spec_memory\.test_(lfs|lfsu|lfsux|stfs|stfsu)_1[12]$',
)
bad = []


def macros(template):
    text = open(os.path.join(ROOT, 'sdk', 'resources', 'templates', *template), encoding='utf-8').read()
    text = text.replace('\\\n', ' ')
    return [' '.join(l.split()) for l in text.split('\n')
            if re.match(r'#define REX_(LOAD|STORE|ADDR|PREFETCH|RAW_ADDR)', l)]  # not REX_MM_*: no device registers


def templates():
    game, test = macros(('codegen', 'pch_h.inja')), macros(('test', 'ppc_config_h.inja'))
    if len(game) < 20:
        bad.append('the templates changed: %d macros found' % len(game))
    for m in game:
        if game.count(m) != test.count(m):
            bad.append('test/ppc_config_h.inja lacks: ' + m[:110])


def references():
    checks = [
        (spec.rotl32(0x80000001, 1), 3), (spec.rotl64(0x8000000000000001, 4), 0x18),
        (spec.mask64(32, 63), 0xFFFFFFFF), (spec.mask64(60, 3), 0xF00000000000000F),
        (spec.s32(0xFFFFFFFF), -1), (spec.s64(1 << 63), -(1 << 63)),
        # lfs: 1.0, the smallest denormal, a signalling NaN (its bits kept).
        (spec.widen(0x3F800000), 0x3FF0000000000000), (spec.widen(1), 0x36A0000000000000),
        (spec.widen(0x7F800001), 0x7FF0000020000000),
    ]
    rng = random.Random(7)
    for _ in range(3000):  # one rounding: the host's double add, multiply and divide are the reference
        a, b = (rng.uniform(-1, 1) * 2.0 ** rng.randint(-40, 40) for _ in range(2))
        x, y = spec.d2b(a), spec.d2b(b)
        checks += [(spec.f_add(x, y, False), spec.d2b(a + b)), (spec.f_mul(x, y, False), spec.d2b(a * b)),
                   (spec.f_div(x, y, False), spec.d2b(a / b))]
        s = struct.unpack('<f', struct.pack('<f', a + b))[0]
        if spec.f_add(x, y, True) != spec.d2b(s) and spec.d2b(a + b) & 0x1FFFFFFF != 0x10000000:
            bad.append('f_add single %r %r' % (a, b))
    for i, (got, want) in enumerate(checks):
        if got != want:
            bad.append('reference %d: %x, not %x' % (i, got, want))


def run():
    exe = os.environ.get('REXGLUE') or os.path.join(ROOT, 'sdk', 'out', 'win-amd64',
                                                   'rexglue' + ('.exe' if os.name == 'nt' else ''))
    msys = 'C:/devkitPro/msys2/clang64/bin'
    if os.path.isdir(msys):
        os.environ['PATH'] = msys + os.pathsep + os.environ['PATH']
    if not os.path.isfile(exe) or not shutil.which('clang++'):
        print('no code generator or no clang++: the generated code was not run')
        return
    out = tempfile.mkdtemp(prefix='ppc_tests_')
    try:
        for more, log in (([], 'renut_ppc_tests.txt'), (['--neon'], 'renut_ppc_tests_neon.txt')):
            r = subprocess.run([sys.executable, SCRIPT, '--host', '--no-xenia', '--exact', '--rexglue', exe, '--out', out]
                               + more, capture_output=True, text=True)
            path = os.path.join(out, log)
            m = re.search(r'(\d+) tests run: (\d+) passed', r.stdout)
            if not os.path.isfile(path) or not m or int(m.group(1)) < 10000:
                bad.append('the tests did not run: ' + (r.stdout + r.stderr)[-1500:])
                return
            failed = {l.split(':')[0][5:] for l in open(path) if l.startswith('FAIL ')}
            new = sorted(f for f in failed if not any(re.match(a, f) for a in ACCEPTED))
            print('%s: %s; %d accepted differences' % (log, m.group(0), len(failed) - len(new)))
            bad.extend('%s: %s' % (log, f) for f in new[:20])
    finally:
        shutil.rmtree(out, ignore_errors=True)


if __name__ == '__main__':
    templates()
    references()
    if '--no-build' not in sys.argv:
        run()
    print('\n'.join(bad) if bad else 'ppc_tests_host_test: ok')
    sys.exit(1 if bad else 0)
