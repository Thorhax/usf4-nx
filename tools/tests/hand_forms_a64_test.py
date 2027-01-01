#!/usr/bin/env python3
"""Port 1861 (2026-12-28): Beautiful Katamari's hand natives whose text was made shorter: the older form, the one that runs and the reference path, compiled by
the Switch's compiler with the Switch build's own flags, translated for the PC (a64_on_pc.py), run over random and edge inputs (denormals, NaNs, infinities,
overlapping objects) and compared bit for bit.

    python tools/tests/hand_forms_a64_test.py [CASES] [SEED] [--work DIR]

The flags: app/out/switch/compile_commands.json (or the file HAND_FORMS_COMMANDS names), banjo_hot_guest.cpp's. Needs devkitA64, clang++ and Windows
(a64_machine.h takes the program's own addresses); without them, or without a configured Switch build, nothing is run."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__)).replace('\\', '/')
ROOT = os.path.abspath(os.path.join(HERE, '..', '..')).replace('\\', '/')
DKP = os.environ.get('DEVKITPRO_PC', 'C:/devkitPro')
BIN = DKP + '/devkitA64/bin'
ROOTS = ['chain_old', 'chain_new', 'chain_ref', 'chain_live_f', 'context_at', 'set_base', 'was_reached', 'lfs_bits', 'lfs_float']


def flags(path):
    """banjo_hot_guest.cpp's arguments of a compile_commands.json, without its input and output"""
    for x in json.load(open(path)):
        if not x['file'].replace('\\', '/').endswith('src/cpu/banjo_hot_guest.cpp'):
            continue
        a = x.get('arguments') or [t.replace('\\"', '\x01').strip('"').replace('\\', '/').replace('\x01', '\\"') for t in x['command'].split()]
        out, skip = [], False
        for t in a[1:]:
            if skip or t in ('-MD', '-MMD', '-c') or t.endswith('banjo_hot_guest.cpp'):
                skip = False
            elif t in ('-o', '-MT', '-MF', '-MQ'):
                skip = True
            else:
                out.append(t)
        return out
    return None


def main():
    args, work = sys.argv[1:], None
    if '--work' in args:
        k = args.index('--work')
        work = args[k + 1]
        del args[k:k + 2]
    clang = shutil.which('clang++') or DKP + '/msys2/clang64/bin/clang++.exe'
    gcc = BIN + '/aarch64-none-elf-g++.exe'
    commands = os.environ.get('HAND_FORMS_COMMANDS', ROOT + '/app/out/switch/compile_commands.json')
    if os.name != 'nt' or not os.path.exists(gcc) or not os.path.exists(clang) or not os.path.exists(commands):
        print('hand_forms_a64_test: no devkitA64, no clang++ or no configured Switch build: not run')
        return 0
    os.environ['PATH'] = BIN + os.pathsep + os.path.dirname(clang) + os.pathsep + os.environ['PATH']
    tmp = (work or tempfile.mkdtemp(prefix='hand_forms_')).replace('\\', '/')
    os.makedirs(tmp, exist_ok=True)

    def run(*command):
        r = subprocess.run(command, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit('failed: ' + ' '.join(command)[:400] + '\n' + (r.stdout + r.stderr)[-3000:])
        return r.stdout
    try:
        a = flags(commands)
        if a is None:
            print('hand_forms_a64_test: no banjo_hot_guest.cpp in %s: not run' % commands)
            return 0
        if '-DREX_NX_SNAN_PASS' not in a:
            print('hand_forms_a64_test: a build that quiets signalling NaNs keeps the older form: not run')
            return 0
        open(tmp + '/args.rsp', 'w').write('\n'.join('"%s"' % t.replace('"', '\\"') if ' ' in t else t for t in a))
        run(gcc, '@' + tmp + '/args.rsp', '-w', '-c', HERE + '/hand_forms_a64_side.cpp', '-o', tmp + '/side.o')
        run(gcc, '@' + tmp + '/args.rsp', '-w', '-c', ROOT + '/sdk/src/core/quiet_calls_switch.cpp', '-o', tmp + '/quiet.o')  # (RexQuietDenormal)
        # What the unit calls outside: a store card's mark as the build's own call does it, everything else notes that it was reached.
        nm = BIN + '/aarch64-none-elf-nm.exe'
        run(BIN + '/aarch64-none-elf-objcopy.exe', '--wildcard', '--localize-symbol=RexCardMarkBl*', tmp + '/quiet.o')
        there = {line.split()[-1] for line in run(nm, '-g', '--defined-only', tmp + '/quiet.o').splitlines() if line.strip()}
        names = sorted({line.split()[-1] for o in ('side', 'quiet') for line in run(nm, '-u', tmp + '/%s.o' % o).splitlines() if line.strip()} - there)
        stubs = []
        for n in names:
            m = re.match(r'RexCardMarkBl_w(\d+)$', n)
            body = ('stp x0, x1, [sp, #-16]!\nlsr w0, w%s, #12\nadrp x1, guest_base\nldr x1, [x1, #:lo12:guest_base]\nstrb wzr, [x1, w0, uxtw]\n'
                    'ldp x0, x1, [sp], #16\nret' % m[1]) if m else (
                        'stp x0, x1, [sp, #-16]!\nadrp x0, reached\nmov w1, #1\nstr w1, [x0, #:lo12:reached]\nldp x0, x1, [sp], #16\nret')
            data = re.search(r'renut_gpuL?14g_ab_off_plain|g_ab_off', n)
            stubs.append('.globl %s\n%s\n%s:\n%s\n.previous' % (n, '.data\n.balign 8' if data else '.text\n.type %s, %%function' % n, n, '.quad 0' if data else body))
        open(tmp + '/stubs.s', 'w').write('\n'.join(stubs) + '\n')
        run(gcc, '-c', tmp + '/stubs.s', '-o', tmp + '/stubs.o')
        run(gcc, '-nostartfiles', '-nostdlib', '-static', '-no-pie', '-Wl,--gc-sections', '-Wl,--no-warn-mismatch', '-Wl,-Ttext-segment=0x200000000', '-Wl,-e,0',
            *['-Wl,-u,' + r for r in ROOTS], '-Wl,--defsym=__tls_start=0', tmp + '/side.o', tmp + '/quiet.o', tmp + '/stubs.o', '-o', tmp + '/side.elf')
        said = run(sys.executable, HERE + '/a64_on_pc.py', tmp + '/side.elf', 'F', tmp + '/gen.cpp', *ROOTS)
        if said.strip():
            print(said.strip())
        host = ['-O1', '-std=c++20', '-mfma', '-msse4.2', '-ffp-contract=off', '-fno-strict-aliasing', '-fwrapv', '-w', '-I' + HERE]
        exe = tmp + '/hand_forms_a64_test.exe'
        run(clang, *host, '-static', HERE + '/hand_forms_a64_test.cpp', tmp + '/gen.cpp', '-o', exe)
        return subprocess.run([exe, tmp + '/side.elf', (args + ['60000'])[0], (args + ['0', '0'])[1]]).returncode
    finally:
        if not work:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
