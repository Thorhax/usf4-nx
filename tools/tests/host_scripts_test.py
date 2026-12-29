#!/usr/bin/env python3
"""Ports 1155 to 1158: the small fixes for porters.
  - tools/build_host.bat and cfg_host.bat build this repository's sdk/ (no drive letter in them), and the run and build
    scripts take another PC's paths from the environment;
  - tools/run_pc.ps1's -Extra keeps a quoted path with a space whole (the script's own expression, run by PowerShell);
  - the keys the SDK reads by name are defined by the app or the SDK;
  - the look-aheads' self-test skips itself, and its caller knows the answer.
  python tools/tests/host_scripts_test.py
"""
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
bad = []


def read(*p):
    return open(os.path.join(ROOT, *p), encoding='utf-8', errors='replace').read()


for f in ('build_host.bat', 'cfg_host.bat'):
    if re.search(r'\b[A-Z]:[\\/]', read('tools', f)):
        bad.append(f + ': a drive letter')
for f, names in (('pc_env.bat', ('VSROOT', 'PYROOT', 'LLVM_BIN')), ('build_switch.bat', ('VSROOT', 'PYROOT'))):
    for n in names:
        if 'if "%%%s%%"=="" set "%s=' % (n, n) not in read('tools', f):
            bad.append('%s: %s cannot be set from outside' % (f, n))
for f in ('run_ryujinx.ps1', 'run_ryujinx_rdc.ps1'):
    for n in ('RENUT_RYU_EXE', 'RENUT_RYU_DATA', 'RENUT_DOTNET_ROOT'):
        if '$env:' + n not in read('tools', f):
            bad.append('%s: no %s' % (f, n))

split = re.search(r"@\(\[regex\]::Matches\(\$Extra, .*\)\)?", read('tools', 'run_pc.ps1'))
shell = shutil.which('powershell') or shutil.which('pwsh')
if not split:
    bad.append("run_pc.ps1: -Extra's expression not found")
elif shell:
    for extra, want in (('--a=1  --p="D:/x y/z" "--q=C:/a b" --c', '--a=1|--p=D:/x y/z|--q=C:/a b|--c'), ('', '')):
        r = subprocess.run([shell, '-NoProfile', '-Command', "$Extra='%s'; (%s) -join '|'" % (extra, split.group(0))],
                           capture_output=True, text=True)
        if r.stdout.strip() != want:
            bad.append('-Extra %r: %r %s' % (extra, r.stdout.strip(), r.stderr[:200]))

defined, asked = set(), {}
for top in ('app/src', 'sdk/src'):
    for dp, _, fs in os.walk(os.path.join(ROOT, top)):
        for f in fs:
            if f.endswith(('.cpp', '.h', '.inc')):
                t = read(dp, f)
                defined |= set(re.findall(r'REXCVAR_DEFINE_\w+\(\s*(\w+)', t))
                if f in ('switch_perf.cpp', 'exception_handler_switch.cpp'):
                    asked.update((k, f) for k in re.findall(r'GetFlagByName\("(\w+)"\)', t))
if len(asked) < 5:
    bad.append('the names switch_perf.cpp asks for were not found')
bad += ['%s: reads %s, which nothing defines' % (f, k) for k, f in asked.items() if k not in defined]

test = read('sdk', 'src', 'core', 'exception_handler_switch.cpp')
if 'return 0xFFFFFFFEu;' not in test or 'v == 0xFFFFFFFEu' not in read('app', 'src', 'renut_engine', 'gpu', 'banjo_renut_tuning.cpp'):
    bad.append("the look-aheads' self-test: the answer 'not tried'")

print('\n'.join(bad) if bad else 'host_scripts_test: ok')
sys.exit(1 if bad else 0)
