#!/usr/bin/env python3
"""pgr3-nx (2026-12-02): Renut's "GPU profile" blocks (renut_gpu_profile, banjo_renut_diag_gpu_shaders) of a log added
up over a time range, weighted by their frames: ms a frame per pass / pixel shader, and the share of the frame. Reads
only.
    python tools/pgr3_gpu_profile_sum.py renut_NNN.log [--from HH:MM:SS] [--to HH:MM:SS] [--top 25]
"""
import argparse
import collections
import re


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('log')
    ap.add_argument('--from', dest='t0', default='00:00:00')
    ap.add_argument('--to', dest='t1', default='99:99:99')
    ap.add_argument('--top', type=int, default=25)
    a = ap.parse_args()
    lines = open(a.log, encoding='utf-8', errors='replace').read().split('\n')
    total = collections.Counter()
    draws = collections.Counter()
    frames = 0
    blocks = 0
    i = 0
    while i < len(lines):
        m = re.search(r'\[\d{4}-\d\d-\d\d (\d\d:\d\d:\d\d)\.\d+\].*GPU profile: ([0-9.]+) ms per frame over (\d+) frames',
                      lines[i])
        if m and a.t0 <= m.group(1) <= a.t1:
            n = int(m.group(3))
            frames += n
            blocks += 1
            i += 1
            while i < len(lines) and re.match(r'\s+[0-9.]+ ms\s', lines[i]):
                mm = re.match(r'\s+([0-9.]+) ms\s+(.*?)(?:\s+\(([0-9.]+) draws a frame\))?\s*$', lines[i])
                total[mm.group(2)] += float(mm.group(1)) * n
                if mm.group(3):
                    draws[mm.group(2)] += float(mm.group(3)) * n
                i += 1
            continue
        i += 1
    if not frames:
        raise SystemExit('no GPU profile in that range')
    frame_ms = sum(total.values()) / frames
    print(f'{blocks} profiles, {frames} frames: {frame_ms:.2f} ms a frame on the GPU')
    for label, ms in total.most_common(a.top):
        d = draws[label] / frames
        print(f'  {ms / frames:7.3f} ms  {100 * ms / frames / frame_ms:5.1f}%  {label}' + (f'  ({d:.0f} draws)' if d else ''))


if __name__ == '__main__':
    main()
