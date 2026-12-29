"""Game-code idea 71 (tools/pgo_hot_edges.py): app/config/hot_edges.txt holds `caller callee` pairs of generated
function names in the form tools/inline_leaves.py --hot reads, no function its own callee, no pair twice.

    python tools/tests/pgo_hot_edges_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    pairs = []
    for line in open(os.path.join(ROOT, 'app', 'config', 'hot_edges.txt'), encoding='utf-8'):
        parts = line.split('#', 1)[0].split()
        if not parts:
            continue
        if len(parts) != 2 or not all(re.fullmatch(r'sub_[0-9A-F]{8}', p) for p in parts):
            sys.exit('FAIL: not a pair of generated functions: %r' % line)
        if parts[0] == parts[1]:
            sys.exit('FAIL: a function its own hot callee: %r' % line)
        pairs.append(tuple(parts))
    if len(set(pairs)) != len(pairs):
        sys.exit('FAIL: a pair twice')
    tool = open(os.path.join(ROOT, 'tools', 'inline_leaves.py'), encoding='utf-8').read()
    if "hot.setdefault(parts[1], set()).add(parts[0])" not in tool:
        sys.exit('FAIL: tools/inline_leaves.py reads the list another way')
    print('pgo_hot_edges_test: OK (%d edges)' % len(pairs))


if __name__ == '__main__':
    main()
