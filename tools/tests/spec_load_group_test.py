"""Port 1852: the entries that app/src/cpu/reset_guard.h's templates make in the table rex_spec_load go away with the copy of a template the linker drops.

Two files make the same template with the header's own macro; GCC and ld of the Switch link them. With a plain section ("a" in place of "a?") the link fails: "defined
in discarded section" (found on 28 December 2026: rule set 19 was the first text where two shards had the same list). Not run where the Switch's compiler is not there.
"""
import os, re, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); BIN = os.environ.get('DEVKITPRO_WIN', 'C:/devkitPro') + '/devkitA64/bin/aarch64-none-elf-'
text = open(ROOT + '/app/src/cpu/reset_guard.h', encoding='utf-8').read().replace('\r\n', '\n')
macro = re.search(r'#define REX_RG_MAY_FAULT\(insn\)(?:.*\\\n)+.*\n', text).group(0)
if macro.count('\\"a?\\"') != 2 or '\\"a\\"' in macro: sys.exit('WRONG: an entry without its function\'s group')
if not os.path.exists(BIN + 'g++.exe'): print('spec_load_group_test: text ok; link not run (no Switch compiler)'); sys.exit(0)
HEAD = macro + """
extern "C" __attribute__((weak, visibility("hidden"))) const int __start_rex_spec_load[]; extern "C" __attribute__((weak, visibility("hidden"))) const int __stop_rex_spec_load[];
template <int K> [[gnu::noinline]] bool Fore(const unsigned* p) { unsigned x; __asm__ __volatile__(REX_RG_MAY_FAULT("ldr %w0, [%1]") : "=r"(x) : "r"(p)); return x == K; }
"""
def link(head):
    with tempfile.TemporaryDirectory() as d:
        for n, body in (('a', 'bool g(const unsigned*); extern "C" long _start(const unsigned* p) { return Fore<3>(p) + g(p) + (__stop_rex_spec_load - __start_rex_spec_load); }'), ('b', 'bool g(const unsigned* p) { return Fore<3>(p); }')):
            open(d + '/%s.cpp' % n, 'w').write(head + body + '\n')
            subprocess.run([BIN + 'g++.exe', '-O2', '-std=c++20', '-fPIE', '-ffunction-sections', '-c', d + '/%s.cpp' % n, '-o', d + '/%s.o' % n], check=True)
        r = subprocess.run([BIN + 'g++.exe', '-nostdlib', '-Wl,--gc-sections', d + '/a.o', d + '/b.o', '-o', d + '/t.elf'], capture_output=True, text=True)
        if r.returncode: return -1, r.stderr
        h = subprocess.run([BIN + 'objdump.exe', '-h', d + '/t.elf'], capture_output=True, text=True).stdout
        return int(re.search(r' rex_spec_load +([0-9a-f]+)', h).group(1), 16), ''
size, err = link(HEAD)
if size != 4: sys.exit('WRONG: %d bytes of table, one entry (4) expected\n%s' % (size, err[-400:]))
size, err = link(HEAD.replace('a?', 'a'))
if size != -1 or 'discarded section' not in err: sys.exit('the check itself: the old form should not link')
print('spec_load_group_test: ok (one entry for one function; the old form does not link)')
