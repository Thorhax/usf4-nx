#!/usr/bin/env python3
"""pgr3-nx (2026-12-02): the Switch profiler's per-thread samples (logs/rex/rex_profile.log, "pc image+0x..." lines
after a "==== 10.0 s" report) named by function from the NRO's ELF, and added up per thread: which functions of which
thread take the CPU. Reads only.

    python tools/pgr3_profile_functions.py rex_profile.log --elf app/out/switch/renut [--report -1] [--top 12]
        [--threads 8]
"""
import argparse
import bisect
import collections
import re
import subprocess

NM = r'C:\devkitPro\devkitA64\bin\aarch64-none-elf-nm.exe'


def symbols(elf):
    out = subprocess.run([NM, '-n', '-C', '--defined-only', elf], capture_output=True, text=True).stdout
    addrs, names = [], []
    for line in out.splitlines():
        parts = line.split(' ', 2)
        if len(parts) == 3 and parts[1] in 'tTwW':
            addrs.append(int(parts[0], 16))
            names.append(parts[2])
    return addrs, names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('log')
    ap.add_argument('--elf', required=True)
    ap.add_argument('--report', type=int, default=-1, help='which "==== 10.0 s" report (1 = first, -1 = last)')
    ap.add_argument('--top', type=int, default=12)
    ap.add_argument('--threads', type=int, default=8)
    ap.add_argument('--below-fps', type=float, default=0.0,
                    help='add up every report whose game fps is below this (the race), instead of --report')
    # pgr3-nx (2026-12-02): the race's reports by their CPU total (a load's report has a low fps too).
    ap.add_argument('--min-cpu', type=float, default=0.0,
                    help='add up every report whose "CPU total" is at least this many %% (the race), instead of --report')
    a = ap.parse_args()
    addrs, names = symbols(a.elf)
    lines = open(a.log, encoding='utf-8', errors='replace').read().split('\n')
    starts = [i for i, l in enumerate(lines) if l.startswith('==== ')]
    if a.below_fps or a.min_cpu:  # the race's windows (fps below, or CPU total at least, the value), added up
        ranges = []
        for k, s in enumerate(starts):
            m = re.search(r'game ([0-9.]+) fps', lines[s])
            c = re.search(r'CPU total ([0-9.]+)%', lines[s])
            if a.below_fps and not (m and float(m.group(1)) < a.below_fps):
                continue
            if a.min_cpu and not (c and float(c.group(1)) >= a.min_cpu):
                continue
            ranges.append((s, starts[k + 1] if k + 1 < len(starts) else len(lines)))
        print('%d reports (fps below %.1f, CPU total at least %.0f%%)' % (len(ranges), a.below_fps, a.min_cpu))
    else:
        i0 = starts[a.report] if a.report < 0 else starts[a.report - 1]
        ranges = [(i0, next((s for s in starts if s > i0), len(lines)))]
        print(lines[i0][:160])
    by_name = {}
    threads = []
    cur = None
    for l in (l for r0, r1 in ranges for l in lines[r0:r1]):
        m = re.match(r'-- thread (\d+) "([^"]*)": CPU ([0-9.]+)%', l)
        if m:
            key = '%s #%s' % (m.group(2), m.group(1))
            cur = by_name.get(key)
            mm = re.search(r'mask 0x([0-9a-fA-F]+)', l)
            if cur is None:
                cur = {'name': key, 'cpu_sum': 0.0, 'reports': 0, 'fn': collections.Counter(), 'n': 0,
                       'mask': int(mm.group(1), 16) if mm else 0}
                by_name[key] = cur
                threads.append(cur)
            cur['cpu_sum'] += float(m.group(3))
            cur['reports'] += 1
            cur['cpu'] = cur['cpu_sum'] / max(1, len(ranges))
            continue
        if l.startswith('== '):
            cur = None
        m = re.match(r'\s+([0-9.]+)%\s+pc image\+0x([0-9a-f]+) x(\d+)', l)
        if m and cur is not None:
            off = int(m.group(2), 16)
            k = bisect.bisect_right(addrs, off) - 1
            fn = names[k] if k >= 0 else '?'
            cur['fn'][fn] += int(m.group(3))
            cur['n'] += int(m.group(3))
    threads.sort(key=lambda t: -t['cpu'])

    def kind(fn):
        if 'banjo::hand::' in fn or 'pgr3::hand::' in fn:
            return 'hand natives'
        if 'banjo::hot::' in fn:
            return 'machine copies'
        if fn.startswith('sub_'):
            return 'game code (generated)'
        if 'renut' in fn or 'plume' in fn or fn.startswith('dk') or 'banjo::renut_gpu' in fn:
            return 'renderer'
        if 'ir_' in fn or 'nv50_ir' in fn or '_mesa_' in fn or 'glsl' in fn or 'visit_list' in fn:
            return 'shader compiler'
        if 'decode_frame' in fn or fn.startswith('ff_') or 'fft' in fn or 'opus' in fn or 'audio' in fn.lower():
            return 'audio library (host)'
        return 'other host code'
    kinds = collections.Counter()
    for t in threads:
        for fn, n in t['fn'].items():
            if t['n']:
                kinds[kind(fn)] += t['cpu'] * n / t['n']
    busy = sum(kinds.values())
    # pgr3-nx (2026-12-02): by core, from each thread's affinity mask (pinned to one core, or free over several).
    cores = collections.Counter()
    for t in threads:
        mk = t.get('mask', 0)
        where = ('core %d' % (mk.bit_length() - 1)) if mk and not (mk & (mk - 1)) else ('free on mask 0x%x' % mk)
        cores[where] += t['cpu']
    print('by core (each thread\'s affinity): ' + ', '.join('%s %.1f%%' % kv for kv in sorted(cores.items())))
    print('all threads: %.1f%% of a core running; by kind:' % busy)
    for k, v in kinds.most_common():
        print('  %6.1f%% of a core (%4.1f%% of the CPU time)  %s' % (v, 100 * v / busy if busy else 0, k))
    for t in threads[:a.threads]:
        if not t['n']:
            continue
        print('\n%s (mask 0x%x): %.1f%% of a core (%d samples running)' % (t['name'], t.get('mask', 0), t['cpu'], t['n']))
        # pgr3-nx (2026-12-02): the thread's own time by kind of code (its samples' share).
        tk = collections.Counter()
        for fn, n in t['fn'].items():
            tk[kind(fn)] += n
        print('  by kind: ' + ', '.join('%s %.0f%%' % (k, 100.0 * v / t['n']) for k, v in tk.most_common()))
        for fn, n in t['fn'].most_common(a.top):
            print('  %5.1f%% of a core  %s' % (t['cpu'] * n / t['n'], fn[:110]))


if __name__ == '__main__':
    main()
