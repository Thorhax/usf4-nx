"""renut-ultimate (2026-12-09, game-code idea 71; docs/game-code-ideas.md): app/config/hot_edges.txt from a PGO run.

tools/inline_leaves.py copies a leaf function (one that calls nothing) into the generated files that call it, so GCC
can inline it and keep the arguments in registers: every leaf of up to 12 guest instructions, and the callees of the
"hot edges" list up to 128 (`caller callee` per line), each into its callers' files only. That list came from a console
profile and was empty in this game. This tool writes it from a PGO run's counts (tools/pgo_activity.py): every leaf of
13 to 128 guest instructions with at least --min-share of the run's arc activity, with each direct caller in another
file that the run entered. Exact by construction (the copy is the function's own text); only where the code lies.

    python tools/pgo_hot_edges.py pgo-inplace --out app/config/hot_edges.txt [--min-share 0.0001]
"""
import argparse
import collections
import glob
import os
import re

import pgo_activity

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUNC = re.compile(r'^DEFINE_REX_FUNC\((sub_[0-9A-F]{8})\) \{$')
CALL = re.compile(r'\b(?:__imp__)?(sub_[0-9A-F]{8})\(ctx, base\)')
CALL_ANY = re.compile(r'\b(?:__imp__)?sub_[0-9A-F]{8}\(|REX_CALL|__imp__\w+\(|ppc_trap|REX_INL')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pgo')
    ap.add_argument('--gen', default=os.path.join(ROOT, 'app', 'generated'))
    ap.add_argument('--out', required=True)
    ap.add_argument('--min-share', type=float, default=0.0001)
    ap.add_argument('--tiny', type=int, default=12)
    ap.add_argument('--hot-max', type=int, default=128)
    a = ap.parse_args()
    act, _, _ = pgo_activity.activity(a.pgo, a.gen)
    total = sum(act.values()) or 1
    file_of, size, leaf, callers = {}, {}, set(), collections.defaultdict(set)
    for path in sorted(glob.glob(os.path.join(a.gen, '*_recomp.*.cpp'))):
        lines = open(path, encoding='utf-8').read().split('\n')
        i = 0
        while i < len(lines):
            m = FUNC.match(lines[i])
            if not m:
                i += 1
                continue
            name = m.group(1)
            j = i + 1
            while j < len(lines) and lines[j] != '}':
                j += 1
            body = lines[i + 1:j]
            i = j + 1
            file_of[name] = path
            size[name] = sum(1 for l in body if l.startswith('\t// ') and not l.startswith('\t// REX'))
            code = [l for l in body if not l.lstrip().startswith('//')]
            if not any(CALL_ANY.search(l) for l in code):
                leaf.add(name)
            for l in code:
                for c in CALL.findall(l):
                    callers[c].add(name)
    edges = []
    for c in sorted(leaf):
        if not (a.tiny < size[c] <= a.hot_max) or act.get(c, 0) / total < a.min_share:
            continue
        for f in sorted(callers.get(c, ())):
            if file_of.get(f) != file_of[c] and act.get(f, 0) > 0:
                edges.append((f, c))
    with open(a.out, 'w', encoding='utf-8', newline='\n') as out:
        out.write('# renut-ultimate (game-code idea 71, tools/pgo_hot_edges.py): from the PGO run of %s (the 1.0.2 console '
                  'run):\n# the leaves of %d-%d guest instructions with at least %g %% of its arc activity, and each '
                  'direct caller\n# in another file that it entered (tools/inline_leaves.py --hot). caller callee\n'
                  % (os.path.basename(os.path.normpath(a.pgo)), a.tiny + 1, a.hot_max, 100 * a.min_share))
        for f, c in edges:
            out.write('%s %s\n' % (f, c))
    print('pgo_hot_edges: %d edges to %d leaves (%d leaves of %d-%d instructions ran)' %
          (len(edges), len({c for _, c in edges}), sum(1 for c in leaf if a.tiny < size[c] <= a.hot_max and act.get(c)),
           a.tiny + 1, a.hot_max))


if __name__ == '__main__':
    main()
