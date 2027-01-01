#!/usr/bin/env python3
"""renut-ultimate (2026-12-14, port 779): which loads of a game write the trail (docs/memory-predictor.md, "The trail").

The trail is the part of the memory predictor that needs no pattern: the game's thread writes down the lines it visits, and a
helper thread on another core asks for what came next there the last time round (sdk/include/rex/trail.h). What a game
has to say is only which loads write it: those that wait for the memory often enough to be worth the six instructions at each visit.
This script takes them from a recording of the game (docs/memory-predictor.md, steps 1 to 5), by the timing model
(tools/miss_replay.cpp, which runs the real follower):

  1. every load whose visits wait for the memory often enough (--ratio) and often at all (--least);
  2. each of them is left out once: what the others already say goes;
  3. each other load that waits is tried once; 2 and 3 again until nothing moves (--rounds).

--fans IS NOT RECOMMENDED: on the console its list made Beautiful Katamari's main thread 11.7 % slower than the plain trail's, where the model said 2.6 %
faster (port 790). With --fans (port 787; in place of --rounds: the trail's loads are settled beside the fans, not before them) the helper gets whole objects: the game's rules through a pointer (`lines`, `list`) become `fan` rules, which put the object
into the trail and leave the asking to the helper; then fans at other loads are looked for (which load had fetched the pointer of what still waits, and
how far behind it that lies), several trail loads in one object become one entry of its fan, and what they make needless goes: rules, trail loads, places. A prefetch on the game's own core takes one of five
buffers and stands there when none is free (tools/prefetch_price.py); the helper's take none of them. Another quarter of an hour to an hour.

The last recording is the judge: the search never sees it. A minute for a first answer (--rounds 0), ten for the whole. It goes on
top of the game's other rules (--rules: they stay as they are) or stands alone: in the model the trail alone gives Beautiful Katamari as
much as the rules that a search of an hour found.

Without any recording: the recorder's own list, which it writes while the game runs (logs/miss_census.txt), says which loads wait, and
--census takes the first step from it. Play to a busy place, wait a minute, done.

  python tools/trail_tune.py --census logs/miss_census.txt --gen GEN --raw RAW [--rules FILE] --out app/src/cpu/hot/prefetch_ahead.txt

  python tools/trail_tune.py TRACE.bin [TRACE.bin ...] TEST.bin --sites logs/miss_trace_sites.txt --gen GEN --raw RAW --replay miss_replay.exe
      [--rules app/src/cpu/hot/prefetch_ahead.txt] --out app/src/cpu/hot/prefetch_ahead.txt [--silent app/src/cpu/hot/silent_stores.txt] [--model "--memory 200"]
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import miss_report as mr  # noqa: E402
import prefetch_ahead  # noqa: E402
import silent_stores  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NATIVES = os.path.join(ROOT, 'app', 'src', 'cpu', 'hot', 'banjo_hand_natives.h')
BUS = 15        # what a line more from the memory costs the other threads, in cycles


class Replay:
    def __init__(self, exe, traces, model):
        self.p = subprocess.Popen([os.path.abspath(exe)] + traces + ['--serve'] + model, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def ask(self, sets, order):
        for k, rules in enumerate(sets):
            self.p.stdin.write('set s%d\n' % k + ''.join(l + '\n' for l in rules))
        self.p.stdin.write(order + '\n')
        self.p.stdin.flush()
        out = []
        while True:
            l = self.p.stdout.readline()
            if not l or l.startswith('failed'):
                sys.exit('trail_tune: the replay failed')
            if l.startswith('done'):
                return out
            out.append(l)

    def run(self, sets):
        """[(all cycles, lines from the memory, {thread: (cycles, waited)})]"""
        out = []
        for k in range(0, len(sets), 48):
            for l in self.ask(sets[k:k + 48], 'go'):
                w = l.split()
                out.append((int(w[1]), int(w[2].split(':')[1]), {int(x.split(':')[0]): tuple(int(v) for v in x.split(':')[1:3]) for x in w[3:]}))
        return out

    def close(self):
        self.p.stdin.close()
        self.p.wait()


def cost(x):
    return x[0] + BUS * x[1]


def census(path):
    """[(waits, visits, site)], the most waits first"""
    out = []
    for l in open(path, encoding='utf-8'):
        if not l.startswith('#'):
            w = l.split(' |')[0].split()
            out.append((int(w[-2]), int(w[-4]), int(w[0])))
    return sorted(out, reverse=True)


def replaced(path=NATIVES):
    """The functions that a hand-written native runs in place of: a trail in them never would."""
    return set(re.findall(r'namespace n_([0-9A-F]{8})', open(path, encoding='utf-8').read())) if os.path.isfile(path) else set()


def write(path, rules, loads, keep=None, fans=()):
    """The rules file: the game's other rules as they stand (of those, the ones that are in `keep`: [(address, kind and numbers)]), the fans
    [(address, offsets, function, instruction)] and the trail's loads [(address, function, instruction)]."""
    def stays(l):
        w = l.split('#')[0].split()
        if not w:
            return True
        same = ' '.join([w[1]] + [prefetch_ahead.plain(prefetch_ahead.number(x, True)) for x in w[2:]])      # spelled as in `keep`
        return w[1] in prefetch_ahead.AT_FUNCTIONS or w[1] != 'trail' and (keep is None or (w[1] != 'fan' and (int(w[0], 16), same) in keep))
    with open(path + '.new', 'w', encoding='utf-8', newline='\n') as f:
        if rules:
            f.writelines([l for l in open(rules, encoding='utf-8') if stays(l)])
        else:
            f.write("# The game's rules for the memory predictor (docs/memory-predictor.md; tools/prefetch_ahead.py).\n")
        f.writelines('%s fan %s    # %s %s\n' % (x, ' '.join(map(str, o)), g, i) for x, o, g, i in sorted(fans))
        f.writelines('%s trail    # %s %s\n' % x for x in sorted(loads))
    os.replace(path + '.new', path)


