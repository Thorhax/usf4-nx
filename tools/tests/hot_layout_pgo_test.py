"""Game-code idea 67 (tools/hot_layout.py --make-list-pgo): app/config/hot_functions.txt names generated functions only,
none of the copies' lists (in place their originals never run), each once.

    python tools/tests/hot_layout_pgo_test.py
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    names = [l.strip() for l in open(os.path.join(ROOT, 'app', 'config', 'hot_functions.txt'), encoding='utf-8')
             if l.strip() and not l.startswith('#')]
    if not names:
        print('hot_layout_pgo_test: OK (no list)')
        return
    # Port 979 (banjo-nx's sync): a game whose generated functions keep names (N&B: debugHookCall, meInternalAlloc)
    # lists them by name; any C name is a function's (sub_<ADDRESS> or not).
    bad = [n for n in names if not re.fullmatch(r'[A-Za-z_]\w*', n)]
    if bad:
        sys.exit('FAIL: not a generated function: %s' % bad[:3])
    if len(set(names)) != len(names):
        sys.exit('FAIL: a name twice')
    copies = set()
    for lst in glob.glob(os.path.join(ROOT, 'app', 'src', 'cpu', 'hot', 'localized*.txt')):
        copies |= {'sub_' + m.upper() for m in re.findall(r'^\s*([0-9A-Fa-f]{8})\b', open(lst, encoding='utf-8').read(),
                                                          re.M)}
    both = sorted(set(names) & copies)
    if both:
        sys.exit('FAIL: copies listed hot as generated functions: %s' % both[:3])
    print('hot_layout_pgo_test: OK (%d functions)' % len(names))


if __name__ == '__main__':
    main()
