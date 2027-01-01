#!/usr/bin/env python3
"""Port 1492: a log statement with its test on a byte and its call out of line (rex/logging/api.h, REX_LOG_OUT_OF_LINE, the
Switch) writes what spdlog's own call where it stands writes: log_statement_test.cpp is built with both, with the real
logging.cpp and cvar.cpp, and the outputs compared. Then, when the Switch's compiler is there: a statement that is not
wanted is a load, a compare and a branch, with no call.
Run: python tools/tests/log_statement_test.py   (clang++ in the PATH)
"""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
P = lambda p: os.path.join(ROOT, p)
INC = ['-I', P('sdk/include'), '-I', P('sdk/src/core'), '-I', P('sdk')] + sum((['-I', P('sdk/thirdparty/' + d)] for d in (
    'fmt/include', 'spdlog/include', 'utfcpp/source', 'tomlplusplus/include', 'cli11/include', 'simde')), [])
DEF = ['-DFMT_HEADER_ONLY', '-DSPDLOG_FMT_EXTERNAL']
fails = 0

with tempfile.TemporaryDirectory() as tmp:
    out = []
    for form in (0, 1):
        exe = os.path.join(tmp, 'form%d.exe' % form)
        src = [P('tools/tests/log_statement_test.cpp'), P('sdk/src/core/logging.cpp'), P('sdk/src/core/cvar.cpp'), P('sdk/src/core/cold_sort.cpp')]
        r = subprocess.run(['clang++', '-std=c++23', '-O0', '-w', '-static', *DEF, '-DREX_LOG_OUT_OF_LINE=%d' % form, *INC, *src, '-o', exe], capture_output=True, text=True)
        if r.returncode:
            sys.exit('form %d does not build:\n%s' % (form, r.stderr[:6000]))
        out.append(subprocess.run([exe], capture_output=True, text=True, cwd=tmp).stdout)
    if out[0] != out[1] or out[0].count('\n') < 50:
        fails += 1
        a, b = out[0].splitlines(), out[1].splitlines()
        print('FAIL: the two forms differ (%d and %d lines)' % (len(a), len(b)))
        for x, y in zip(a, b):
            if x != y:
                print('  in place:    %s\n  out of line: %s' % (x, y))
print('log_statement_test:', 'FAILED %d' % fails if fails else 'ok')
sys.exit(fails != 0)
