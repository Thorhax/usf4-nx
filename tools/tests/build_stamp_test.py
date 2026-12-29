#!/usr/bin/env python3
"""Port 936 (mua2-nx d16a208d): app/cmake/build_stamp.cmake's CODE_ONLY stamp, run on a throw-away git repository.

  code commit, then a docs commit:    CODE_ONLY=1 -> the code commit, no "+changes"; CODE_ONLY=0 -> the docs commit (the old HEAD stamp)
  an uncommitted docs / *.md edit:    no "+changes" with CODE_ONLY=1, "+changes" with 0
  an uncommitted code edit:           "+changes" in both
  a repository with docs only:        falls back to HEAD (not "no-git")
  no git repository:                  "no-git"
  the header is rewritten only when its text changes.

    python tools/tests/build_stamp_test.py
"""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
SCRIPT = os.path.join(ROOT, 'app', 'cmake', 'build_stamp.cmake')
VS = r'C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'
CMAKE = VS if os.path.exists(VS) else shutil.which('cmake')  # the VS one: the MSYS2 cmake mangles Windows paths
FAILS = []
ENV = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.invalid', GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.invalid')


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print('FAIL:', what)


def git(repo, *a):
    return subprocess.run(['git', '-C', repo] + list(a), env=ENV, capture_output=True, text=True, check=True).stdout.strip()


def write(repo, rel, text):
    p = os.path.join(repo, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w').write(text)


def stamp(repo, out, code_only=None):
    cmd = [CMAKE, f'-DOUT={out}', f'-DROOT={repo}', '-DKIND=switch', '-DNAME=game']
    if code_only is not None:
        cmd.append(f'-DCODE_ONLY={code_only}')
    cmd += ['-P', SCRIPT]
    subprocess.run(cmd, check=True, capture_output=True)
    return re.search(r'build ([0-9a-z-]+(?:\+changes)?)"', open(out).read()).group(1)


tmp = tempfile.mkdtemp()
try:
    repo = os.path.join(tmp, 'r')
    os.makedirs(repo)
    git(repo, 'init', '-q')
    write(repo, 'src/a.cpp', 'int a;\n')
    git(repo, 'add', '-A'); git(repo, 'commit', '-q', '-m', 'code')
    code = git(repo, 'rev-parse', '--short=10', 'HEAD')
    write(repo, 'docs/notes.md', 'x\n')
    git(repo, 'add', '-A'); git(repo, 'commit', '-q', '-m', 'docs')
    head = git(repo, 'rev-parse', '--short=10', 'HEAD')
    check(code != head, 'two different commits')
    out = os.path.join(tmp, 'o', 'stamp.h')
    os.makedirs(os.path.dirname(out))
    check(stamp(repo, out) == code, 'default: the last code commit')
    check(stamp(repo, out, 1) == code, 'CODE_ONLY=1: the last code commit')
    check(stamp(repo, out, 0) == head, 'CODE_ONLY=0: HEAD, as before')
    m1 = os.path.getmtime(out)
    stamp(repo, out, 0); 
    write(repo, 'docs/notes.md', 'edited\n')
    check(stamp(repo, out, 1) == code, 'a docs edit: no +changes')
    check(stamp(repo, out, 0) == head + '+changes', 'a docs edit: +changes with the old stamp')
    write(repo, 'README.md', 'r\n'); git(repo, 'add', 'README.md'); git(repo, 'commit', '-q', '-m', 'md')
    write(repo, 'README.md', 'r2\n')
    check(stamp(repo, out, 1) == code, 'a *.md edit: no +changes')
    git(repo, 'checkout', '-q', '--', 'README.md', 'docs/notes.md')
    write(repo, 'src/a.cpp', 'int a2;\n')
    check(stamp(repo, out, 1) == code + '+changes', 'a code edit: +changes')
    check(stamp(repo, out, 0).endswith('+changes'), 'a code edit: +changes with the old stamp')
    git(repo, 'checkout', '-q', '--', 'src/a.cpp')
    # unchanged text: the file is not rewritten
    stamp(repo, out, 1)
    m1 = os.stat(out).st_mtime_ns
    stamp(repo, out, 1)
    check(os.stat(out).st_mtime_ns == m1, 'an unchanged stamp does not rewrite the header')
    # docs-only repository: fall back to HEAD
    r2 = os.path.join(tmp, 'd'); os.makedirs(r2); git(r2, 'init', '-q')
    write(r2, 'docs/x.md', 'x\n'); git(r2, 'add', '-A'); git(r2, 'commit', '-q', '-m', 'docs only')
    check(stamp(r2, out, 1) == git(r2, 'rev-parse', '--short=10', 'HEAD'), 'docs only: falls back to HEAD')
    # no repository
    r3 = os.path.join(tmp, 'n'); os.makedirs(r3)
    check(stamp(r3, out, 1) == 'no-git', 'no git: no-git')
finally:
    shutil.rmtree(tmp, ignore_errors=True)

if FAILS:
    sys.exit(1)
print('build_stamp_test: OK')
