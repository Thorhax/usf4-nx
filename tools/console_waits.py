#!/usr/bin/env python3
"""renut-ultimate (2026-12-13, game-code batch 3): which guest instructions a console run's samples fell on.

The console's sampling profile (logs/rex/rex_profile.log) has host addresses. In an ELF built with -DBANJO_SWITCH_GAME_LINES=ON
(line tables for the generated code and the machine copies; they change no code) each address has its line there, and the
line its guest instruction: the comment above it in the generated files, or in a copy, which has no comments, the statement
behind the last guest label, looked up in the generated function the label belongs to.

  python tools/console_waits.py LOG --elf app/out/switch/renut --gen app/generated [--raw RAW_GENERATED] [--thread "Main X"]
      [--from-report 4] [--top 40] [--loads] [--rules app/src/cpu/hot/prefetch_ahead.txt]

A sample lies on the instruction that could not finish, or on the first one that waits for it: a load that misses shows up
at itself or at the first use of what it loads. --loads keeps statements that read guest memory. --rules marks the
functions that have prefetch rules. The ELF has to be the one the run's NRO was made from."""
import argparse
import bisect
import collections
import glob
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guest_count  # noqa: E402  port 1221

A2L = os.environ.get('A2L', 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-addr2line.exe')
NOTE = re.compile(r'^\t// ([a-z][\w.]*(?: .*)?)$')
LABEL = re.compile(r'^\s*loc_([0-9A-F]{8}):')
FUNC = re.compile(r'^DEFINE_REX_FUNC\w*\(sub_([0-9A-F]{8})\)')


def samples(path, thread, first):
    """{image offset: samples} of the threads whose name contains `thread`, from report `first` on."""
    out, rep, on = collections.Counter(), 0, False
    for l in open(path, encoding='utf-8', errors='replace'):
        if l.startswith('===='):
            rep, on = rep + 1, False
        m = re.match(r'^\s*-- thread (\d+) "([^"]*)"', l)
        if m:
            on = thread in m.group(2)
            continue
        m = re.match(r'^\s+[\d.]+%\s+pc image\+0x([0-9a-f]+) x(\d+)', l)
        if m and on and rep >= first:
            out[int(m.group(1), 16)] += int(m.group(2))
    return out


def frames(elf, pcs):
    """{pc: [(file, line), ...]}, the innermost inlined function first."""
    r = subprocess.run([A2L, '-a', '-i', '-e', elf], input='\n'.join('0x%x' % p for p in pcs), capture_output=True, text=True, errors='replace').stdout
    out, at = {}, None
    for l in r.splitlines():
        if re.match(r'^0x[0-9a-f]+$', l):
            at = int(l, 16)
            out[at] = []
        elif at is not None:
            f, _, n = l.rpartition(':')
            out[at].append((f.replace('\\', '/'), int(re.match(r'\d+', n).group(0)) if re.match(r'\d+', n) else 0))
    return out


def plain(stmt):
    """A statement without what the copies change: the locals' names, the context's, spaces."""
    return re.sub(r'\b(?:ctx\.|ll_|l_)(?=[a-z]+\d*\b)', '', re.sub(r'\s+', '', stmt))


class Guest:
    """Guest instructions by label and statement, from the generated files."""

    def __init__(self, gen, raw):
        self.lines, self.at = {}, {}
        for path in glob.glob(os.path.join(raw or gen, '*_recomp.*.cpp')):
            func, k, label, note = 0, 0, 0, ''
            for l in open(path, encoding='utf-8'):
                m = FUNC.match(l)
                if m:
                    func, k, note = int(m.group(1), 16), 0, ''
                    label = func
                    continue
                m = LABEL.match(l)
                if m:
                    label = int(m.group(1), 16)
                    k = guest_count.at_label(l, func, k)  # port 1221: the jump tables in front of it
                    continue
                m = NOTE.match(l)
                if m:
                    k, note = k + 1, m.group(1)
                elif func and note and l.strip():
                    self.at.setdefault((label, plain(l)), (func, func + 4 * (k - 1), note))

    def text(self, path):
        if path not in self.lines:
            try:
                self.lines[path] = open(path, encoding='utf-8', errors='replace').read().split('\n')
            except OSError:
                self.lines[path] = []
        return self.lines[path]

    def find(self, path, line):
        """(function, address, guest instruction or statement) of a line of the generated code or a copy."""
        t = self.text(path)
        if not 0 < line <= len(t):
            return None
        stmt = t[line - 1]
        for i in range(line - 1, max(-1, line - 4000), -1):
            m = LABEL.match(t[i]) or FUNC.match(t[i])
            if m:
                at = int(m.group(1), 16)
                hit = self.at.get((at, plain(stmt)))
                return hit if hit else (None, at, stmt.strip())
        return None, 0, stmt.strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('log')
    ap.add_argument('--elf', required=True)
    ap.add_argument('--gen', required=True)
    ap.add_argument('--raw', default='')
    ap.add_argument('--thread', default='Main X')
    ap.add_argument('--from-report', type=int, default=4)
    ap.add_argument('--top', type=int, default=40)
    ap.add_argument('--loads', action='store_true')
    ap.add_argument('--rules', default='')
    a = ap.parse_args()
    pcs = samples(a.log, a.thread, a.from_report)
    total = sum(pcs.values()) or 1
    fr, guest = frames(a.elf, list(pcs)), Guest(a.gen, a.raw)
    files = {os.path.basename(f): f for f in glob.glob(os.path.join(a.gen, '*_recomp.*.cpp')) + glob.glob(os.path.join(a.gen, 'hot', 'n_*.h'))}
    ruled = set()
    if a.rules:
        ruled = {int(l.split()[0], 16) for l in open(a.rules, encoding='utf-8') if l.split('#')[0].split()}
    by, stmts, game = collections.Counter(), {}, 0
    for pc, n in pcs.items():
        for f, line in fr.get(pc, ()):
            if f.split('/')[-1] in files:
                got = guest.find(files[f.split('/')[-1]], line)
                if got:
                    game += n
                    by[got] += n
                    stmts[got] = got
                break
    print('%d samples of "%s", %.1f %% in game code with a line' % (total, a.thread, 100 * game / total))
    acc = shown = 0
    for (func, at, what), n in by.most_common():
        if a.loads and not re.match(r'(?:lwa|ld|lb|lh|lw|lf|lv)\w*\b|.*REX_LOAD|.*lvx', what):
            continue
        acc += n
        print('%5.2f %5.1f  %s %08X  %s%s' % (100 * n / total, 100 * acc / total, 'sub_%08X' % func if func else 'near        ', at, what[:90],
                                             '   [rule]' if at in ruled else ''))
        shown += 1
        if shown >= a.top:
            break


if __name__ == '__main__':
    main()
