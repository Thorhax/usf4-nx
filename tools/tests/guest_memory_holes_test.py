"""Ports 990, 993, 1300 and 1301: builds and runs guest_memory_holes_test.cpp on the PC, with the real sdk/src/core/guest_memory_switch.cpp in it, and
checks that the exception handler uses the answers. --old: the key off (its failures are expected; exit code 0 when the
endless faults show). Needs a host C++ compiler (CXX, or clang++/g++); skipped without.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
CORE = ROOT / 'sdk/src/core'


def main():
    old = '--old' in sys.argv
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe', r'C:\Program Files\LLVM\bin\clang++.exe') if os.path.exists(p)), None)
    handler = (CORE / 'exception_handler_switch.cpp').read_text('utf-8')
    body = handler[handler.index('[[noreturn]] void HandleSwitchException'):]
    assert body.count('RexGmFaultInResult(far, &map_failure)') == 2 and 'RexGmFaultIn(far)' not in body
    assert body.count('ServeRefusedFault(ctx, far, map_failure);') == 2
    assert 'uint32_t __nx_exception_ignoredebug = 1;' in handler  # port 991
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    src = (CORE / 'guest_memory_switch.cpp').read_text('utf-8')
    start = src.index('#if defined(__SWITCH__)') + len('#if defined(__SWITCH__)')
    end = src.rindex('}  // extern "C"', 0, src.index('extern "C" char _start;')) + len('}  // extern "C"')
    src = src[start:end].replace('#include <switch.h>', '').replace('#include <malloc.h>', '')
    hdr = (CORE / 'guest_memory_switch.h').read_text('utf-8').replace('#if defined(__SWITCH__)', '#if 1')
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        (t / 'guest_memory_cut.inc').write_text(src, 'utf-8')
        (t / 'guest_memory_switch.h').write_text(hdr, 'utf-8')
        for h in ('lazy_ranges.h', 'page_runs.h', 'window_tls_rule.h'):  # ports 993, 1488 and 1300
            (t / h).write_text((CORE / h).read_text('utf-8'), 'utf-8')
        exe = t / 'test.exe'
        subprocess.run([cxx, '-std=c++20', '-O1', '-w', f'-I{t}', *(['-static'] if os.name == 'nt' else ['-pthread']),
                        str(pathlib.Path(__file__).with_suffix('.cpp')), '-o', str(exe)], check=True)
        r = subprocess.run([str(exe)] + (['old'] if old else []), capture_output=True, text=True, timeout=120)
    print(r.stdout.strip())
    if r.returncode not in (0, 1):
        print('the test died: exit code', r.returncode)
        return 1
    if old:
        print('the key off:', 'the endless faults show, as before the port' if r.returncode else 'NOTHING FAILED: the test proves nothing')
        return 0 if r.returncode else 1
    return r.returncode


if __name__ == '__main__':
    sys.exit(main())
