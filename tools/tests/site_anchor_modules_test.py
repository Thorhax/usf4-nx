#!/usr/bin/env python3
"""Port 1041 (Street12-NX F1, spongebob-nx F2, 2026-12-25): the generated header only declares RexSiteAnchor, the sdk defines it once on
a page of its own, and two modules linked into a program as sdk/cmake/rexglue_switch.cmake does it (ld -r, objcopy --localize-hidden)
use that one. With the inline function of before each module gets its own: the words of rex_targets then lead to a wrong address.
    python tools/tests/site_anchor_modules_test.py
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import codegen_batch8 as cb  # noqa: E402
import indirect_calls  # noqa: E402

bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


m = re.search(r'#if defined\(REX_INDIRECT_SHARED\)\n((?://[^\n]*\n)*)(extern "C"[^\n]*RexSiteAnchor[^\n]*;)\n#else', indirect_calls.MACROS)
check(m is not None, 'the generated header declares RexSiteAnchor and does not define it')
sdk = open(os.path.join(ROOT, 'sdk', 'src', 'system', 'function_dispatcher.cpp'), encoding='utf-8').read()
check(sdk.count('void RexSiteAnchor(') == 1 and cb.sdk_anchor_on_a_page(), 'the sdk defines it once, on a page of its own')

BIN = 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-'
if not os.path.exists(BIN + 'g++.exe') or m is None:
    print('     no Switch compiler here: the link is not tried')
else:
    head = 'struct PPCContext { unsigned x; };\nextern "C" __attribute__((visibility("hidden"))) unsigned long rex_targets[2];\n'
    inline = '[[gnu::noinline, gnu::used]] inline void RexSiteAnchor(PPCContext& ctx, unsigned char*) { ctx.x = 0; }\n'
    definition = re.search(r'(extern "C" __attribute__\(\(visibility\("hidden"\)[^\n]*void RexSiteAnchor\([^\n]*\{)', sdk).group(1)
    with tempfile.TemporaryDirectory() as d:
        def run(tool, *args):
            r = subprocess.run([BIN + tool + '.exe', *args], cwd=d, capture_output=True, text=True)
            if r.returncode:
                sys.exit('%s failed: %s' % (tool, r.stderr[-800:]))
            return r.stdout

        def anchors(declaration, name):
            for i in (1, 2):
                open(os.path.join(d, 'm%d.cpp' % i), 'w').write(
                    head + declaration.replace('uint8_t', 'unsigned char') + '\nextern "C" [[gnu::visibility("default")]] long enter%d() {\n'
                    '  long a;\n  __asm__("adrp %%0, %%1" : "=r"(a) : "S"(&RexSiteAnchor));\n'
                    '  rex_targets[%d] = (unsigned long)&RexSiteAnchor;\n  return a;\n}\n' % (i, i - 1))
                run('g++', '-std=gnu++20', '-O2', '-fPIE', '-ffunction-sections', '-fvisibility=hidden', '-c', 'm%d.cpp' % i, '-o', 'm%d.o' % i)
                run('ld', '-r', '--force-group-allocation', 'm%d.o' % i, '-o', 'merged%d.o' % i)
                run('objcopy', '--localize-hidden', 'merged%d.o' % i, 'module%d.o' % i)
            open(os.path.join(d, 'main.cpp'), 'w').write(
                head + 'unsigned long rex_targets[2] = {};\n' + definition.replace('uint8_t', 'unsigned char') + ' ctx.x = base[0]; }\n'
                'extern "C" long enter1();\nextern "C" long enter2();\nextern "C" long _start() { return enter1() - enter2(); }\n')
            run('g++', '-std=gnu++20', '-O2', '-fPIE', '-c', 'main.cpp', '-o', 'main.o')
            run('ld', '-pie', '-e', '_start', 'main.o', 'module1.o', 'module2.o', '-o', name)
            return [int(line.split()[0], 16) for line in run('nm', name).splitlines() if 'RexSiteAnchor' in line]

        new = anchors(m.group(2), 'new.elf')
        check(len(new) == 1 and new[0] % 4096 == 0, 'two linked modules use one RexSiteAnchor, at the start of a page: %s' % ['%X' % a for a in new])
        old = anchors(inline, 'old.elf')
        check(len(old) == 3, 'the inline function of before: each module has its own (%s)' % ['%X' % a for a in old])
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
