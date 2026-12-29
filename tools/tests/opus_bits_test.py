"""Port 1681 (host code round 2, 2026-12-27): sdk/src/audio/celt_short.cpp gives the same samples and leaves the same decoder as the console's
libopus: the machine code of both, translated for the PC (a64_on_pc.py), decodes the same packets.

  python tools/tests/opus_bits_test.py [ROUNDS [SEED]] [--counts] [--work DIR]

It needs what it is about: devkitA64 and the portlibs' libopus.a (DEVKITPRO, C:/devkitPro), and clang++ for 64-bit Windows (msys2's clang64); without
them it says so and passes. OPUS_BITS_ENCODER (the environment): a static libopus of the PC's that encodes, its headers in OPUS_BITS_INCLUDE: the
packets are then music at 16 to 256 kbit/s, some lost, cut, changed or random; without it all are random bytes. --counts: the instructions a packet by
function (with an encoder). --work: a folder that keeps the objects for the next run.
"""
import glob, hashlib, os, shutil, subprocess, sys, tempfile
T = os.path.dirname(os.path.abspath(__file__)); BASE = os.path.dirname(os.path.dirname(T))
DKP = os.environ.get('DEVKITPRO', 'C:/devkitPro')
if DKP.startswith('/opt') or not os.path.isdir(DKP): DKP = 'C:/devkitPro'
B = DKP + '/devkitA64/bin/aarch64-none-elf-'; LIB = DKP + '/portlibs/switch/lib/libopus.a'; EXE = '.exe' if os.name == 'nt' else ''
CLANG = shutil.which('clang++') or DKP + '/msys2/clang64/bin/clang++.exe'
# the library that celt_short.cpp was written beside (sdk/src/filesystem/CMakeLists.txt asks for the same)
SHA = 'fc929b9b3794dbb831b21cda9ce3c52c7a77f1ecc4e13baec3fa6deb26550fe3'
ROOTS = ['opus_decode_float', 'opus_decoder_get_size', 'opus_decoder_init', 'opus_decoder_ctl']
STUBS = """/* what newlib would want of the system: never reached, or a function of the PC's in the translation */
#include <stddef.h>
void* malloc(size_t n) { __builtin_trap(); }
void free(void* p) { __builtin_trap(); }
void* calloc(size_t n, size_t m) { __builtin_trap(); }
void* realloc(void* p, size_t m) { __builtin_trap(); }
void abort(void) { __builtin_trap(); }
int fprintf(void* f, const char* s, ...) { __builtin_trap(); }
size_t fwrite(const void* p, size_t a, size_t b, void* f) { __builtin_trap(); }
int* __errno(void) { static int e; return &e; }
struct _reent; struct _reent* __getreent(void) { static char r[1024]; return (struct _reent*)r; }
"""


def main():
    args = sys.argv[1:]; work = None; counts = '--counts' in args
    if '--work' in args: k = args.index('--work'); work = args[k + 1]; del args[k:k + 2]
    args = [a for a in args if a != '--counts']; rounds, seed = (args + ['20', '1'][len(args):])[:2]
    missing = [p for p in (B + 'g++' + EXE, LIB, CLANG) if not os.path.exists(p)]
    if missing or os.name != 'nt':
        print('not run: ' + (', '.join(missing) + ' missing' if missing else 'a test for 64-bit Windows')); return 0
    if hashlib.sha256(open(LIB, 'rb').read()).hexdigest() != SHA:
        print('not run: another libopus.a than the one celt_short.cpp stands in front of (the build leaves it out then)'); return 0
    keep = work is not None; work = work or tempfile.mkdtemp(prefix='opus_bits_'); os.makedirs(work, exist_ok=True); w = work.replace('\\', '/') + '/'
    env = dict(os.environ, PATH=os.path.dirname(CLANG) + os.pathsep + os.path.dirname(B) + os.pathsep + os.environ.get('PATH', ''))

    def run(*a):
        p = subprocess.run(list(a), capture_output=True, text=True, errors='replace', env=env)
        if p.returncode: print(p.stdout[-3000:] + p.stderr[-6000:]); raise SystemExit('failed: ' + ' '.join(a)[:300])
        return p.stdout

    def older(out, *of): return not os.path.exists(out) or any(os.path.getmtime(out) < os.path.getmtime(f) for f in of)
    src = BASE + '/sdk/src/audio/celt_short.cpp'; tool = T + '/a64_on_pc.py'; head = T + '/a64_on_pc.h'
    try:
        arch = ['-march=armv8-a+crc+crypto', '-mtune=cortex-a57', '-mtp=soft']
        if older(w + 'stubs.o'):
            open(w + 'stubs.c', 'w').write(STUBS); run(B + 'gcc', *arch, '-O1', '-w', '-fno-builtin', '-c', w + 'stubs.c', '-o', w + 'stubs.o')
        if older(w + 'celt_short.o', src, src[:-3] + 'h'):  # (the units' own flags; ALONE: without the key and the counters of the SDK)
            run(B + 'g++', *arch, '-DREX_CELT_SHORT=1', '-DREX_CELT_SHORT_ALONE', '-I' + BASE + '/sdk/include', '-I' + DKP + '/portlibs/switch/include/opus', '-isystem', DKP + '/libnx/include', '-D__SWITCH__',
                '-ffunction-sections', '-fdata-sections', '-ftls-model=local-exec', '-fPIC', '-Wno-psabi', '-O3', '-DNDEBUG', '-std=c++23', '-mearly-ra=none', '-mno-outline-atomics', '-mcmodel=small',
                '-fno-strict-aliasing', '-ffp-contract=off', '-c', src, '-o', w + 'celt_short.o')
        host = ['-O1', '-std=c++20', '-mfma', '-msse4.2', '-ffp-contract=off', '-fno-strict-aliasing', '-fwrapv', '-w', '-I' + T]
        for name, base, more in (('a', '0x200000000', []), ('b', '0x300000000', ['-Wl,--wrap=celt_decode_with_ec', w + 'celt_short.o'])):
            elf = w + 'opus_%s.elf' % name; gen = w + 'gen_%s' % name
            if older(elf, LIB, *more[1:]):
                run(B + 'gcc', '-nostartfiles', '-static', *arch, '-Wl,--no-warn-mismatch', '-Wl,-Ttext-segment=' + base, '-Wl,-e,0', *['-Wl,-u,' + r for r in ROOTS], '-Wl,--defsym=__tls_start=0', *more,
                    w + 'stubs.o', LIB, '-lm', '-lc', '-o', elf)
            if older(gen + '.o', elf, tool, head):
                run(sys.executable, tool, elf, name.upper(), gen + '.cpp', *ROOTS); run(CLANG, *host, '-c', gen + '.cpp', '-o', gen + '.o')
        enc = os.environ.get('OPUS_BITS_ENCODER'); test = T + '/opus_bits_test.cpp'; exe = w + 'opus_bits_test.exe'
        more = ['-DOPUS_BITS_ENCODER', '-I' + os.environ.get('OPUS_BITS_INCLUDE', DKP + '/portlibs/switch/include/opus')] if enc else []
        run(CLANG, *host, *more, '-static', test, w + 'gen_a.o', w + 'gen_b.o', *([enc] if enc else []), '-o', exe)
        p = subprocess.run([exe, w + 'opus_a.elf', w + 'opus_b.elf', rounds, seed] + (['counts'] if counts and enc else []))
        print('OK' if p.returncode == 0 else 'FAILED'); return p.returncode
    finally:
        if not keep: shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__': sys.exit(main())
