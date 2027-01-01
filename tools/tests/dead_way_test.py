"""No way of the program is shut by the keys' defaults without anybody having said so (port 1580).

    python tools/tests/dead_way_test.py [FILE=OTHER ...] [--all]    (OTHER read in place of the source file FILE; --all: every answer)

Ports 1412 and 1401 made the draw thread short ways that asked for 25 switches each, and one of them was off by default: no draw and no
setter ever went them, every test passed, and only the console's samples showed it (ports 1568, 1569). usual_way_test.py knows those
ways by name. This one looks at all conditions of the renderer, the guest runtime and the kernel, those still to be written too, with
the keys at their defaults (tools/key_defaults.py; what depends on the draw or the call is left open), and finds
  a chain of three conditions or more, most of whose switches are as it wants them (two at least) and one is not: 'a && b && c' that
    can never be true, an 'if (a || b || c) return' that always leaves;
  a branch marked [[likely]] that is never taken, or one marked [[unlikely]] that always is.
FINE: the places looked at that are so on purpose, with the reason. A feature that is off by default asks its own key first and alone."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from key_defaults import Sources, UNKNOWN, closing, parts, upto  # noqa: E402

FOLDERS = ['app/src', 'sdk/src/audio', 'sdk/src/core', 'sdk/src/filesystem', 'sdk/src/input', 'sdk/src/kernel', 'sdk/src/system', 'sdk/include']
FINE = {  # (file, the condition that shuts it): why
    ('nfsmw_nativo_ganchos.cpp', 'REXCVAR_GET(nfsmw_sombras_sin_vegetacion)'): 'the key of the feature itself',
    ('display_sync.cpp', 'REXCVAR_GET(pacman_renut_double_buffer)'): 'the drain belongs to the double buffer, off by default',
    ('draw.cpp', '!pushed'): 'with the push constants on a point draw is pushed too: port 1421\'s fast way takes it, no ring',
}
LEAVES = re.compile(r'\s*(?:\[\[\w+\]\]\s*)?\{?\s*(?:return|goto|continue|break)\b')


def flat(e):
    return re.sub(r'\s+', ' ', e).strip()


def chains(s):
    """(place, the operator, its conditions) of every condition, initialiser, returned or stored value made of three or more; with
    || only what leaves early (any other asks whether somebody wants something, and a feature that is on does)"""
    for m in re.finditer(r'\bif (?:constexpr )?\(|(?<![=!<>])=(?!=)|\breturn\b|\.store\(', s.all):
        try:
            branch = m[0][:2] == 'if'
            end = closing(s.all, m.end() - 1) if branch else 0
            e = s.all[m.end():end - 1] if branch else upto(s.all, m.end())
            if len(e) > 6000 or '{' in e or '&&' not in e and '||' not in e:
                continue
            if '?' in e:
                e = parts(e, '? ')[0]  # (what a choice goes by)
            for op in ('||', '&&'):
                p = parts(e, op)
                if len(p) > 1:
                    break
        except (ValueError, IndexError):
            continue  # (no expression)
        if len(p) > 2 and (op == '&&' or branch and LEAVES.match(s.all, end)):
            yield m.start(), op, p


def main():
    args = [a for a in sys.argv[1:] if a != '--all']
    s = Sources(FOLDERS, dict(a.split('=', 1) for a in args))
    every, bad, fine = '--all' in sys.argv, [], set()

    def value(e, around):
        v = s.value(flat(e), around, constants=True)
        return None if v is UNKNOWN or not s.used else bool(v)

    def say(at, what, by):
        first, name = s.file_of(at)
        short = os.path.basename(name)
        for e, used in by:
            if (short, flat(e)) in FINE:
                fine.add((short, flat(e)))
                return
        bad.append(name)
        print('WRONG %s:%d: %s: %s' % (name, s.all.count('\n', first, at) + 1, what, '; '.join('%s (%s)' % (flat(e)[:120], used) for e, used in by)))

    count = decided = 0
    for at, op, p in chains(s):
        count += 1
        around, wants, against = s.around(at), 0, []
        for e in p:
            v = value(e, around)
            if v is None:
                continue
            if v == (op == '&&'):
                wants += 1
            else:
                against.append((e, ', '.join(sorted(s.used))[:120]))
        decided += bool(wants or against)
        if every and (wants or against):
            print(s.file_of(at)[1], op, len(p), wants, [flat(e)[:50] for e, _ in against])
        if against and wants >= 2:
            say(at, 'one of %d conditions with && is never true' % len(p) if op == '&&' else 'one of %d conditions to leave is always true' % len(p), against)
    print('%d chains of conditions, switches in %d of them' % (count, decided))
    if count < 2000 or decided < 250:
        bad.append('few')
        print('WRONG the chains were not all read')

    count = decided = 0
    for m in re.finditer(r'\bif (?:constexpr )?\(', s.all):
        end = closing(s.all, m.end() - 1)
        mark = re.match(r'\s*\[\[(un)?likely\]\]', s.all[end:end + 40])
        if not mark:
            continue
        e = s.all[m.end():end - 1]
        e = e[e.rfind(';') + 1:]  # (if (const T x = ..; x))
        count += 1
        v = value(e, s.around(m.start()))
        if v is None:
            continue
        decided += 1
        if v == bool(mark[1]):
            say(m.start(), '[[%slikely]] and always %s' % (mark[1] or '', v), [(e, ', '.join(sorted(s.used))[:120])])
        elif every:
            print(s.file_of(m.start())[1], flat(e)[:100], v)
    print('%d marked branches, %d of them decided by switches alone' % (count, decided))
    if count < 1200 or decided < 100:
        bad.append('few')
        print('WRONG the branches were not all read')
    for gone in set(FINE) - fine:
        print('(no longer so, take it out of FINE: %s: %s)' % gone)
    print('ALL OK' if not bad else '%d WRONG' % len(bad))
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
