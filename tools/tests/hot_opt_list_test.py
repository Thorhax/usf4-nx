#!/usr/bin/env python3
"""Port 800: app/src/cpu/hot/banjo_hot_opt.inc, the hot roots given other compiler options (a declaration with an optimize
attribute before each definition). Checks each line's form, no root twice, and that every option keeps results exact (no
fast-math family, no contraction change): the user's OK (2026-12-16) covers flags that keep results exact only.
Run: python tools/tests/hot_opt_list_test.py [FILE]"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT = os.path.join(HERE, '..', '..', 'app', 'src', 'cpu', 'hot', 'banjo_hot_opt.inc')
LINE = re.compile(r'^extern "C" __attribute__\(\(optimize\(((?:"[^"]+"(?:, )?)+)\)\)\) REX_FUNC\((sub_[0-9A-F]{8})\);$')
# options that keep results exact: optimisation levels and passes that do not touch floating-point rules
OK = re.compile(r'^(O[0-3s]|(no-)?(tree-pre|gcse|tree-vectorize|unroll-loops|peel-loops|ipa-cp-clone|inline-functions|'
                r'tree-loop-distribute-patterns|predictive-commoning|split-loops|tree-partial-pre|schedule-insns2?|'
                r'tree-loop-vectorize|tree-slp-vectorize|version-loops-for-strides|ipa-cp|optimize-sibling-calls))$')
BAD = re.compile(r'fast-math|unsafe-math|associative-math|reciprocal-math|finite-math|signed-zeros|trapping-math|'
                 r'fp-contract|rounding-math|cx-limited|excess-precision|Ofast', re.I)


def check(text):
    errs, seen = [], set()
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith('//'):
            continue
        m = LINE.match(line)
        if not m:
            errs.append(f'line {n}: not a root declaration: {line[:100]}')
            continue
        opts = re.findall(r'"([^"]+)"', m.group(1))
        for o in opts:
            if BAD.search(o) or not OK.match(o):
                errs.append(f'line {n}: option "{o}" is not on the exact list')
        if m.group(2) in seen:
            errs.append(f'line {n}: {m.group(2)} twice')
        seen.add(m.group(2))
    return errs, len(seen)


def selftest():
    good = 'extern "C" __attribute__((optimize("O2", "no-tree-pre"))) REX_FUNC(sub_82210500);'
    assert check(good)[0] == [] and check(good)[1] == 1
    assert check(good + '\n' + good)[0], 'a root twice must fail'
    assert check(good.replace('"no-tree-pre"', '"fast-math"'))[0], 'fast-math must fail'
    assert check(good.replace('"O2"', '"Ofast"'))[0], 'Ofast must fail'
    assert check('int x;')[0], 'other lines must fail'


def tools_skip_it():
    """The post pass reads the list as what it is, compiler options, not hooks: tools/hook_bypass_check.py (port 291's check in
    localize_native.py) finds no hook in it (before the fix its 267 declarations took the job roots out of the copies)."""
    import tempfile
    sys.path.insert(0, os.path.join(HERE, '..'))
    import hook_bypass_check
    with tempfile.TemporaryDirectory(dir=HERE) as d:  # (on the repository's drive: the parser names paths relative to it)
        line = 'extern "C" __attribute__((optimize("O2", "no-tree-pre"))) REX_FUNC(sub_82210500);\n'
        open(os.path.join(d, 'banjo_hot_opt.inc'), 'w').write(line)
        open(os.path.join(d, 'other.inc'), 'w').write(line)
        got = hook_bypass_check.hooked(d)
    assert '82210500' in got and all('banjo_hot_opt.inc' not in v for v in got.values()), got


def main():
    selftest()
    tools_skip_it()
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
    if not os.path.exists(path):
        print('hot_opt_list_test: no list (a game without one): PASS')
        return 0
    errs, n = check(open(path, encoding='utf-8').read())
    for e in errs:
        print(e)
    print(f'hot_opt_list_test: {n} roots: {"FAIL" if errs else "PASS"}')
    return 1 if errs else 0


if __name__ == '__main__':
    sys.exit(main())
