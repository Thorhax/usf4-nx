#!/usr/bin/env python3
"""Port 1925: one printf and one scanf of each kind in the Switch's program (sdk/src/core/library_text_switch.cpp). Reads the installed newlib: the
second forms are there, each in an object that defines nothing else the first needs, called by nobody but the i functions; then links a small
program with the file and the link's --wrap as CMake has them, and without: the second forms and the wide printf are gone, the first are there.

    python tools/tests/library_text_test.py
"""
import os, re, subprocess, sys, tempfile

DKP = os.environ.get('DEVKITPRO_WIN') or 'C:/devkitPro'
BIN = DKP + '/devkitA64/bin/aarch64-none-elf-'
EXE = '.exe' if os.name == 'nt' else ''
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
bad = 0


def check(ok, what):
    global bad
    print('ok  ' if ok else 'FAIL', what)
    bad += not ok


def read(*p):
    return open(os.path.join(ROOT, *p), encoding='utf-8-sig').read()


src, cmake = read('sdk', 'src', 'core', 'library_text_switch.cpp'), read('sdk', 'cmake', 'rexglue_switch.cmake')
wraps = re.findall(r'__wrap_(\w+)\(', src)
check(len(wraps) == 5 and all('--wrap=%s' % w in cmake for w in wraps), 'the link sends all five there: ' + ' '.join(wraps))
check('library_text_switch.cpp' in read('sdk', 'src', 'core', 'CMakeLists.txt') and 'library_text_switch.cpp' in read('app', 'CMakeLists.txt'),
      'compiled, and left out of the link-time optimisation')
if not os.path.exists(BIN + 'g++' + EXE):
    print('no devkitA64 here: the rest skipped')
    sys.exit(bad != 0)
nm = subprocess.run([BIN + 'nm', '-A', DKP + '/devkitA64/aarch64-none-elf/lib/pic/libc.a'], capture_output=True, text=True, errors='replace').stdout
users = {}
for o, kind, name in re.findall(r'libc_a-([\w-]+)\.o:\s*[0-9a-f]*\s+([A-Za-z]) (\S+)', nm):
    users.setdefault((name, 'U' if kind == 'U' else 'D'), set()).add(o)
for second, first in (('_svfiprintf_r', '_svfprintf_r'), ('_vfiprintf_r', '_vfprintf_r'), ('__ssvfiscanf_r', '__ssvfscanf_r'), ('__svfiscanf_r', '__svfscanf_r')):
    check(len(users.get((second, 'D'), ())) == len(users.get((first, 'D'), ())) == 1, 'newlib has %s and %s' % (second, first))
    who = users.get((second, 'U'), set())
    check(all(re.fullmatch(r'v?(f|s|sn|as|asn)?i(printf|scanf)', o) for o in who), '%s is called by the integer forms only: %s' % (second, ' '.join(sorted(who))))
check(users.get(('swprintf', 'U')) == {'wcsftime'}, 'in the library only wcsftime calls swprintf')
MAIN = r'''
#include <cstdio>
#include <ctime>
#include <cwchar>
extern "C" int sniprintf(char*, size_t, const char*, ...);
extern "C" int siscanf(const char*, const char*, ...);
int main(int n, char** v) {
  char a[64]; wchar_t w[64]; int i = 0; float f = 0; time_t t = n;
  snprintf(a, 64, "%f", double(n)); sscanf(v[0], "%f", &f); siscanf(v[0], "%d", &i); sniprintf(a, 64, "%d", i);
  strftime(a, 64, "%c", gmtime(&t)); wcsftime(w, 64, L"%c", gmtime(&t));
  return a[0] + int(w[0]) + int(f);
}
'''
flags = '-O2 -std=c++20 -ffunction-sections -fdata-sections -march=armv8-a+crc+crypto -mtune=cortex-a57 -mtp=soft -fPIE -D__SWITCH__'.split()
SECOND = ('_svfiprintf_r', '__ssvfiscanf_r', '_svfwprintf_r', 'swprintf')
with tempfile.TemporaryDirectory() as t:
    open(t + '/m.cpp', 'w').write(MAIN)
    sizes = []
    for on in (False, True):
        files = [t + '/m.cpp'] + ([ROOT + '/sdk/src/core/library_text_switch.cpp'] if on else [])
        link = ['-specs=' + DKP + '/libnx/switch.specs', '-L' + DKP + '/libnx/lib', '-Wl,--gc-sections'] + ['-Wl,--wrap=' + w for w in wraps if on]
        r = subprocess.run([BIN + 'g++'] + flags + files + link + ['-lnx', '-o', t + '/m.elf'], capture_output=True, text=True,
                           env=dict(os.environ, DEVKITPRO=DKP))  # (switch.specs finds its script by it)
        if r.returncode:
            sys.exit('FAIL it does not link:\n' + r.stderr[:2000])
        have = set(re.findall(r' [TtWw] (\S+)', subprocess.run([BIN + 'nm', t + '/m.elf'], capture_output=True, text=True).stdout))
        check(all((s in have) != on for s in SECOND) and {'_svfprintf_r', '__ssvfscanf_r', 'strftime'} <= have,
              ('with' if on else 'without') + ' the file: ' + ' '.join(s for s in SECOND if s in have) + (' ' if on else ' in ') + 'the program')
        sizes.append(sum(int(x) for x in subprocess.run([BIN + 'size', t + '/m.elf'], capture_output=True, text=True).stdout.split('\n')[1].split()[:2]))
    check(sizes[1] < sizes[0] - 40000, 'text and data %d -> %d bytes' % tuple(sizes))
print('library_text_test: %s' % ('%d wrong' % bad if bad else 'ok'))
sys.exit(bad != 0)
