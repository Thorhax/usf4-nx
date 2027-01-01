#!/usr/bin/env python3
"""renut-ultimate (2026-12-13): what a game's threads still wait for with its prefetch rules in, and the pattern behind each wait:
the list to read when fitting the memory predictor to a game (docs/memory-predictor.md, "Fitting it to a game's patterns").

A recording (RENUT_MISS_CENSUS, logs/miss_trace.go) goes through the timing model (tools/miss_replay.cpp) with the rules, and what is
left is sorted three ways: the loads that wait, the functions, and the pointers the waits lie behind, each followed back to where
it comes from. For every pointer:
  step N P %    P % of the visits read it N bytes after the last one: an array (rule `array`), or a walk
  apart N P %   P % of the pointers it gets lie N bytes after the last one: objects at a fixed distance (rule `lines`)
  +O:W(L)       the loads that wait read at offset O behind it, W waits a visit, L accesses later: the room there is to ask earlier
  <- +F of      the pointer itself lies at offset F of what the next one points to (rules `via`, `path2`, `path3`)
  base+word     no pointer but a word the game adds a base to (rule `rel`; its step is the array's)
No step, nothing apart and no chain to an array: no rule there is reaches it, and a new kind may.

  python tools/miss_left.py TRACE.bin [TRACE.bin ...] --sites logs/miss_trace_sites.txt --gen GEN --raw RAW --replay miss_replay.exe
      [--rules app/src/cpu/hot/prefetch_ahead.txt] [--thread N] [--top 30]
"""
import argparse
import collections
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import miss_report as mr  # noqa: E402
import prefetch_ahead  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('traces', nargs='+')
    for x in ('--sites', '--gen', '--raw', '--replay'):
        ap.add_argument(x, required=True)
    ap.add_argument('--rules', default='', help="the game's rules; none: what it waits for without any")
    ap.add_argument('--thread', type=int, default=0, help='this thread only (its number from the first lines)')
    ap.add_argument('--top', type=int, default=30)
    a = ap.parse_args()
    number = {}
    for l in open(a.sites, encoding='utf-8'):
        i, _, rest = l.strip().partition(' ')
        f, _, line = rest.rpartition(' ')
        number[f, int(line)] = int(i)
    with tempfile.TemporaryDirectory() as tmp:
        sets, out = os.path.join(tmp, 'sets.txt'), os.path.join(tmp, 'left.txt')
        text, every, at = 'set none\n', os.path.join(tmp, 'all.txt'), {}
        with open(every, 'w') as f:
            f.writelines('%d %s %d 1 0 0 0\n' % (i, k[0], k[1]) for k, i in number.items())
        for s in mr.sites(every, a.gen, a.raw):
            if s['pc'] and '?' not in s['pc']:
                at.setdefault(int(s['pc'], 16), number[s['path'], s['line']])
        words = prefetch_ahead.relative_file(a.raw, at, os.path.join(tmp, 'rel.txt'))
        rel = ['--rel', os.path.join(tmp, 'rel.txt')] if words else []
        if a.rules:
            text += 'set rules\n' + ''.join('%d %s\n' % (at[x], ' '.join([k] + [prefetch_ahead.plain(v) for v in num]))
                                            for x, l in prefetch_ahead.at_loads(prefetch_ahead.load_rules(a.rules), 'miss_left').items() if x in at for k, num in l)
        open(sets, 'w').write(text)
        threads = {}
        for l in subprocess.run([a.replay] + a.traces + ['--sets', sets] + rel, capture_output=True, text=True).stdout.splitlines():
            for t, c, w in re.findall(r' (\d+):(\d+):(\d+):\d+:\d+', l):
                threads.setdefault(int(t), []).append((int(c), int(w)))
        for t, v in sorted(threads.items(), key=lambda x: -x[1][0][0]):
            print('thread %d: %.4g cycles, %.0f %% of them waiting' % (t, v[0][0], 100 * v[0][1] / v[0][0]) +
                  ('; with the rules %.4g (%+.1f %%), %.0f %% waiting' % (v[1][0], 100 * (v[1][0] - v[0][0]) / v[0][0], 100 * v[1][1] / v[1][0]) if len(v) > 1 else ''))
        if a.rules:      # the census takes the first set
            open(sets, 'w').write(text[text.index('set rules\n'):])
        drop = ['--drop', ','.join(str(t) for t in range(256) if t != a.thread)] if a.thread else []
        r = subprocess.run([a.replay] + a.traces + ['--sets', sets] + rel + drop + ['--census', a.sites, out], capture_output=True, text=True)
        if r.returncode or not os.path.isfile(out):
            sys.exit('miss_left: the replay failed: ' + r.stderr[-300:])
        S = mr.sites(out, a.gen, a.raw)
    seen, right = sum(s['n'] for s in S), sum(s['n'] for s in S if re.match(r'l|st|dcb|ic', s['insn'] or ''))
    if right < 0.9 * seen:
        sys.exit('miss_left: only %.0f %% of the recorded accesses are loads or stores in %s: not the generated code the recorder was built from' % (100 * right / max(1, seen), a.gen))
    site, total, acc = {(s['path'], s['line']): s for s in S}, sum(s['l2'] for s in S) or 1, 0
    print('\nThe loads that wait (% of what is left, and added up):')
    for s in sorted(S, key=lambda s: -s['l2'])[:a.top]:
        acc += s['l2']
        print('  %5.2f %5.1f  %-13s %s %-28s %d visits, %.2f waits a visit' % (100 * s['l2'] / total, 100 * acc / total, s['func'], s['pc'], s['insn'], s['n'], s['l2'] / max(1, s['n'])))
    by = collections.Counter()
    for s in S:
        by[s['func']] += s['l2']
    print('\nThe functions: ' + ', '.join('%s %.1f' % (k, 100 * v / total) for k, v in by.most_common(a.top)))
    print('\nThe pointers the waits lie behind, back to where they come from:')
    for s in sorted((s for s in S if s['src']), key=lambda s: -s['src'][2])[:a.top]:
        chain, q, been = [], s, set()
        while q and (q['path'], q['line']) not in been:
            been.add((q['path'], q['line']))
            src = q['src']
            chain.append('%s %s' % (q['pc'], q['insn']) + (' base+word' if q['pc'] and '?' not in q['pc'] and int(q['pc'], 16) in words else '') + (' [step %d %d %%, apart %d %d %%]' % (src[0], 100 * src[1] / max(1, q['n']), src[7][0], 100 * src[7][1] / max(1, q['n'])) if src else ''))
            up = src[8] if src else None
            if not up or up[2] < 0.4:
                break
            chain[-1] += ' <- +%d of' % up[1]
            q = site.get(up[0])
        print('  %5.2f  %s  %s' % (100 * s['src'][2] / total, s['func'], '  '.join(chain)))
        print('         %d visits: %s' % (s['n'], ' '.join('+%d:%.2f(%d)' % (o, m / max(1, s['n']), lead) for o, m, lead, _, _ in s['src'][5][:8])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
