#!/usr/bin/env python3
"""Port 1485: the look-aheads' self-test (RexSpecLoadSelfTest) is made only in a program whose game code has a look-ahead. The table
rex_spec_load has every such load; rex_spec_load_own has a word for each the runtime brings itself.

    python tools/tests/spec_load_own_test.py

1: each load of sdk/src that is in the first table is in the second too, and the one the prefetch rules write (tools/prefetch_ahead.py) is not.
2: (with devkitA64) a program with the runtime's two loads alone has as many words in both tables, one with three of the rules' has three more,
   the loads copied into two places by the compiler included.
"""
import os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BIN = (os.environ.get('DEVKITPRO_WIN') or 'C:/devkitPro') + '/devkitA64/bin/aarch64-none-elf-'
EXE = '.exe' if os.name == 'nt' else ''
failures = 0


def check(ok, what):
    global failures
    print('ok  ' if ok else 'FAIL', what)
    failures += not ok


def read(path):
    return open(os.path.join(ROOT, path), encoding='utf-8').read()


FIRST, OWN = r'\.pushsection rex_spec_load, ', r'\.pushsection rex_spec_load_own, '
for path in ('sdk/src/core/exception_handler_switch.cpp', 'sdk/src/core/runahead.cpp'):
    t = read(path)
    check(len(re.findall(FIRST, t)) == len(re.findall(OWN, t)) == 1, path + ': its one load is in both tables')
check(not re.search(OWN, read('tools/prefetch_ahead.py')), "the prefetch rules' loads are in the first table alone")

if os.path.exists(BIN + 'gcc' + EXE):
    asm = re.search(r'"1:\\tldr %w0, \[%1\](?:[^"\\]|\\.)*"\s*"(?:[^"\\]|\\.)*"', read('sdk/src/core/runahead.cpp')).group(0)
    rule = asm.split('"\n')[0].rstrip('"').replace('\\n\\t.popsection\\n\\t', '\\n\\t.popsection') + '"'
    source = '''
extern const int __start_rex_spec_load[] __attribute__((weak)), __stop_rex_spec_load[] __attribute__((weak));
extern const int __start_rex_spec_load_own[] __attribute__((weak)), __stop_rex_spec_load_own[] __attribute__((weak));
static inline __attribute__((always_inline)) unsigned own(const unsigned* p) { unsigned v; __asm__ __volatile__(%s : "=r"(v) : "r"(p)); return v; }
static inline __attribute__((always_inline)) unsigned rule(const unsigned* p) { unsigned v; __asm__ __volatile__(%s : "=r"(v) : "r"(p)); return v; }
__attribute__((noinline)) unsigned a(const unsigned* p) { return own(p); }
__attribute__((noinline)) unsigned b(const unsigned* p, int k) { return k ? own(p) * 3 : own(p + 1) + 1; }
#ifdef RULES
__attribute__((noinline)) unsigned c(const unsigned* p) { return rule(p) + rule(p + 4) * rule(p + 8); }
#endif
unsigned out[4];
void _start(void) {
  out[0] = a(out), out[1] = b(out, (int)out[0]);
#ifdef RULES
  out[2] = c(out);
#endif
  out[3] = (__stop_rex_spec_load - __start_rex_spec_load) - (__stop_rex_spec_load_own - __start_rex_spec_load_own);
}
''' % (asm, rule)
    with tempfile.TemporaryDirectory() as d:
        c = os.path.join(d, 't.c')
        open(c, 'w').write(source)
        for flags, want in (([], 0), (['-DRULES'], 3)):
            elf = os.path.join(d, 't.elf')
            r = subprocess.run([BIN + 'gcc' + EXE, '-O2', '-ffunction-sections', '-Wl,--gc-sections', '-nostdlib', '-nostartfiles', c, '-o', elf] + flags,
                               capture_output=True, text=True)
            if r.returncode:
                check(False, 'the small program links: ' + r.stderr[:400])
                break
            at = {l.split()[2]: int(l.split()[0], 16) for l in subprocess.run([BIN + 'nm' + EXE, elf], capture_output=True, text=True).stdout.splitlines()
                  if len(l.split()) == 3}
            n = lambda s: (at['__stop_' + s] - at['__start_' + s]) // 4
            check(n('rex_spec_load_own') == 3 and n('rex_spec_load') - n('rex_spec_load_own') == want,
                  'a program with %d loads of rules: %d and %d words' % (want, n('rex_spec_load'), n('rex_spec_load_own')))
else:
    print('(no devkitA64 here: the source checks alone)')
print('spec_load_own_test:', 'FAIL' if failures else 'OK')
sys.exit(failures != 0)
