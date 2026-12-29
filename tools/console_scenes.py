"""renut-ultimate (2026-12-14, game-code batch 5): two builds compared on the console by the CPU seconds of each thread over whole scenes.

A game that plays by itself (an attract loop with demos) shows every build the same content, but the profiler's 10 s reports cut it
at other places each run: CPU time a frame from some reports says as much about which part of a demo they hold as about the build (a
first table of batch 3 read 9 % wrong that way). This adds up whole busy scenes, each with the report before and after it: a scene's
edges fall inside those, and what lies next to it (a title screen) hardly costs anything. Two runs of one build at the console's normal
clocks came out 0.3 % apart (Beautiful Katamari, three demos, 190 s); a single idea of half a per cent can be judged by two runs.

What it takes: the same settings, clocks and start (no input) for every run, long enough for the K-th scene to end; the reports on
(log_level = "info"), the same switch_profile_stacks in all. Use the clocks players have: at boosted ones waits for memory weigh
more and instructions less.

  python tools/console_scenes.py RUN [RUN ...] [--scenes 3] [--busy 25] [--threads "Main XThread,XT@82225E10,renut render"] [-v]
RUN: a rex_profile.log, or a folder with one in it. The first is what the others are compared with."""
import argparse
import os
import re
import sys

REPORT = re.compile(r'^==== ([\d.]+) s .*?game ([\d.]+) fps')
THREAD = re.compile(r'^-- thread (\d+) "([^"]*)": CPU ([\d.]+)%')


def load(path):
    """[(seconds, fps, {thread name: CPU % of a core})], a report each; threads of one name (its part in front of '#') added up"""
    if os.path.isdir(path):
        hits = [os.path.join(d, 'rex_profile.log') for d, _, f in os.walk(path) if 'rex_profile.log' in f]
        if not hits:
            sys.exit('console_scenes: no rex_profile.log under ' + path)
        path = hits[0]
    out = []
    for line in open(path, encoding='utf-8', errors='replace'):
        m = REPORT.match(line)
        if m:
            out.append((float(m.group(1)), float(m.group(2)), {}))
            continue
        m = THREAD.match(line)
        if m and out:
            name = m.group(2).split('#')[0].split(' (')[0]
            out[-1][2][name] = out[-1][2].get(name, 0.0) + float(m.group(3))
    return out


def scenes(reports, busy, wanted):
    """the first `wanted` runs of at least two reports whose busiest game thread is over `busy` %: lists of report numbers"""
    total = {}
    for _, _, t in reports:
        for k, v in t.items():
            if k.startswith(('Main XThread', 'XThread', 'XT@')):
                total[k] = total.get(k, 0.0) + v
    if not total:
        sys.exit('console_scenes: no game thread in the reports')
    main = 'Main XThread' if 'Main XThread' in total else max(total, key=total.get)
    out, cur = [], []
    for k, (_, fps, t) in enumerate(reports):
        if k and 10 < fps < 130 and t.get(main, 0.0) > busy:
            cur.append(k)
        else:
            if len(cur) >= 3:
                out.append(cur)
            cur = []
    return main, out[:wanted]


def measure(path, a):
    reports = load(path)
    main, found = scenes(reports, a.busy, a.scenes)
    if len(found) < a.scenes:
        sys.exit('console_scenes: %s holds %d whole scenes, not %d: a longer run, or --busy' % (path, len(found), a.scenes))
    use = sorted({k for s in found for k in range(s[0] - 1, s[-1] + 2) if 0 < k < len(reports)})
    names = [n.strip() for n in a.threads.split(',')] if a.threads else None
    if not names:
        t = {}
        for k in use:
            for n, v in reports[k][2].items():
                t[n] = t.get(n, 0.0) + v
        names = sorted(t, key=t.get, reverse=True)[:5]
    sec = {n: sum(reports[k][0] * reports[k][2].get(n, 0.0) / 100 for k in use) for n in names}
    sec['all'] = sum(reports[k][0] * sum(reports[k][2].values()) / 100 for k in use)
    frames = sum(reports[k][0] * reports[k][1] for k in use)  # 2026-12-16: each report's seconds at its own fps
    return {'sec': sec, 'frames': frames, 'names': names + ['all'], 'use': use, 'scenes': found,
            'fps': sum(reports[k][1] for s in found for k in s) / sum(map(len, found))}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--scenes', type=int, default=3)
    ap.add_argument('--busy', type=float, default=25.0, help='a scene is where the busiest game thread is over this %% of a core')
    ap.add_argument('--threads', default='', help='names to list, by commas; the five busiest without it')
    ap.add_argument('-v', action='store_true', help='which reports were taken')
    ap.add_argument('--ms', action='store_true', help='also each thread in milliseconds a frame (its CPU seconds over the frames '
                    'of the same reports, each report its seconds at its own fps)')
    a = ap.parse_args()
    first = None
    for path in a.runs:
        r = measure(path, a)
        if first is None:
            first = r
            a.threads = ','.join(r['names'][:-1])
            print('%-34s' % 'CPU seconds' + ' '.join('%14s' % n[:14] for n in r['names']) + '   reports  fps')
        line = '%-34s' % os.path.normpath(path)[-34:]
        for n in first['names']:
            v, b = r['sec'].get(n, 0.0), first['sec'].get(n, 0.0)
            line += ' %14s' % ('%.2f' % v if r is first or not b else '%.2f %+.1f%%' % (v, 100 * (v / b - 1)))
        print(line + '   %4d  %5.1f' % (len(r['use']), r['fps']) + ('  ' + str(r['scenes']) if a.v else ''))
        if a.ms and r['frames']:
            ms = {n: 1000.0 * r['sec'].get(n, 0.0) / r['frames'] for n in first['names']}
            fms = {n: 1000.0 * first['sec'].get(n, 0.0) / first['frames'] for n in first['names']}
            print('%-34s' % '  ms a frame' + ''.join(' %14s' % ('%.2f' % ms[n] if r is first else '%.2f %+.2f' % (ms[n], ms[n] - fms[n]))
                                                     for n in first['names']) + '   %5.0f frames' % r['frames'])
        if len(r['use']) != len(first['use']):
            print('  (%d reports against %d: a scene\'s edge fell into one more; the seconds still hold the same scenes)' % (len(r['use']), len(first['use'])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
