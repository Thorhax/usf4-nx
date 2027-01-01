"""Port 716 (2026-12-11): tools/indirect_promotions.py --merge keeps every promotion of the old list, chains the census's
targets after a site's own (three at most) and adds the sites only the census shows; tools/ult_port_sync.py skips
Katamari's census and profile lists.

    python tools/tests/indirect_promotions_merge_test.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    bad = []
    with tempfile.TemporaryDirectory() as d:
        gen = os.path.join(d, 'gen')
        os.makedirs(gen)
        open(os.path.join(gen, 'x_recomp.0.cpp'), 'w').write(
            ''.join('DEFINE_REX_FUNC(sub_%08X) {\n}\n' % (0x82000000 + 16 * k) for k in range(1, 8)))
        old = os.path.join(d, 'old.txt')
        open(old, 'w').write('# the old list\n'
                             '82000000 0 82000010 82000020   # census A\n'
                             '82000000 1 82000030   # census A\n')
        census = os.path.join(d, 'census.txt')
        # site 0's misses go to a third target (it gets it, after its own two); site 1's to two more (only room for
        # two: three at most); site 2 is new.
        open(census, 'w').write('# census of the promoted build\n'
                                '82000000 0 1000 82000040:1000 other:0\n'
                                '82000000 1 1000 82000050:600 82000060:400 other:0\n'
                                '82000000 2 1000 82000070:1000 other:0\n')
        out = os.path.join(d, 'merged.txt')
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'indirect_promotions.py'), '--census', census,
                            '--gen', gen, '--out', out, '--min-single', '90', '--min-share', '0', '--merge', old],
                           capture_output=True, text=True)
        if r.returncode:
            bad.append('the merge failed: ' + r.stderr[-400:])
        else:
            rows = {tuple(l.split('#')[0].split()[:2]): l.split('#')[0].split()[2:]
                    for l in open(out).read().split('\n') if l and not l.startswith('#')}
            want = {('82000000', '0'): ['82000010', '82000020', '82000040'],
                    ('82000000', '1'): ['82000030', '82000050', '82000060'],
                    ('82000000', '2'): ['82000070']}
            if rows != want:
                bad.append('merged rows: %s, want %s' % (rows, want))
            if '# the old list' not in open(out).read():
                bad.append('the old list\'s header is lost')
    sync = open(os.path.join(ROOT, 'tools', 'ult_port_sync.py'), encoding='utf-8').read()
    for p in ('app/indirect_promotions', 'app/indirect_no_cache', 'app/config/hot_edges.txt',
              'app/config/hot_functions.txt', 'app/src/cpu/hot/localized', "'pgo-inplace/'"):
        if p not in sync.split('SKIP_PREFIX = (', 1)[1].split(')', 1)[0]:
            bad.append('ult_port_sync.py does not skip ' + p)
    if bad:
        print('\n'.join('FAIL: ' + b for b in bad))
        sys.exit(1)
    print('indirect_promotions_merge_test: OK')


if __name__ == '__main__':
    main()
