"""Game-code ideas 23, 24 and 27 (tools/switch_hot_bulk.py --pgo): the options are there, a PGO line keeps its function
through --merge's small prune when its share is high enough, and the bulk list's PGO lines are well formed.

    python tools/tests/switch_hot_bulk_pgo_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def pruned(line, min_instructions=40, small_keep_samples=50, small_keep_share=0.005):
    """The prune of tools/switch_hot_bulk.py --merge, as written there."""
    m = re.match(r'\s*([0-9A-Fa-f]{8}) (\d+) console samples, (\d+) instructions', line)
    pg = re.search(r'PGO ([0-9.]+) %', line)
    return bool(m and int(m.group(3)) < min_instructions and int(m.group(2)) < small_keep_samples
                and not (pg and float(pg.group(1)) / 100 >= small_keep_share))


def main():
    tool = open(os.path.join(ROOT, 'tools', 'switch_hot_bulk.py'), encoding='utf-8').read()
    for opt in ('--pgo', '--pgo-min-share', '--pgo-small-keep-share', '--pgo-caller-share', '--pgo-closure-share'):
        if "'%s'" % opt not in tool:
            sys.exit('FAIL: no %s' % opt)
    if "pg = re.search(r'PGO ([0-9.]+) %', l)" not in tool:
        sys.exit('FAIL: the prune does not read a PGO share')
    if pruned('826A13D8 0 console samples, 30 instructions, 1 direct callees, PGO 12.081 % of the arc activity'):
        sys.exit('FAIL: a busy small PGO function pruned')
    if not pruned('82000000 0 console samples, 30 instructions, 1 direct callees, PGO 0.010 % of the arc activity'):
        sys.exit('FAIL: a quiet small PGO function kept')
    bulk = open(os.path.join(ROOT, 'app', 'src', 'cpu', 'hot', 'localized_bulk.txt'), encoding='utf-8').read()
    rows = re.findall(r'^([0-9A-F]{8}) 0 console samples, \d+ instructions, \d+ direct callees, PGO ([0-9.]+) % of the arc '
                      r'activity$', bulk, re.M)
    if not rows:
        sys.exit('FAIL: no PGO rows in the bulk list')
    addrs = re.findall(r'^([0-9A-F]{8}) ', bulk, re.M)
    if len(addrs) != len(set(addrs)):
        sys.exit('FAIL: an address twice in the bulk list')
    # idea 27: the caps right after the address, where localize_native.list_entries reads options
    sys.path.insert(0, os.path.join(ROOT, 'tools'))
    import localize_native as ln
    big = [e for lst in (ln.LIST, os.path.join(ROOT, 'app', 'src', 'cpu', 'hot', 'localized_bulk.txt'))
           for e in ln.list_entries(lst) if e[1].get('closure') == '24000']
    if not big or any(e[1].get('member') != '4800' for e in big):
        sys.exit('FAIL: the bigger closures are not read as options')
    print('switch_hot_bulk_pgo_test: OK (%d PGO rows, %d bigger closures)' % (len(rows), len(big)))


if __name__ == '__main__':
    main()
