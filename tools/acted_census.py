#!/usr/bin/env python3
"""Port 611 (pgr4-nx's finding, 2026-12-08): which per-draw features acted in a game's logs.

Some base features cost the render thread at every draw and act on few games. pgr4-nx read ~140 of its console logs
(menus, loads, races, the DLC): neither of these ever acted, and turning them off gave back ~1.4 % and ~0.4 % of its
render thread:
  renut_edram_stencil       port 550, FF XIII-2's stencil taken from the colour over the same EDRAM (deko3d only)
  sasrt_gpu_skip_cull_both  port 82, a draw culling both faces left out (it draws nothing either way)

Since port 611 every log carries, every 10 s, the totals since the start, 0 included:
  [census] acted since the start (tools/acted_census.py): KEY N (details); KEY off (why)
Older logs are read too: the "[renut] untested GPU rows" line has the cull-both total, and the EDRAM stencil printed
"[estencil]" lines only when it acted (in a deko3d log without one, it is taken as 0 with its key assumed on).

    python tools/acted_census.py LOG_OR_FOLDER... [--list]

Folders are searched for *.log. Per key: the logs it was live in, the logs it acted in, and the verdict. A key that
never acted in any log goes off in the game's toml, above its first table; one that acted stays on. The logs must
cover every scene of the game (menus, loads, each mode, the DLC, the console's own runs), as renut_edram_stencil off
changes the picture of a scene that needs it. Reads text only; changes nothing.
"""
import argparse
import os
import re
import sys

CENSUS = re.compile(r'\[census\] acted since the start \(tools/acted_census\.py\): (?P<entries>.*?)\s*$')
ENTRY = re.compile(r'^(?P<key>[a-z][a-z0-9_]*) (?:(?P<n>\d+)|(?P<off>off))(?: \((?P<detail>[^)]*)\))?$')
SKIPPED = re.compile(r'(\d+) skipped')
# Before port 611.
UNTESTED = re.compile(r'\[renut\] untested GPU rows .*?(\d+) cull-both draws skipped \(sasrt_gpu_skip_cull_both( off)?;')
ESTENCIL_10S = re.compile(r'\[estencil\] 10 s: (\d+) stencils taken from the colour over their EDRAM, (\d+) skipped')
ESTENCIL_TAKEN = re.compile(r'\[estencil\] depth [0-9A-F]+ .*stencil taken from colour')
ESTENCIL_SKIPPED = re.compile(r'\[estencil\] depth [0-9A-F]+ .*does not fit')
DEKO3D = re.compile(r'\[renut\] deko3d: ')

NOTES = {
    'renut_edram_stencil': 'deko3d only: PC logs say "off (not deko3d)"; off changes the picture of a scene that '
                           'reaches it (FF XIII-2 washes out white), so the logs must cover every scene',
    'sasrt_gpu_skip_cull_both': 'off changes no pixel (the draw culls every face either way); '
                                'banjo_renut_cull_both stays on',
}


class Seen:
    """One key in one log: live (and its count), off (and why), or unknown."""

    def __init__(self, n=None, off=None, skipped=0, detail='', assumed=False):
        self.n, self.off, self.skipped, self.detail, self.assumed = n, off, skipped, detail, assumed


def parse_entries(text):
    """The entries of one '[census] acted' line: {key: Seen}. Entries that do not parse are left out."""
    out = {}
    for part in text.split('; '):
        m = ENTRY.match(part.strip())
        if not m:
            continue
        detail = m.group('detail') or ''
        if m.group('off'):
            out[m.group('key')] = Seen(off=detail or 'off')
        else:
            s = SKIPPED.search(detail)
            out[m.group('key')] = Seen(n=int(m.group('n')), skipped=int(s.group(1)) if s else 0, detail=detail)
    return out


