"""Summarize the pacing reports of a console log, one line per window (hydro-thunder-nx 92606f50, port 954).

Reads the [renut] "frame pacing" line (frame_stats.cpp PacingReport) and the [display] line's "refreshes between ready images" counts
(banjo_display_sync_image_gaps, with banjo_display_sync on); a window without the second prints "-" for them.

    python tools/pacing_windows.py [--first N] [--last N] LOG...
"""

import argparse
from pathlib import Path
import re

FRAME = re.compile(
    r"frame pacing \(.*?\), ([\d.]+) s: (\d+) game frames, mean [\d.]+ ms \(([\d.]+) fps\)"
    r".*?percentiles [\d.]+ / ([\d.]+) / ([\d.]+) /"
)
INPUT = re.compile(r"input -> display ([\d.]+) ms")
GAPS = re.compile(r"refreshes between ready images \(1 / 2 / 3 / 4\+\) (\d+) / (\d+) / (\d+) / (\d+)")


def windows(lines):
    frame = gaps = latency = None
    for line in lines:
        if match := FRAME.search(line):
            if frame:
                yield frame, gaps, latency
            frame, gaps, latency = match.groups(), None, None
        elif frame and (match := GAPS.search(line)):
            if timing := INPUT.search(line):
                latency = timing.group(1)
            gaps = tuple(map(int, match.groups()))
    if frame:
        yield frame, gaps, latency


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--first", type=int, default=1, help="first report window to include (1-based)")
    parser.add_argument("--last", type=int, help="last report window to include (inclusive)")
    args = parser.parse_args()
    for path in args.logs:
        totals = [0] * 4
        frames = elapsed = 0
        print(path)
        print("window   sec  frames    fps   p90 ms  p99 ms      gaps 1/2/3/4+    >=3  input ms")
        with path.open(errors="replace") as log:
            for i, (frame, gaps, latency) in enumerate(windows(log), 1):
                if i < args.first or (args.last is not None and i > args.last):
                    continue
                seconds, count, fps, p90, p99 = frame
                frames += int(count)
                # Report duration is rounded to tenths. Use the higher precision fps.
                elapsed += int(count) / float(fps) if float(fps) else float(seconds)
                if gaps:
                    totals = [a + b for a, b in zip(totals, gaps)]
                bins = "/".join(map(str, gaps)) if gaps else "-"
                late = f"{sum(gaps[2:]) / sum(gaps):.2%}" if gaps and sum(gaps) else "-"
                print(f"{i:6} {seconds:>5} {count:>7} {fps:>6} {p90:>8} {p99:>7} {bins:>18} {late:>7} {latency or '-':>9}")
        if elapsed and sum(totals):
            bins = "/".join(map(str, totals))
            print(f" total {elapsed:5.1f} {frames:7} {frames/elapsed:6.2f} {'':15} {bins:>18} "
                  f"{sum(totals[2:])/sum(totals):7.2%}")


if __name__ == "__main__":
    main()