def from_census(a):
    """--census: the loads of the live list that wait often enough."""
    native, loads, all_, got = replaced(), {}, 0, 0
    S = [s for s in mr.sites(a.census, a.gen, a.raw) if s['insn'] and s['insn'].startswith('l') and s['pc'] and '?' not in s['pc']]
    all_ = sum(s['l2'] for s in S)
    for s in S:
        if s['l2'] >= max(a.least, all_ * 1e-4) and s['l2'] >= a.ratio * s['n'] and s['func'].replace('sub_', '') not in native:
            loads[s['pc']] = (s['pc'], s['func'], s['insn'])
            got += s['l2']
    if not loads:
        sys.exit('trail_tune: no load of %s waits: is %s the code the recorder was built from?' % (a.census, a.gen))
    write(a.out, a.rules, loads.values())
    print('%s: %d loads write the trail: %.0f %% of the waits the recorder saw are at them' % (a.out, len(loads), 100 * got / all_))
    return 0


def settle(rp, old, chosen, cand, rounds, say=print):
    """chosen, less what the others say already and with what of cand pays too."""
    def rules(s):
        return old + ['%d trail' % x for x in s]

    def together(order, make):
        """the share of `order`, the best first, that does best at once"""
        tries = [order[:max(1, len(order) * k // 8)] for k in range(1, 9)]
        got = rp.run([rules(make(set(t))) for t in tries])
        k = min(range(8), key=lambda k: cost(got[k]))
        return cost(got[k]), tries[k]
    now = cost(rp.run([rules(chosen)])[0])
    for turn in range(rounds):
        moved = 0
        if chosen:
            got = rp.run([rules([y for y in chosen if y != x]) for x in chosen])
            order = [x for g, x in sorted((cost(r), x) for r, x in zip(got, chosen)) if g < now * 1.00002]
            if order:
                c, t = together(order, lambda t: [y for y in chosen if y not in t])
                if c < now * 1.00002:
                    chosen, now, moved = [y for y in chosen if y not in set(t)], c, moved + len(t)
        rest = [x for x in cand if x not in set(chosen)]
        if rest:
            got = rp.run([rules(chosen + [x]) for x in rest])
            order = [x for g, x in sorted((cost(r), x) for r, x in zip(got, rest)) if g < now * 0.99997]
            if order:
                c, t = together(order, lambda t: chosen + sorted(t))
                if c < now:
                    chosen, now, moved = chosen + sorted(t), c, moved + len(t)
        say('round %d: %d loads' % (turn + 1, len(chosen)))
        if moved < 4:
            break
    return chosen


class Fans:
    """--fans: rules (texts by the recording's numbers), trail loads and fans {load: offsets}, searched together."""

    def __init__(self, rp, rules, trail, what, native, files, say=print):
        self.rp, self.rules, self.trail, self.what, self.native, self.files, self.say = rp, rules, list(trail), what, native, files, say
        self.fans = {}
        self.now = self.cost([self.set()])[0]

    def set(self, rules=None, trail=None, fans=None):
        fans = self.fans if fans is None else fans
        return (self.rules if rules is None else rules) + ['%d trail' % x for x in (self.trail if trail is None else trail)] + \
            ['%d fan %s' % (x, ' '.join(map(str, o))) for x, o in fans.items()]

    def cost(self, sets):
        return [cost(r) for r in self.rp.run(sets)]

    def together(self, order, make):
        """how many of `order`, the best first, do best at once: (cost, how many)"""
        ks = sorted({max(1, len(order) * k // 8) for k in range(1, 9)})
        got = self.cost([make(order[:k]) for k in ks])
        k = min(range(len(ks)), key=lambda k: got[k])
        return got[k], ks[k]

    def turn_rules(self):
        """the rules through a pointer, as fans: all that one load's rules ask for in one"""
        fans, rest = {}, []
        for r in self.rules:
            w = r.split()
            if w[1] not in ('lines', 'list'):
                rest.append(r)
                continue
            o = sorted(set(fans.get(int(w[0]), [])) | {int(x.rstrip('f')) for x in w[2:]})
            if prefetch_ahead.fan_fits(o) and (int(w[0]) in fans or len(fans) < prefetch_ahead.MOST_FANS):
                fans[int(w[0])] = o
            else:
                rest.append(r)
        self.rules, self.fans = rest, fans
        self.now = self.cost([self.set()])[0]

    def seek(self):
        """fans for what still waits; how many came in"""
        sites, path = self.files
        self.rp.ask([self.set()], 'census|%s|%s' % (sites, path))
        seen = census(path)
        trips, visits = {x: st for st, n, x in seen}, {x: n for st, n, x in seen}
        waits = [x for st, n, x in seen if st >= 40 and (x not in self.what or self.what[x][2].startswith('l'))][:500]
        near = {}
        for w, by in self.behind(waits, self.trail).items():
            for at, places in by.items():
                for d, share in places.items():
                    near.setdefault(at, {}).setdefault(d, 0)
                    near[at][d] += trips[w] * share
        tries = {}
        for at, by in near.items():
            have = self.fans.get(at, [])
            new = sorted(((v, d) for d, v in by.items() if v >= max(12, 0.002 * visits.get(at, 0)) and d not in have), reverse=True)
            for cover in (0.98, 0.8, 0.5):
                some, got = [], 0
                for v, d in new:
                    if got >= cover * sum(v for v, _ in new) or len(some) + len(have) >= 13:
                        break
                    some.append(d)
                    got += v
                o = tuple(sorted(have + some))
                if some and prefetch_ahead.fan_fits(o):
                    tries.setdefault((at, o), got * 200 - (0 if have else 4 * visits.get(at, 0)))
        tries = sorted(tries, key=lambda x: -tries[x])[:140]
        if not tries:
            return 0
        best = {}
        for c, (at, o) in sorted(zip(self.cost([self.set(fans={**self.fans, at: list(o)}) for at, o in tries]), tries)):
            if c < self.now * 0.9999:
                best.setdefault(at, (c, list(o)))
        free = prefetch_ahead.MOST_FANS - len(self.fans)
        order = [at for at in sorted(best, key=lambda at: best[at][0])]
        order = [at for k, at in enumerate(order) if at in self.fans or sum(x not in self.fans for x in order[:k]) < free]
        if not order:
            return 0
        c, k = self.together(order, lambda some: self.set(fans={**self.fans, **{at: best[at][1] for at in some}}))
        if c >= self.now:
            return 0
        self.fans.update({at: best[at][1] for at in order[:k]})
        self.now = c
        return k

    def behind(self, waits, trail):
        """{load: {earlier load: {distance behind the pointer that one got: share of the waits}}}, with `trail` for the trail"""
        _, path = self.files
        with open(path + '.ask', 'w') as f:
            f.writelines('%d\n' % x for x in waits)
        self.rp.ask([self.set(trail=trail)], 'mine|%s.ask|%s.mine' % (path, path))
        out = {}
        for l in open(path + '.mine'):
            w, at, kind, d, share, _ = l.split()
            at, d = int(at), int(d)
            if kind == 'v' and -512 <= d < 4096 and at in self.what and self.what[at][2].startswith('lwz') and self.what[at][1].replace('sub_', '') not in self.native:
                out.setdefault(int(w), {}).setdefault(at, {})[d] = int(share) / 1000
        return out

    def gather(self):
        """several trail loads in one object: one fan's entry instead of theirs; how many loads went"""
        near, groups, gone = self.behind(self.trail, []), {}, 0
        for w, by in near.items():
            for at, places in by.items():
                d = max(places, key=lambda d: places[d])
                if places[d] >= 0.7:
                    groups.setdefault(at, []).append((w, d))
        groups = {at: g for at, g in groups.items() if len(g) > (0 if at in self.fans else 1)}
        while groups:
            tries = []
            for at, g in groups.items():
                g = [(w, d) for w, d in g if w in set(self.trail)]
                o = sorted(set(self.fans.get(at, [])) | {d for _, d in g})
                if g and prefetch_ahead.fan_fits(o) and (at in self.fans or len(self.fans) < prefetch_ahead.MOST_FANS):
                    tries.append((at, o, {w for w, _ in g}))
            if not tries:
                break
            got = self.cost([self.set(trail=[x for x in self.trail if x not in g], fans={**self.fans, at: o}) for at, o, g in tries])
            c, (at, o, g) = min(zip(got, tries), key=lambda x: x[0])
            if c >= self.now:
                break
            self.trail, self.fans[at], self.now, gone = [x for x in self.trail if x not in g], o, c, gone + len(g)
            groups.pop(at)
        return gone

    def widen(self):
        """trail loads for what still waits, beside the fans; how many came in"""
        sites, path = self.files
        self.rp.ask([self.set()], 'census|%s|%s' % (sites, path))
        has = set(self.trail)
        tries = [x for st, n, x in census(path) if st >= 30 and st >= 0.01 * n and x not in has and x in self.what and
                 self.what[x][2].startswith('l') and self.what[x][1].replace('sub_', '') not in self.native][:400]
        if not tries:
            return 0
        got = self.cost([self.set(trail=self.trail + [x]) for x in tries])
        order = [x for c, x in sorted(zip(got, tries)) if c < self.now * 0.99997]
        if not order:
            return 0
        c, k = self.together(order, lambda some: self.set(trail=self.trail + some))
        if c >= self.now:
            return 0
        self.trail, self.now = self.trail + order[:k], c
        return k

    def prune(self):
        """what does not pay beside the fans: trail loads, rules, then places"""
        for name in ('trail', 'rules'):
            all_ = getattr(self, name)
            got = self.cost([self.set(**{name: [y for y in all_ if y != x]}) for x in all_])
            order = [x for c, x in sorted(zip(got, all_), key=lambda q: q[0]) if c < self.now * 1.00003]
            if order:
                c, k = self.together(order, lambda some: self.set(**{name: [y for y in all_ if y not in set(some)]}))
                if c < self.now * 1.0001:
                    setattr(self, name, [y for y in all_ if y not in set(order[:k])])
                    self.now = c
        places = [(at, o) for at in self.fans for o in self.fans[at] if len(self.fans[at]) > 1]
        got = self.cost([self.set(fans={**self.fans, at: [q for q in self.fans[at] if q != o]}) for at, o in places])
        for c, (at, o) in sorted(zip(got, places)):
            less = [q for q in self.fans[at] if q != o]
            if c < self.now * 1.00001 and less:
                c = self.cost([self.set(fans={**self.fans, at: less})])[0]
                if c <= self.now * 1.00001:
                    self.fans[at], self.now = less, c

    def search(self, turns, begin=None):
        if begin:
            self.fans = begin
            self.now = self.cost([self.set()])[0]
        else:
            self.turn_rules()
        for turn in range(turns):
            n, g, w = self.seek(), self.gather(), self.widen()
            self.prune()
            self.say('fans, round %d: %d new or wider, %d trail loads gathered, %d more; now %d fans, %d trail loads, %d other rules; cost %.1f' % (
                turn + 1, n, g, w, len(self.fans), len(self.trail), len(self.rules), self.now / 1e6))
            if n + g + w < 3:
                break


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('traces', nargs='*')
    for x in ('--gen', '--raw', '--out'):
        ap.add_argument(x, required=True)
    ap.add_argument('--sites', help='with recordings')
    ap.add_argument('--replay', help='with recordings')
    ap.add_argument('--census', default='', help="no recordings: the recorder's live list, logs/miss_census.txt")
    ap.add_argument('--rules', default='', help="the game's other rules, which stay (its old trail goes)")
    ap.add_argument('--model', default='--memory 200', help='numbers for the replay, in quotes; 200 cycles are the normal clocks')
    ap.add_argument('--ratio', type=float, default=0.04, help='the share of a load\'s visits that wait for the memory')
    ap.add_argument('--least', type=int, default=60, help='how often it waits in the recordings')
    ap.add_argument('--start', default='', help='with --fans: go on from this rules file as it is, its trail and its fans too (in place of --rules)')
    ap.add_argument('--silent', default='', help="the game's silent_stores.txt: its stores are loads in the build the rules are for")
    ap.add_argument('--rounds', type=int, default=4)
    ap.add_argument('--fans', type=int, default=0, metavar='TURNS', help='NOT recommended (slower on the console, port 790): let the helper ask for whole objects; so many turns of looking for fans')
    a = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    if a.census:
        return from_census(a)
    if not (a.traces and a.sites and a.replay):
        ap.error('recordings with --sites and --replay, or --census')
    learn, test = (a.traces[:-1], a.traces[-1:]) if len(a.traces) > 1 else (a.traces, a.traces)
    number = {}
    for l in open(a.sites, encoding='utf-8'):
        i, _, rest = l.strip().partition(' ')
        f, _, line = rest.rpartition(' ')
        number[f, int(line)] = int(i)
    with tempfile.TemporaryDirectory() as tmp:
        path, at, what = os.path.join(tmp, 'all.txt'), {}, {}
        with open(path, 'w') as f:
            f.writelines('%d %s %d 1 0 0 0\n' % (i, k[0], k[1]) for k, i in number.items())
        for s in mr.sites(path, a.gen, a.raw):
            n = number.get((s['path'], s['line']))
            if n is not None and s['pc'] and '?' not in s['pc'] and s['insn']:
                at.setdefault(int(s['pc'], 16), n)
                what[n] = (s['pc'], s['func'], s['insn'])
        a.rules = a.start or a.rules
        kept = {x: [r for r in l if r[0] not in ('trail', 'fan')] for x, l in (prefetch_ahead.at_loads(prefetch_ahead.load_rules(a.rules), 'trail_tune') if a.rules else {}).items()}
        old = ['%d %s' % (at[x], ' '.join([k] + [prefetch_ahead.plain(v) for v in num])) for x, l in kept.items() if x in at for k, num in l]
        words = prefetch_ahead.relative_file(a.raw, at, os.path.join(tmp, 'rel.txt'))
        checked = [str(at[x]) for x in silent_stores.load_rules(a.silent) if x in at] if a.silent else []
        model = a.model.split() + (['--loads', ','.join(checked)] if checked else []) + (['--rel', os.path.join(tmp, 'rel.txt')] if words else [])
        rp, out = Replay(a.replay, learn, model), os.path.join(tmp, 'census.txt')
        rp.ask([old], 'census|%s|%s' % (os.path.abspath(a.sites).replace('\\', '/'), out.replace('\\', '/')))
        native = replaced()
        C = [(st, n, x) for st, n, x in census(out) if x in what and what[x][2].startswith('l') and what[x][1].replace('sub_', '') not in native]
        if not C:
            sys.exit('trail_tune: no load of the recording waits: is %s the code the recorder was built from?' % a.gen)
        chosen = [x for st, n, x in C if st >= a.least and st >= a.ratio * n]
        print('%d loads wait for the memory at one visit in %.0f or more' % (len(chosen), 1 / a.ratio))
        begin = {}
        if a.start:
            chosen = [at[x] for x, l in prefetch_ahead.load_rules(a.start).items() if x in at and any(k == 'trail' for k, _ in l)]
            begin = {at[x]: list(num) for x, l in prefetch_ahead.load_rules(a.start).items() if x in at for k, num in l if k == 'fan'}
        elif a.rounds and not a.fans:
            chosen = settle(rp, old, chosen, [x for st, n, x in C if st >= a.least * 0.7 and st >= 0.008 * n][:700], a.rounds)
        fans, kept_now, after = {}, None, old + ['%d trail' % x for x in chosen]
        if a.fans:
            f = Fans(rp, old, chosen, what, native, (os.path.abspath(a.sites).replace('\\', '/'), out.replace('\\', '/')))
            f.search(a.fans, begin)
            chosen, fans, after = f.trail, f.fans, f.set()
            kept_now = {(int(what[int(r.split()[0])][0], 16), ' '.join(r.split()[1:])) for r in f.rules}
        rp.close()
        judge = Replay(a.replay, test, model)
        none, before, after = judge.run([[], old, after])
        judge.close()
        write(a.out, a.rules, [what[x] for x in chosen], kept_now, [(what[x][0], o) + what[x][1:] for x, o in fans.items()])
        print('%s: %d loads write the trail%s, beside %d other rules; on a recording the search did not see:' % (
            a.out, len(chosen), ', %d more the objects they get' % len(fans) if fans else '', len(old) if kept_now is None else len(kept_now)))
        for t in sorted(none[2], key=lambda t: -none[2][t][0]):
            n, b, c = none[2][t], before[2].get(t, (1, 0)), after[2].get(t, (1, 0))
            print('  thread %d: %s%+.1f %% with the trail (waiting %.0f -> %.0f %%)' % (
                t, '%+.1f %% with the other rules, ' % (100 * (b[0] - n[0]) / n[0]) if old else '', 100 * (c[0] - n[0]) / n[0], 100 * n[1] / n[0], 100 * c[1] / c[0]))
        print('  lines from the memory, which the other threads pay for: %+.0f %%' % (100 * (after[1] - before[1]) / max(1, before[1])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
