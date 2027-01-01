#!/usr/bin/env python3
"""renut-ultimate (2026-11-16, port 147; tw2de_nx's tools/ppc_tests of 2026-11-01): the PowerPC instruction tests as a Switch homebrew (renut_ppc_tests.nro).

Xenia's instruction tests (src/xenia/cpu/ppc/testing of xenia-canary, BSD license: inputs, a few instructions, the
results the Xbox 360 gives; the instr__gen_* files were recorded on the console) go through this SDK's code
generator with the project's code generator options and the Switch build's compiler and flags, and run on the
console. Every failure is an instruction the game's code computes differently from the 360.

    python tools/ppc_tests/build_ppc_tests.py [--xenia DIR | --no-xenia] [--out DIR] [--jobs N]
    python tools/ppc_tests/build_ppc_tests.py --host [--exact] [--neon] [--xenia DIR | --no-xenia]

Port 1151 (2026-12-26): --host builds the same tests as a PC program (host/main.cpp) with clang++ and runs them here,
in about a minute: no devkitA64, console or emulator. The generated code is the PC build's; with --neon the helpers'
AArch64 branches run through simde's NEON (host/neon_forms.h). --exact turns on every accuracy key of the code
generator (EXACT_KEYS: all off by default) to check those forms too; without it the failures are what the game's
own settings leave inexact. Port 1152: gen_spec_cases.py's cases, computed from the architecture's definitions, are
among the tests of both programs (--no-spec leaves them out).

Needs: git (to fetch the tests, unless --xenia names a checkout's src/xenia/cpu/ppc/testing), a C compiler for the
small assembler (clang, gcc or cc), the code generator (sdk/out/win-amd64/rexglue, as tools\build_pc.bat builds it), CMake,
Ninja and devkitA64 (DEVKITPRO). The tests: xenia-canary at a fixed commit, with xenia_tests_pr1342.patch applied
(the corrected expectations and the new tests of xenia-canary pull request #1342, AdrianCassar, from the same
project and license: XENIA_LICENSE). Writes out/ppc_tests/renut_ppc_tests.nro: copy it to the SD card (/switch/) and start it
from the homebrew menu. Its results: on screen, and the failures in renut_ppc_tests.txt next to the NRO.

The code is generated with exact_fp on (the 360's NaN results: the game's build leaves it off) so that every test
can pass; known.txt lists the cases whose expectation is not the hardware's.
"""
import argparse
import concurrent.futures
import os
import platform
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_spec_cases  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SDK = os.path.join(ROOT, 'sdk')
EXE = '.exe' if os.name == 'nt' else ''
XENIA_URL = 'https://github.com/xenia-canary/xenia-canary.git'
XENIA_COMMIT = '96ce1ac47ee7646deac2a2c9c912351e8ff0edee'
TESTING = 'src/xenia/cpu/ppc/testing'
OWN = os.path.join(HERE, 'own')  # this project's own test files (tw2de_nx, 2026-11-02)
# Port 1151: the code generator's accuracy keys (sdk/include/rex/codegen/config.h), all off by default, for --exact.
EXACT_KEYS = ('vmx_exact_minmax', 'vmx_fused_madd', 'vmx_expte_range', 'vmx_cmpb_nan', 'vmx_dot_overflow_qnan',
              'vcmpbfp_cr6_exact', 'vupkd3d_exact', 'fpscr_moves_exact', 'extra_instructions', 'vmx_360_estimates',
              'vmx_dot_360', 'fctid_2p63_exact')
# Not tests (helpers of Xenia's own runner) or forms the small assembler does not take (@h / @l, local labels).
SKIP_FILES = {'ppc_testing_native_thunks', 'seq_jumptable_constants'}
CHUNK = 4000

# The cases whose expectation is not what the hardware gives, with the reason (the runner counts them apart).
KNOWN = {
    'fnmsubx.test_3': 'expects +0 for -(0.5 * 0.5 - 0.25); the hardware-recorded fnmsub cases give -0 for a zero '
                      'difference (instr__gen_fnmsub: 80 cases), as IEEE negation does',
    'fnmsubsx.test_3': 'as fnmsubx.test_3',
    'vmaddfp.test_1': 'expects 4013D70A for the middle lanes, the result of two roundings; the exact value (2.31000008) '
                      'is above the midpoint, so the fused instruction gives 4013D70B (vmx_fused_madd: port 1151)',
    '_gen_fctiwz.test_fctiwz_12_cr_GEN': 'a recording anomaly: the same input without the record form '
                                         '(test_fctiwz_12_GEN) and fctiw. of it give 0xFFFFFFFF80000000 and CR1 '
                                         'FX VX; xenia-canary pull request #1342 skips it too',
}


