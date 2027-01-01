#!/usr/bin/env python3
"""Port 792: rex/perf/report_interval.h, the time a Switch profile report covers (pgr3-nx's finding). With a host compiler: the interval
runs from the last read and takes in the report's own time, the key's old form gives the caller's figure, and a first read, a clock that did
not move or a zero never divide by zero. Without one, the profiler still calls it in Report() and reads the key.

    python tools/tests/report_interval_test.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
bad = 0


def check(what, ok):
    global bad
    print('  %s  %s' % ('ok  ' if ok else 'FAIL', what))
    if not ok:
        bad += 1


perf = open(os.path.join(BASE, 'sdk', 'src', 'ui', 'switch_perf.cpp'), encoding='utf-8').read()
body = perf[perf.index('void Report(u64 elapsed_ticks'):]
check('Report() takes its interval from ReportInterval before anything uses it',
      re.search(r'\{\s*elapsed_ticks = g_report_interval\.Take\(elapsed_ticks, armGetSystemTick\(\), g_report_exact_interval\);\s*const double seconds',
                body) is not None)
check('the key switch_profile_exact_interval is read, on unless false or 0',
      re.search(r'GetFlagByName\("switch_profile_exact_interval"\);\s*g_report_exact_interval = !\(value == "false" \|\| value == "0"\);', perf) is not None)

cxx = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
if cxx:
    code = r'''#include <cstdio>
#include "rex/perf/report_interval.h"
int main() {
  rex::perf::ReportInterval a, b;
  // startup read at 100 (given 1); a report ends at 150; the next read at 1150, the loop's figure 1000
  unsigned long long r[8];
  r[0] = a.Take(1, 100, true);
  r[1] = a.Take(1000, 1150, true);    // 1050: the report's 50 ticks are in
  r[2] = b.Take(1, 100, false);
  r[3] = b.Take(1000, 1150, false);   // 1000: as before
  r[4] = a.Take(7, 1150, true);       // the clock did not move: the caller's figure
  r[5] = a.Take(0, 1100, true);       // went back and zero: 1, no division by zero
  r[6] = a.Take(5, 2100, true);       // from the last read (1100): 1000
  rex::perf::ReportInterval c;
  r[7] = c.Take(0, 0, true);
  std::printf("%llu %llu %llu %llu %llu %llu %llu %llu", r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]);
}
'''
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'ri.cpp')
        open(path, 'w').write(code)
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        p = subprocess.run([cxx, '-std=c++20', '-O1', '-I', os.path.join(BASE, 'sdk', 'include'), '-o', os.path.join(d, 'ri.exe'), path],
                           capture_output=True, text=True, env=env)
        check('the header compiles on its own', p.returncode == 0 or print(p.stderr[:1500]))
        if not p.returncode:
            got = subprocess.run([os.path.join(d, 'ri.exe')], capture_output=True, text=True, env=env).stdout
            check('intervals from the last read, the old form, and the guards: ' + got, got == '1 1050 1 1000 7 1 1000 1')
else:
    print('        (no host compiler here: the header not run)')
print('ALL OK' if not bad else 'FAILED: %d' % bad)
sys.exit(1 if bad else 0)
