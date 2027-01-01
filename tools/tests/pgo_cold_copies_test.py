"""Game-code idea 25 (tools/pgo_cold_copies.py, app/src/cpu/banjo_hot_guest.h): a copy hot/banjo_hot_cold.h names gets
no hot declaration, every other copy keeps it. Preprocesses the header's own macro lines with devkitA64's g++ when it
is installed (skipped otherwise).

    python tools/tests/pgo_cold_copies_test.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GXX = next((p for p in (os.path.join(os.environ.get('DEVKITPRO', ''), 'devkitA64', 'bin', 'aarch64-none-elf-g++.exe'),
                        'C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe') if os.path.isfile(p)), None)


def main():
    text = open(os.path.join(ROOT, 'app', 'src', 'cpu', 'banjo_hot_guest.h'), encoding='utf-8').read()
    macros = [l for l in text.split('\n') if re.match(r'#define (RENUT_COLD_|BANJO_HOT_COPY_SECTION\(SYM\) RENUT)', l)]
    if len(macros) != 9:
        sys.exit('FAIL: the probe macros changed (%d lines)' % len(macros))
    if '#include "hot/banjo_hot_cold.h"' not in text:
        sys.exit('FAIL: banjo_hot_guest.h does not include hot/banjo_hot_cold.h')
    tool = open(os.path.join(ROOT, 'tools', 'pgo_cold_copies.py'), encoding='utf-8').read()
    if "'#define RENUT_COLD_%s RENUT_COLD_PROBE()\\n'" not in tool:
        sys.exit('FAIL: tools/pgo_cold_copies.py writes another form')
    if not GXX:
        print('pgo_cold_copies_test: OK (forms only: no devkitA64 g++)')
        return
    d = tempfile.mkdtemp()
    try:
        src = os.path.join(d, 't.cpp')
        open(src, 'w').write('#define REX_FUNC(x) void x(int& ctx, unsigned char* base)\n'
                             '#define RENUT_COLD_sub_82210FC0 RENUT_COLD_PROBE()\n' + '\n'.join(macros) + '\n'
                             'BANJO_HOT_COPY_SECTION(sub_82210FC0)\nBANJO_HOT_COPY_SECTION(sub_82288400)\n')
        out = subprocess.run([GXX, '-E', '-P', src], capture_output=True, text=True, check=True).stdout
    finally:
        shutil.rmtree(d, ignore_errors=True)
    lines = [l.strip() for l in out.split('\n') if l.strip()]
    want = ['extern "C" __attribute__((hot)) void sub_82288400(int& ctx, unsigned char* base);']
    if lines != want:
        sys.exit('FAIL: preprocessed to %s' % lines)
    print('pgo_cold_copies_test: OK')


if __name__ == '__main__':
    main()
