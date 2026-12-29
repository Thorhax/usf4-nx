#!/usr/bin/env python3
"""Rewrite the "[cpu profile]" blocks of an old build's log as a rex_profile-style file with the NEW build's offsets.

usage: translate_profile.py OLD.nro NEW.nro LOG OUT

Each sampled offset is mapped by map_old_profile.py's masked-instruction vote (at least 6 agreeing 4-grams); unmapped
samples are dropped and counted. Output, per block: "==== 30.0 s | mode: normal | game 0.0 fps", then per thread
'-- thread N "name": CPU 0.0%' and '   p%  pc image+0x<new> xN' rows: the format tools/switch_hot_bulk.py reads.
"""
import collections
import re
import sys

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import map_old_profile as mo  # noqa: E402

if len(sys.argv) < 5:
    sys.exit(__doc__)
old_nro, new_nro, log, out_path = sys.argv[1:5]
ow, nw = mo.words(mo.text(old_nro)), mo.words(mo.text(new_nro))
K = 4
index = collections.defaultdict(list)
for i in range(len(nw) - K):
    lst = index[tuple(nw[i:i + K])]
    if len(lst) < 8:
        lst.append(i)
memo = {}


def new_off(off):
    if off in memo:
        return memo[off]
    i0 = off // 4
    votes = collections.Counter()
    for j in range(max(0, i0 - 12), min(len(ow) - K, i0 + 12)):
        for k in index.get(tuple(ow[j:j + K]), ()):
            votes[k - j] += 1
    r = None
    if votes:
        shift, n = votes.most_common(1)[0]
        if n >= 6:
            r = (i0 + shift) * 4
    memo[off] = r
    return r


row = re.compile(r"\s+([0-9.]+)%\s+\+0x([0-9a-f]+) x(\d+)")
out = open(out_path, "w")
blocks = 0
kept = dropped = 0
thread_no = 0
in_block = False
for line in open(log, errors="replace"):
    if line.startswith("[cpu profile]"):
        blocks += 1
        in_block = True
        out.write("==== 30.0 s | mode: normal | game 0.0 fps | translated block %d\n" % blocks)
        continue
    if not in_block:
        continue
    if line.startswith("  thread "):
        name = line[len("  thread "):].split(":")[0]
        thread_no += 1
        out.write('-- thread %d "%s": CPU 0.0%% | translated\n' % (thread_no, name))
        continue
    m = row.match(line)
    if m:
        n = int(m.group(3))
        t = new_off(int(m.group(2), 16))
        if t is None:
            dropped += n
        else:
            kept += n
            out.write("   %s%%  pc image+0x%x x%d\n" % (m.group(1), t, n))
        continue
    if line.startswith("[") or not line.startswith(" "):
        in_block = False
out.close()
print("blocks %d, samples kept %d, dropped %d (%.1f %%)" % (blocks, kept, dropped, 100.0 * dropped / max(1, kept + dropped)))
