#!/usr/bin/env python3
"""Port 1054 (BAO-NX, 2026-12-26): tools/pgo_keep_lines.py gives every unchanged line behind a mark its recorded number, never writes a mark
into a macro, a comment, a raw string or an open bracket, and takes its marks out again.
    python tools/tests/pgo_keep_lines_test.py
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, 'tools', 'pgo_keep_lines.py')
bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


OLD = '''#include <x>
int a() { return 1; }
#define M(x) \\
  one(x); \\
  two(x)
int b() {
  return call(1,
              2);
}
/* a comment
   of three
   lines */
int c() { return 3; }
const char* s = R"(raw (
text
)";
int d() { return '(' + 4; }
int e() { return 5; }
'''
NEW = (OLD.replace('int a()', '// new\n// new\nint a()').replace('  one(x); \\\n', '  zero(x); \\\n  one(x); \\\n')
       .replace('call(1,\n', 'call(0,\n 1,\n').replace('   of three\n', '   of three or\n   four\n').replace('text\n', 'more\ntext\n')
       .replace("int d() { return '(' + 4; }\n", ''))


def numbered(text):
    """[(the number the compiler gives the line, the line)]"""
    out, n = [], 1
    for l in text.split('\n'):
        m = re.match(r'#line (\d+)', l)
        if m:
            n = int(m[1])
            continue
        out.append((n, l))
        n += 1
    return out


def git(d, *a):
    r = subprocess.run(['git', '-C', d, '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'core.autocrlf=false', *a], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, 'f.cpp')
    git(d, 'init', '-q')
    open(path, 'w', newline='\n').write(OLD)
    git(d, 'add', 'f.cpp')
    git(d, 'commit', '-q', '-m', 'recorded')
    for nl in ('\n', '\r\n'):
        open(path, 'w', newline=nl).write(NEW)
        before = open(path, 'rb').read()
        for _ in range(2):  # (the second run takes the first one's marks out and gives the same)
            r = subprocess.run([sys.executable, TOOL, 'HEAD', path], capture_output=True, text=True)
        text = open(path, newline='').read()
        check(r.returncode == 0 and ('\r\n' in text) == (nl == '\r\n') and text.count('\r\n') in (0, text.count('\n')), 'runs, keeps the line ends: ' + r.stdout.strip()[-40:])
        old_at = {l: n for n, l in enumerate(OLD.split('\n'), 1)}
        got = {l: n for n, l in numbered(text.replace('\r\n', '\n'))}
        check(all(got[f] == old_at[f] for f in ('int a() { return 1; }', 'int b() {', 'int c() { return 3; }', 'int e() { return 5; }')),
              'the functions have their recorded lines: %s' % {f[:7]: (got[f], old_at[f]) for f in got if f.startswith('int ')})
        lines = text.replace('\r\n', '\n').split('\n')
        check(not any(l.startswith('#line') and (lines[i - 1].endswith('\\') or lines[i + 1].strip() in ('2);', 'lines */', 'text', ')";', 'two(x)'))
                      for i, l in enumerate(lines)), 'no mark inside a macro, a call, a comment or a raw string')
        r = subprocess.run([sys.executable, TOOL, '--remove', path], capture_output=True, text=True)
        check(open(path, 'rb').read() == before, 'the marks come out again')
    r = subprocess.run([sys.executable, TOOL, 'HEAD', os.path.join(d, 'none.cpp')], capture_output=True, text=True)
    check(r.returncode != 0, 'a file that is not there: an error')
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
