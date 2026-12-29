#!/usr/bin/env python3
"""Port 537 (from pgr3-nx's tools/pgr3_ab_pairs.py; 2026-12-03, the user: "try and do everything in as a massive batch as possible"): a console run's in-run A/B
(banjo_renut_ab_targets) read pair by pair over a span of the run, not the whole run: the 10 s report's "[renut A/B]"
line of each target is its last pair (on and off halves of banjo_renut_ab_s each), so a pair that a later report shows
again is counted once. Each target: its pairs, and the mean of off - on (with the standard error) for the render thread
(ms a frame and us a draw), the GPU (ms a frame) and the frame rate. A no-op target (1: banjo_renut_precise_barriers,
Vulkan only; or a number nothing has) is the noise to read the others against. Reads only.

    python tools/renut_ab_pairs.py RUN.log [--from S] [--to S]
"""
import argparse
import collections
import datetime
import math
import re

LINE = re.compile(r'^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+)\]')
AB = re.compile(r'\[renut A/B\] (.*?) \(target (\d+), banjo_renut_ab_targets\): on (.*?); off (.*)$')
HALF = re.compile(r'([0-9.]+) fps, render thread ([0-9.]+) ms a frame, GPU ([0-9.]+) ms a frame .*?(\d+) draws a frame, '
                  r'render thread ([0-9.]+) us a draw')


def half(text):
    m = HALF.search(text)
    return tuple(float(m.group(i)) for i in (1, 2, 3, 5, 4)) if m else None  # fps, render, gpu, us, draws


def stats(xs):
    n = len(xs)
    if n == 0:
        return 0.0, 0.0
    mean = sum(xs) / n
    if n < 2:
        return mean, 0.0
    var = sum((x - mean) ** 2 for x in xs) / (n - 1)
    return mean, math.sqrt(var / n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('log')
    ap.add_argument('--from', dest='t0', type=float, default=0.0)
    ap.add_argument('--to', dest='t1', type=float, default=1e9)
    a = ap.parse_args()
    t_start = None
    last = {}
    names = {}
    pairs = collections.defaultdict(list)
    for ln in open(a.log, encoding='utf-8', errors='replace'):
        m = LINE.match(ln)
        if not m:
            continue
        t = datetime.datetime.strptime(m.group(1), '%Y-%m-%d %H:%M:%S.%f')
        if t_start is None:
            t_start = t
        sec = (t - t_start).total_seconds()
        x = AB.search(ln)
        if not x:
            continue
        target = int(x.group(2))
        names[target] = x.group(1)
        on, off = half(x.group(3)), half(x.group(4))
        if not on or not off:
            continue
        key = (on, off)
        if last.get(target) == key:
            continue  # the same pair, shown again
        last[target] = key
        if a.t0 <= sec <= a.t1:
            pairs[target].append((on, off))
    print(f'{a.log}: pairs from {a.t0:.0f} s to {a.t1:.0f} s; off - on (mean +- standard error)')
    print(f'{"target":>6} {"pairs":>5}  {"render ms":>15}  {"render us/draw":>15}  {"GPU ms":>15}  {"fps":>13}  '
          f'{"draws on/off":>13}  name')
    for target in sorted(pairs):
        ps = pairs[target]
        cols = []
        for i in (1, 3, 2, 0):
            mean, se = stats([off[i] - on[i] for on, off in ps])
            cols.append(f'{mean:+7.3f} +-{se:5.3f}')
        d_on = sum(on[4] for on, _ in ps) / len(ps)
        d_off = sum(off[4] for _, off in ps) / len(ps)
        print(f'{target:>6} {len(ps):>5}  {cols[0]:>15}  {cols[1]:>15}  {cols[2]:>15}  {cols[3]:>13}  '
              f'{d_on:6.0f}/{d_off:<6.0f}  {names[target][:70]}')


if __name__ == '__main__':
    main()