def run(cmd, **kw):
    print('  ' + ' '.join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def fetch_tests(out):
    dest = os.path.join(out, 'xenia')
    testing = os.path.join(dest, *TESTING.split('/'))
    if os.path.isdir(testing) and os.path.isfile(os.path.join(out, '.tests_ready')):
        return testing
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    run(['git', 'clone', '--filter=blob:none', '--no-checkout', XENIA_URL, dest])
    run(['git', '-C', dest, 'sparse-checkout', 'set', '--no-cone', TESTING])
    run(['git', '-C', dest, 'checkout', XENIA_COMMIT])
    run(['git', '-C', dest, 'apply', '--whitespace=nowarn', os.path.join(HERE, 'xenia_tests_pr1342.patch')])
    open(os.path.join(out, '.tests_ready'), 'w').close()
    return testing


def find_cc():
    for cc in ('clang', 'gcc', 'cc'):
        if shutil.which(cc):
            return cc
    sys.exit('no C compiler (clang, gcc or cc) for the assembler')


def build_assembler(out):
    exe = os.path.join(out, 'miniasm' + EXE)
    disasm = os.path.join(SDK, 'thirdparty', 'disasm')
    run([find_cc(), '-O1', '-w', '-I', disasm, os.path.join(HERE, 'miniasm.c'), os.path.join(disasm, 'disasm.c'),
         '-o', exe])
    return exe


def assemble(folders, out, miniasm):
    asm, pre, binr = (os.path.join(out, d) for d in ('asm', 'pre', 'bin'))
    for d in (asm, pre, binr):
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d)
    count = 0
    # tw2de_nx (2026-11-02): with Xenia's tests, this project's own (tools/ppc_tests/own: cases the SDK got wrong
    # in the game, such as a vector pack whose destination is also a source).
    files = [(folder, n) for folder in folders + [OWN] for n in sorted(os.listdir(folder))]
    for folder, name in files:
        if not name.endswith('.s'):
            continue
        stem = name[:-2]
        if stem in SKIP_FILES:
            continue
        shutil.copy(os.path.join(folder, name), os.path.join(asm, name))
        with open(os.path.join(pre, name), 'w') as f:
            subprocess.run([sys.executable, os.path.join(HERE, 'prep.py'), os.path.join(asm, name)], stdout=f,
                           check=True)
        r = subprocess.run([miniasm, os.path.join(pre, name), os.path.join(binr, stem)], capture_output=True,
                           text=True)
        bad = [l for l in r.stderr.splitlines() if 'decodes as' not in l]
        if r.returncode != 0 or bad:
            sys.exit('assembling %s:\n%s' % (name, '\n'.join(bad[:20])))
        count += 1
    print('  %d test files assembled' % count)
    return asm, binr


def write_regs(gen):
    acc = ['#include "ppc_config.h"\n#include <rex/ppc.h>\n']
    acc.append('PPCRegister* R(PPCContext& c, int n) { switch (n) {' +
               ''.join('case %d: return &c.r%d;' % (i, i) for i in range(32)) + '} return nullptr; }\n')
    acc.append('PPCRegister* F(PPCContext& c, int n) { switch (n) {' +
               ''.join('case %d: return &c.f%d;' % (i, i) for i in range(32)) + '} return nullptr; }\n')
    acc.append('PPCVRegister* V(PPCContext& c, int n) { switch (n) {' +
               ''.join('case %d: return &c.v%d;' % (i, i) for i in range(128)) + '} return nullptr; }\n')
    acc.append('uint32_t CR(PPCContext& c) { return (c.cr0.raw() << 28) | (c.cr1.raw() << 24) | '
               '(c.cr2.raw() << 20) | (c.cr3.raw() << 16) | (c.cr4.raw() << 12) | (c.cr5.raw() << 8) | '
               '(c.cr6.raw() << 4) | c.cr7.raw(); }\n')
    open(os.path.join(gen, 'regs.cpp'), 'w').write(''.join(acc))


