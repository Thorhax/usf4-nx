"""Game-code idea 72 (tools/indirect_no_cache.py, tools/indirect_calls.py): which census sites count as polymorphic, and
that indirect_calls.py writes them without the one-entry cache.

    python tools/tests/indirect_no_cache_test.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import indirect_no_cache as nc  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CENSUS = '''# banjo-nx indirect call census (cumulative): <function> <site> <calls> <target>:<calls>... other:<calls>
82210630 2 62053459 822124A8:788415 82212FC8:763284 822108B8:776422 82210A70:7666607 other:52058731
82689A40 0 109025467 82678260:109025467 other:0
8249C960 0 18741635 82000000:4441767 82000100:4000000 other:10299868
82000000 3 90000 82000010:10000 other:80000
82490E38 1 1000000 82000020:500000 other:500000
'''


def main():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'census.txt')
        open(p, 'w').write(CENSUS)
        rows = nc.polymorphic(p, 100000, 0.5)
    got = [(fn, site) for _, fn, site, _ in rows]
    # the dominant site stays cached, a quiet site (under 100k calls) stays, exactly half is not "under half"
    if got != [('82210630', 2), ('8249C960', 0)]:
        sys.exit('FAIL: %s' % got)
    tool = open(os.path.join(ROOT, 'tools', 'indirect_calls.py'), encoding='utf-8').read()
    for need in ("'indirect_no_cache.txt'", "(function, site) in no_cache", 'RENUT_INDIRECT_NO_CACHE',
                 '#define REX_CALL_INDIRECT_FUNC_AT_NC(function, site, x) REX_CALL_INDIRECT_FUNC(x)'):
        if need not in tool:
            sys.exit('FAIL: tools/indirect_calls.py lacks %s' % need)
    print('indirect_no_cache_test: OK')


if __name__ == '__main__':
    main()
