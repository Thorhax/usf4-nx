#!/usr/bin/env python3
"""Port 983: tools/emu_toml_check.py (the test toml run_ryujinx.ps1 puts on the emulator's SD).
  - a key with an underscore inside [input_p1] / [input_p2] is found (the buttons a, lb, start are not); a top-level one is not;
  - the tool refuses such a toml (exit 5) and writes nothing; RENUT_EMU_TOML_CHECK=0 lets it through;
  - prepare(): renut_prefetch_selftest = false above the first table when the toml does not set it; a toml that sets it
    (true) keeps its value; one set inside an input table does not count as set; RENUT_EMU_PREFETCH_SELFTEST_OFF=0 adds nothing;
  - tools/run_ryujinx.ps1 calls the tool and copies its output, not the test toml itself.
  python tools/tests/emu_toml_check_test.py
"""
import os
import subprocess
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import emu_toml_check as e  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


GOOD = 'log_level = "info"\nbanjo_cpu_verify = true\n\n[input_p1]\na = "A"\nlb = "L"\nstart = "PLUS"\n\n[input_p2]\nb = "B"\n'
BAD = GOOD + 'banjo_cpu_native_off_ranges = "82100000-821FFFFF"\n'
check(e.misplaced(GOOD) == [], 'buttons and top-level keys are fine')
check(e.misplaced(BAD) == [('input_p2', 'banjo_cpu_native_off_ranges')], f'a key after [input_p2] found ({e.misplaced(BAD)})')

for k in ('RENUT_EMU_TOML_CHECK', 'RENUT_EMU_PREFETCH_SELFTEST_OFF'):
    os.environ.pop(k, None)
p = e.prepare(GOOD)
check('renut_prefetch_selftest = false' in p and p.index('renut_prefetch_selftest') < p.index('[input_p1]'),
      'the self-test off, above the first table')
check(e.misplaced(p) == [], 'the prepared toml has nothing misplaced')
mine = 'renut_prefetch_selftest = true\n' + GOOD
check(e.prepare(mine) == mine, 'a toml that sets the key keeps it')
inside = GOOD.replace('[input_p2]\n', '[input_p2]\nrenut_prefetch_selftest = true\n')
check('renut_prefetch_selftest = false' in e.prepare(inside).split('[input_p1]')[0], 'a key inside a table does not count as set')
os.environ['RENUT_EMU_PREFETCH_SELFTEST_OFF'] = '0'
check(e.prepare(GOOD) == GOOD, 'RENUT_EMU_PREFETCH_SELFTEST_OFF=0: nothing added')
os.environ.pop('RENUT_EMU_PREFETCH_SELFTEST_OFF')

d = tempfile.mkdtemp(prefix='emu_toml_')
src, dst = os.path.join(d, 'bad.toml'), os.path.join(d, 'out.toml')
open(src, 'w').write(BAD)
r = subprocess.run([sys.executable, os.path.join(TOOLS, 'emu_toml_check.py'), src, dst], capture_output=True, text=True)
check(r.returncode == 5 and not os.path.exists(dst) and 'banjo_cpu_native_off_ranges' in r.stdout, 'a misplaced key refused, nothing written')
r = subprocess.run([sys.executable, os.path.join(TOOLS, 'emu_toml_check.py'), src, dst], capture_output=True, text=True,
                   env=dict(os.environ, RENUT_EMU_TOML_CHECK='0'))
check(r.returncode == 0 and os.path.exists(dst), 'RENUT_EMU_TOML_CHECK=0 lets it through')

# Port 1158 (Street12-NX): a toml with a byte order mark: its first key is still that key.
open(src, 'w', encoding='utf-8-sig').write(mine)
subprocess.run([sys.executable, os.path.join(TOOLS, 'emu_toml_check.py'), src, dst], capture_output=True)
check(open(dst, encoding='utf-8').read() == mine, 'a byte order mark does not hide the first key')

ps = open(os.path.join(TOOLS, 'run_ryujinx.ps1'), encoding='utf-8').read()
check('emu_toml_check.py' in ps and 'Copy-Item $checkedToml $sdToml' in ps and 'Copy-Item $Toml $sdToml' not in ps,
      'run_ryujinx.ps1 checks the toml and copies the checked one')

print('emu_toml_check_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
