#!/usr/bin/env python3
"""Port 918 (evil_within-nx dbd9f88a): tools/switch_shaders.ps1 -PcBuild (default: app\\out\\pc, as before).
Checks the script text, and parses it with PowerShell's parser when powershell is available.
Run: python tools/tests/peers_tew_918_switch_shaders_test.py
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
P = os.path.join(ROOT, 'tools', 'switch_shaders.ps1')
s = open(P, encoding='utf-8').read().replace('\r\n', '\n')
fails = 0


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


check('[string]$PcBuild = ""' in s, 'parameter, default empty')
check('$pcDir = if ($PcBuild) { $PcBuild } else { Join-Path $root "app\\out\\pc" }' in s, 'empty = the old folder')
check('Join-Path $pcDir "xenos_recomp\\build\\XenosRecomp\\XenosRecomp.exe"' in s, 'translator from $pcDir')
check('renut_switch_shader_cache.py --pc $pcDir' in s and '--pc app\\out\\pc' not in s, 'cache tool from $pcDir')
check('app\\out\\pc\\xenos_recomp' not in s, 'no hard-coded translator path left')
check('elseif (Test-Path "C:\\Python314\\python.exe")' in s and 'else { "python" }' in s, 'python fallback after $env:PY and C:\\Python314')
ps = shutil.which('powershell')
if ps:
    cmd = ('$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile(\'%s\',[ref]$null,[ref]$e); exit $e.Count' % P)
    check(subprocess.run([ps, '-NoProfile', '-Command', cmd], capture_output=True).returncode == 0, 'parses')
if not fails:
    print('peers_tew_918_switch_shaders_test: ok')
sys.exit(1 if fails else 0)
