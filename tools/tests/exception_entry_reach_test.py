#!/usr/bin/env python3
"""renut-ultimate port 738 (pgr4-nx, 2026-12-12): libnx's crt0 reaches __libnx_exception_entry with a plain `b`
(range 128 MB). In a bigger binary the linker put a veneer in between (adrp x16 / add x16 / br x16) and every handled
exception came back with x16 overwritten. The SDK now puts the entry in .text.unlikely.rex_exception_entry, which
libnx's switch.ld places right after crt0, and leaves it with an inline `svc 0x28`.

  python tools/tests/exception_entry_reach_test.py            the source checks
  python tools/tests/exception_entry_reach_test.py ELF [ELF]  and each built ELF: _start at 0, the entry within reach of
                                                              crt0's b, no veneer symbol for it
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DKP = os.environ.get('DEVKITPRO', '')
if not os.path.isdir(DKP):  # Git Bash gives /opt/devkitpro
    DKP = 'C:/devkitPro'
NM = os.path.join(DKP, 'devkitA64', 'bin', 'aarch64-none-elf-nm')
FAILS = []


def check(cond, what):
    if not cond:
        FAILS.append(what)


src = open(os.path.join(ROOT, 'sdk/src/core/exception_handler_switch.cpp'), encoding='utf-8').read()
check('.pushsection .text.unlikely.rex_exception_entry, \\"ax\\", %progbits' in src,
      'the entry is in its own .text.unlikely section')
check('".popsection\\n"' in src, 'the section is closed after RexExceptionReturnEntry')
check('"    svc  0x28\\n"' in src and 'bl   svcReturnFromException' not in src,
      'the way out is the svc itself, not a bl')
check('.text.unlikely' in open(os.path.join(DKP, 'libnx', 'switch.ld'), encoding='utf-8').read(), "libnx's switch.ld still groups .text.unlikely")

for elf in sys.argv[1:]:
    out = subprocess.run([NM, elf], capture_output=True, text=True).stdout
    syms = {}
    veneers = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 3:
            syms[parts[2]] = int(parts[0], 16)
            if '__libnx_exception_entry' in parts[2] and 'veneer' in parts[2]:
                veneers.append(parts[2])
    start, entry = syms.get('_start'), syms.get('__libnx_exception_entry')
    check(start == 0, f'{elf}: _start at {start!r}, not 0')
    check(entry is not None and entry < (128 << 20) - 0x1000,
          f'{elf}: __libnx_exception_entry at {entry!r}, out of reach of crt0\'s b')
    check(not veneers, f'{elf}: veneers {veneers}')
    if entry is not None:
        print(f'{elf}: _start 0x{start or 0:x}, __libnx_exception_entry 0x{entry:x} ({entry / 1048576:.2f} MB)')

if FAILS:
    print('FAIL')
    for f in FAILS:
        print('  ' + f)
    sys.exit(1)
print('OK: the exception entry next to crt0, out by its own svc')
