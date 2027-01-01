#!/usr/bin/env python3
"""Port 1483: app/src/blur_small_alloc.cpp finds the thread's own memory as libnx's __aarch64_read_tp does, without the call: the word at 0x1F8 of
the region tpidrro_el0 names. This reads the function out of the installed libnx: a libnx that keeps it elsewhere fails here, not on the console.

    python tools/tests/small_alloc_tp_test.py
"""
import os, re, subprocess, sys

DKP = os.environ.get('DEVKITPRO_WIN') or 'C:/devkitPro'
LIB = DKP + '/libnx/lib/libnx.a'
OBJDUMP = DKP + '/devkitA64/bin/aarch64-none-elf-objdump' + ('.exe' if os.name == 'nt' else '')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    src = open(os.path.join(ROOT, 'app', 'src', 'blur_small_alloc.cpp'), encoding='utf-8').read()
    used = re.search(r'region \+ (0x[0-9A-Fa-f]+)\)', src)
    if not used or 'mrs %0, tpidrro_el0' not in src:
        print('FAIL: the allocator no longer reads the thread region itself: this test has nothing to hold it against')
        return 1
    if not (os.path.exists(LIB) and os.path.exists(OBJDUMP)):
        print('small_alloc_tp_test: no devkitA64 and libnx here: skipped')
        return 0
    text = subprocess.run([OBJDUMP, '-d', '--no-show-raw-insn', LIB], capture_output=True, text=True, errors='replace').stdout
    m = re.search(r'<__aarch64_read_tp>:\n((?:\s+[0-9a-f]+:.*\n)+)', text)
    if not m:
        print('FAIL: no __aarch64_read_tp in', LIB)
        return 1
    code = [re.sub(r'\s+', ' ', l.split(':', 1)[1].split('//')[0]).strip() for l in m.group(1).strip().split('\n')][:3]
    want = ['mrs x0, tpidrro_el0', 'ldr x0, [x0, #%d]' % int(used.group(1), 16), 'ret']
    print('libnx:', '; '.join(code))
    if code != want:
        print('FAIL: the allocator reads', '; '.join(want))
        return 1
    print('small_alloc_tp_test: OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