def read_log(lines):
    """{key: Seen} for one log. The last '[census] acted' line wins (its totals are since the start)."""
    census = None
    untested = None
    es_taken = es_skipped = 0
    es_any = deko3d = False
    for line in lines:
        m = CENSUS.search(line)
        if m:
            census = parse_entries(m.group('entries'))
            continue
        m = UNTESTED.search(line)
        if m:
            untested = Seen(off='key off') if m.group(2) else Seen(n=int(m.group(1)))
            continue
        m = ESTENCIL_10S.search(line)
        if m:
            es_any = True
            es_taken += int(m.group(1))
            es_skipped += int(m.group(2))
            continue
        if ESTENCIL_TAKEN.search(line):
            es_any = True
            es_taken = max(es_taken, 1)
        elif ESTENCIL_SKIPPED.search(line):
            es_any = True
            es_skipped = max(es_skipped, 1)
        elif not deko3d and DEKO3D.search(line):
            deko3d = True
    if census is not None:
        return census
    out = {}  # a log from before port 611
    if untested is not None:
        out['sasrt_gpu_skip_cull_both'] = untested
    if es_any:
        out['renut_edram_stencil'] = Seen(n=es_taken, skipped=es_skipped, assumed=True)
    elif deko3d:
        out['renut_edram_stencil'] = Seen(n=0, assumed=True)
    return out


def log_files(paths):
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                for name in sorted(names):
                    if name.lower().endswith('.log'):
                        yield os.path.join(root, name)
        elif os.path.isfile(p):
            yield p
        else:
            print(f'acted_census: no such file or folder: {p}', file=sys.stderr)


def summarise(per_log):
    """per_log: [(path, {key: Seen})] -> {key: dict} with the live, acted, off and older-log counts."""
    keys = {}
    for path, seen in per_log:
        for key, s in seen.items():
            k = keys.setdefault(key, {'live': 0, 'acted': [], 'off': {}, 'total': 0, 'skipped': 0, 'assumed': 0})
            if s.off is not None:
                k['off'][s.off] = k['off'].get(s.off, 0) + 1
                continue
            k['live'] += 1
            k['total'] += s.n
            k['skipped'] += s.skipped
            k['assumed'] += 1 if s.assumed else 0
            if s.n:
                k['acted'].append((path, s.n))
    return keys


def verdict(key, k):
    """(word, text) for one key."""
    if k['acted']:
        return 'ACTED', (f"acted in {len(k['acted'])} of {k['live']} logs ({k['total']} times): keep it on")
    if not k['live']:
        why = ', '.join(f'{n} {w}' for w, n in sorted(k['off'].items()))
        return 'NO EVIDENCE', f'not live in any log ({why}): nothing to decide from these'
    text = f"never acted in {k['live']} logs: {key} = false in the game's toml, above its first table"
    if k['assumed']:
        text += f" ({k['assumed']} of them older than port 611, the key assumed on)"
    if k['skipped']:
        text += (f"; but the case came up {k['skipped']} times and did not fit its rule: off changes nothing in "
                 'these logs, yet the game may need the rule widened (its first lines say which targets)')
    return 'NEVER ACTED', text


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('paths', nargs='+', help='log files or folders (searched for *.log)')
    ap.add_argument('--list', action='store_true', help='list each log that acted')
    args = ap.parse_args(argv)
    per_log = []
    without = 0
    for path in log_files(args.paths):
        with open(path, encoding='utf-8', errors='replace') as f:
            seen = read_log(f)
        if seen:
            per_log.append((path, seen))
        else:
            without += 1
    print(f'acted_census: {len(per_log)} logs with a census line' +
          (f', {without} without (not a Renut log, or too short for a 10 s line)' if without else ''))
    if not per_log:
        return 1
    keys = summarise(per_log)
    for key in sorted(keys):
        word, text = verdict(key, keys[key])
        print(f'  {key}: {word}: {text}')
        if key in NOTES:
            print(f'    ({NOTES[key]})')
        if args.list:
            for path, n in keys[key]['acted']:
                print(f'    {n:>10}  {path}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
