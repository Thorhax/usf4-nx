#!/usr/bin/env python3
"""Builds XenosRecomp's shader_recompiler.cpp (app/thirdparty/reblue-XenosRecomp, as the PC build does: RENUT_RECOMP) with a test's
own main on the host, for the tests of single microcode instructions (xenos_recomp_alu_test.py). No game data, no DXC."""
import os
import subprocess

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(TOOLS)
RECOMP = os.path.join(ROOT, 'app', 'thirdparty', 'reblue-XenosRecomp')
CLANG = os.environ.get('CLANG_BIN', 'C:/devkitPro/msys2/clang64/bin' if os.name == 'nt' else '')
CXX = os.path.join(CLANG, 'clang++' + ('.exe' if os.name == 'nt' else '')) if CLANG else 'clang++'


def available():
    return os.path.isfile(CXX) or not CLANG


def build(folder, main_text):
    """The test's executable in folder, from its main (which may include "shader_recompiler.h")."""
    env = dict(os.environ)
    if CLANG:
        env['PATH'] = CLANG + os.pathsep + env.get('PATH', '')
    main = os.path.join(folder, 'main.cpp')
    open(main, 'w', encoding='utf-8').write(main_text)
    exe = os.path.join(folder, 'test' + ('.exe' if os.name == 'nt' else ''))
    source = os.path.join(RECOMP, 'XenosRecomp')
    subprocess.run([CXX, '-std=c++20', '-O1', '-w', '-static', '-fms-extensions', '-fexperimental-library', '-DRENUT_RECOMP',
                    '-DFMT_HEADER_ONLY', '-DXXH_INLINE_ALL', '-DNOMINMAX', '-D_CRT_SECURE_NO_WARNINGS', '-include',
                    os.path.join(source, 'pch.h'), '-I', source] +
                   [a for d in ('fmt/include', 'xxHash', 'zstd/lib', 'smol-v/source', 'dxc-bin/inc')
                    for a in ('-I', os.path.join(RECOMP, 'thirdparty', d))] +
                   [main, os.path.join(source, 'shader_recompiler.cpp'), '-o', exe], check=True, env=env)
    return exe


def run(exe, **switches):
    """What it prints with these translator switches set (None: unset)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('DMC_RECOMP', 'RENUT_RECOMP', 'SD_RECOMP', 'ASURA_'))}
    env.update({k: v for k, v in switches.items() if v is not None})
    return subprocess.run([exe], capture_output=True, text=True, env=env, check=True).stdout
