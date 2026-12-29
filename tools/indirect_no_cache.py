"""renut-ultimate (2026-12-09, game-code idea 72; docs/game-code-ideas.md): the polymorphic indirect call sites, from a
PC census, for tools/indirect_calls.py's no-cache form.

The one-entry site cache (blur-nx's CG-08, tools/indirect_calls.py) keeps a site's first target: a call of that
target takes the cached function, any other one the plain lookup behind the cache's load and compare. At a site whose
targets change from call to call that compare is paid at nearly every call for nothing. This tool lists the sites of a
census (`<function> <site> <calls> <target>:<calls>... other:<calls>`, banjo-nx's indirect call census) with at least
--min-calls calls whose busiest target takes less than --max-top of them; indirect_calls.py writes them as
REX_CALL_INDIRECT_FUNC_AT_NC (the plain lookup; the census and promotions still reach them). Where the code looks a
target up, not what it calls: exact. Beautiful Katamari's census: 39 sites, 13.5 % of the indirect calls.

    python tools/indirect_no_cache.py <census.txt> --out app/indirect_no_cache.txt [--min-calls 100000] [--max-top 0.5]
"""
import argparse
import os


def polymorphic(census, min_calls, max_top):
    rows = []
    for line in open(census, encoding='utf-8'):
        p = line.split()
        if not p or line.startswith('#') or len(p) < 3:
            continue
        fn, site, calls = p[0], int(p[1]), int(p[2])
        top = max((int(x.split(':')[1]) for x in p[3:] if not x.startswith('other:')), default=0)
        if calls >= min_calls and top < max_top * calls:
            rows.append((calls, fn.upper(), site, top / calls))
    return sorted(rows, reverse=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('census')
    ap.add_argument('--out', required=True)
    ap.add_argument('--min-calls', type=int, default=100000)
    ap.add_argument('--max-top', type=float, default=0.5)
    a = ap.parse_args()
    rows = polymorphic(a.census, a.min_calls, a.max_top)
    with open(a.out, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# renut-ultimate (game-code idea 72, tools/indirect_no_cache.py): the polymorphic indirect call sites of a PC\n'
                '# census (%s; at least %d calls, the busiest target under %g of them): tools/indirect_calls.py writes them\n'
                '# without the one-entry site cache. <function> <site>  # calls, busiest target\'s share\n'
                % (os.path.basename(a.census), a.min_calls, a.max_top))
        for calls, fn, site, share in rows:
            f.write('%s %d  # %d calls, %.1f %%\n' % (fn, site, calls, 100 * share))
    print('indirect_no_cache: %d polymorphic sites' % len(rows))


if __name__ == '__main__':
    main()