def split_functions(gen):
    src = open(os.path.join(gen, 'ppc_test_functions.cpp')).read()
    blocks = re.split(r'\n(?=DEFINE_REX_FUNC\()', src[src.index('// Function implementations'):])
    funcs = [b for b in blocks if b.startswith('DEFINE_REX_FUNC(')]
    hdr = '#include "ppc_config.h"\n#include <rex/ppc.h>\n#include "ppc_test_decls.h"\n'
    for f in os.listdir(gen):
        if re.match(r'f_\d+\.cpp$', f):
            os.remove(os.path.join(gen, f))
    for i in range(0, len(funcs), CHUNK):
        open(os.path.join(gen, 'f_%04d.cpp' % (i // CHUNK)), 'w').write(hdr + '\n'.join(funcs[i:i + CHUNK]) + '\n')
    print('  %d functions in %d files' % (len(funcs), (len(funcs) + CHUNK - 1) // CHUNK))


def exact_manifest(manifest, out):
    """Port 1151: a manifest with every accuracy key on that includes the project's (which must not set them itself)."""
    config = os.path.join(out, 'exact_config.toml')
    with open(config, 'w') as f:
        f.write(''.join('%s = true\n' % k for k in EXACT_KEYS))
    src = open(manifest, encoding='utf-8').read()
    folder = os.path.dirname(manifest).replace('\\', '/')
    src = re.sub(r'(?m)^(\s*includes\s*=\s*\[)([^\]]*)\]', lambda m: m.group(1) + ', '.join(
        [' "%s/%s"' % (folder, n) for n in re.findall(r'"([^"]+)"', m.group(2))] +
        ['"%s"' % config.replace('\\', '/')]) + ' ]', src)
    path = os.path.join(out, 'exact_manifest.toml')
    open(path, 'w', encoding='utf-8').write(src)
    return path


def build_host(out, gen, data, jobs, neon):
    """Port 1151: the tests as a PC program, built with clang++ alone and run. Returns its exit code."""
    cxx = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++' + EXE
    if not shutil.which(cxx):
        sys.exit('no clang++ on PATH for the PC program')
    obj = os.path.join(out, 'host_neon' if neon else 'host')
    os.makedirs(obj, exist_ok=True)
    third = os.path.join(SDK, 'thirdparty')
    # The PC build's arithmetic flags (sdk/CMakeLists.txt); the headers as the homebrew's.
    flags = ['-std=c++23', '-O2', '-w', '-ffp-contract=off', '-fno-strict-aliasing', '-DNDEBUG', '-DSPDLOG_FMT_EXTERNAL',
             '-DFMT_HEADER_ONLY', '-DREX_NX_SNAN_PASS', '-I' + gen, '-I' + os.path.join(SDK, 'include')]
    if platform.machine().lower() in ('amd64', 'x86_64'):
        flags.append('-march=x86-64-v2')
    for d in (('simde',), ('simde', 'simde'), ('fmt', 'include'), ('spdlog', 'include')):
        flags.append('-I' + os.path.join(third, *d))
    if neon:
        flags += ['-I' + os.path.join(HERE, 'host', 'neon'), '-include', os.path.join(HERE, 'host', 'neon_forms.h')]
    sources = [os.path.join(gen, n) for n in sorted(os.listdir(gen)) if re.match(r'(f_\d+|regs|fnlist)\.cpp$', n)]
    sources += [os.path.join(HERE, 'host', 'main.cpp'), os.path.join(HERE, 'nro', 'stubs.cpp'),
                os.path.join(SDK, 'src', 'core', 'ppc_estimates.cpp')]
    objects = [os.path.join(obj, os.path.basename(s)[:-4] + '.o') for s in sources]

    def compile_one(job):
        r = subprocess.run([cxx] + flags + ['-c', job[0], '-o', job[1]], capture_output=True, text=True)
        return '%s:\n%s' % (job[0], r.stderr[:4000]) if r.returncode else None
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        for error in pool.map(compile_one, zip(sources, objects)):
            if error:
                sys.exit(error)
    exe = os.path.join(obj, 'renut_ppc_tests' + EXE)
    run([cxx] + (['-static'] if os.name == 'nt' else []) + objects + ['-o', exe])
    return subprocess.run([exe, data, os.path.join(out, 'renut_ppc_tests%s.txt' % ('_neon' if neon else ''))]).returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--xenia', help='an existing src/xenia/cpu/ppc/testing (instead of fetching it)')
    ap.add_argument('--no-xenia', action='store_true', help="without Xenia's tests: nothing is fetched")
    ap.add_argument('--no-spec', action='store_true', help="without gen_spec_cases.py's")
    ap.add_argument('--host', action='store_true', help='build for this PC and run, instead of the Switch homebrew')
    ap.add_argument('--neon', action='store_true', help="--host: the helpers' AArch64 forms, through simde's NEON")
    ap.add_argument('--exact', action='store_true', help="with the code generator's accuracy keys on")
    ap.add_argument('--as-game', action='store_true', help="without exact_fp, as the game's code: NaN tests fail")
    ap.add_argument('--out', default=os.path.join(ROOT, 'out', 'ppc_tests'))
    # renut-ultimate (port 147): the base's code generator (tools\build_pc.bat builds it) and its manifest.
    ap.add_argument('--rexglue', default=os.path.join(ROOT, 'sdk', 'out', 'win-amd64', 'rexglue' + EXE))
    ap.add_argument('--manifest', default=os.path.join(ROOT, 'app', 'renut_manifest.toml'))
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 2)
    args = ap.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    if not os.path.isfile(args.rexglue):
        sys.exit('no code generator at %s (tools\\build_pc.bat builds it)' % args.rexglue)
    dkp = os.environ.get('DEVKITPRO') or ('C:/devkitPro' if os.name == 'nt' else '/opt/devkitpro')

    print('1/6 The tests')
    folders = [] if args.no_xenia else [os.path.abspath(args.xenia) if args.xenia else fetch_tests(out)]
    if not args.no_spec:
        spec = os.path.join(out, 'spec')
        if os.path.isdir(spec):
            shutil.rmtree(spec)
        print('  %d cases from the definitions' % gen_spec_cases.make(spec))
        folders.append(spec)
    print('2/6 The assembler')
    miniasm = build_assembler(out)
    print('3/6 Assembling')
    asm, binr = assemble(folders, out, miniasm)
    print('4/6 Generating the code (exact_fp on)')
    gen = os.path.join(out, 'gen')
    if os.path.isdir(gen):
        shutil.rmtree(gen)
    os.makedirs(gen)
    run([args.rexglue, 'recompile-tests', '--output=' + gen, '--bin-dir=' + binr, '--asm-dir=' + asm,
         '--config=' + (exact_manifest(os.path.abspath(args.manifest), out) if args.exact else
                        os.path.abspath(args.manifest))] + ([] if args.as_game else ['--exact-fp']))
    romfs = os.path.join(gen, 'romfs')
    os.makedirs(romfs)
    run([sys.executable, os.path.join(HERE, 'gen_data.py'), gen, gen])
    for f in ('tests.bin', 'names.txt'):
        shutil.move(os.path.join(gen, f), os.path.join(romfs, f))
    with open(os.path.join(romfs, 'known.txt'), 'w') as f:
        f.write(''.join('%s\t%s\n' % kv for kv in KNOWN.items()))
    write_regs(gen)
    split_functions(gen)
    if args.host:
        print('5/6 Building the PC program (clang++)')
        code = build_host(out, gen, romfs, args.jobs, args.neon)
        print('6/6 Done')
        sys.exit(code)
    print('5/6 Building the homebrew (devkitA64)')
    build = os.path.join(out, 'build')
    if not os.path.isfile(os.path.join(build, 'build.ninja')):
        run(['cmake', '-S', os.path.join(HERE, 'nro'), '-B', build, '-G', 'Ninja', '-DCMAKE_BUILD_TYPE=Release',
             '-DCMAKE_TOOLCHAIN_FILE=' + os.path.join(ROOT, 'tools', 'switch', 'cmake', 'switch-devkitA64.cmake'),
             '-DDEVKITPRO=' + dkp, '-DGEN_DIR=' + gen, '-DREXSDK_DIR=' + SDK])
    else:
        run(['cmake', build])  # the generated file list may have changed
    run(['cmake', '--build', build, '-j', str(args.jobs)])
    print('6/6 Done')
    nro = os.path.join(out, 'renut_ppc_tests.nro')
    shutil.copy(os.path.join(build, 'renut_ppc_tests.nro'), nro)
    print('  ' + nro + '\n  Copy it to the SD card (/switch/) and start it from the homebrew menu.')


if __name__ == '__main__':
    main()
