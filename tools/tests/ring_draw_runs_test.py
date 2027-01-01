#!/usr/bin/env python3
"""The render ring's draw runs (backend/render_thread.cpp, renut_ring_draw_runs) with several drawing threads: every draw runs once
and in its order while the drawing thread (renut_ring_run_owner_turns, port 782) changes. The program's own text is compiled
with stand-ins for the rest, with a POINT() in front of each of its statements, and driven in three ways:

  late   port 1296 (renut_ring_run_late_guard): the fault itself with the program's own numbers (16,384 slots, 2,048 turns): a
         thread stopped between the look at its run and its writes until another one has a run in that slot. With the key off
         the draw that stood there is lost and the late one runs twice (the test wants to see that), with it on neither.
  turns  thousands of rounds of three drawing threads and the render thread, one at a time: at any POINT() another one may go on
         while the one that stood there waits for up to 6,000 steps (40,000 in the long rounds), so that the owner changes and the ring of 64 slots goes
         round under it. A round follows from its number alone: a busy PC changes nothing. Every draw once, and none that was
         pushed after another's push was over in front of it. The first rounds are made with the key off too: they must fail.
  first  port 1654: 'turns' and 'free' with each draw seen as counted before its words and 'written' are, as the Switch's cores may show them:
         who closes the run has to wait for them (and the test must fail when it does not).
  free   four threads on their own cores as they come, with other numbers of turns; no time limit but a minute without a draw.

    python tools/tests/ring_draw_runs_test.py [render_thread.cpp] [--rounds N]
Needs a host C++ compiler (CXX, or clang++/g++); skipped without.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, '..', '..', 'app', 'src', 'renut_engine', 'gpu', 'backend', 'render_thread.cpp')


def part(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


def points(code):
    """A POINT() in front of each statement of the functions (not of one that belongs to an if, for or else without braces)."""
    out, before, inside, n = [], '', False, 0
    for line in code.split('\n'):
        s = line.strip()
        if line.startswith('}'):
            inside = False
        ends = re.search(r'[;{}]\s*(//.*)?$', before) is not None
        if inside and ends and line.startswith('  ') and re.match(r'[A-Za-z_(*]', s) and re.search(r'[;{(,&|]\s*(//.*)?$|\)$|\)\s*//|\) \[\[\w+\]\]( \{)?$', s) and \
                not re.match(r'(else|case|default|static|struct|namespace)\b', s):
            out.append('POINT();')
            n += 1
        out.append(line)
        if s and not s.startswith('//'):
            before = line
        if re.match(r'^[A-Za-z\[].*\{\s*(//.*)?$', line) or (not line.startswith(' ') and line.rstrip().endswith('{')) or \
                (before == line and not inside and re.match(r'^\s+.*\) \{$', line)):
            inside = not re.match(r'^(struct|enum|namespace|union)\b', line)
    assert n > 60, 'only %d points found' % n
    return '\n'.join(out)


def main():
    args = sys.argv[1:]
    rounds = int(args.pop(args.index('--rounds') + 1)) if '--rounds' in args else 4000
    args = [a for a in args if a != '--rounds']
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe', r'C:\Program Files\LLVM\bin\clang++.exe') if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    text = open(args[0] if args else SOURCE, encoding='utf-8').read().replace('\r\n', '\n')
    stand = open(os.path.join(HERE, 'ring_draw_runs_test.cpp.in'), encoding='utf-8').read().replace('\r\n', '\n')
    state = part(text, 'constexpr uint64_t kRunClosed', 'bool CloseRingRun(uint64_t pos, int who, bool wake);  // below')
    guarded = 'renut_ring_run_late_guard' in text
    owner = part(text, 'inline uintptr_t ThreadKey()', "// A run's draws, run as one item")
    runs = points(part(text, 'void RunRingNothing(', 'template <typename Fill>\n[[gnu::hot]] bool PushRingWith'))
    # (where 'late' stops its thread: in front of the first of the draw's words)
    runs, n = re.subn(r'\n(POINT\(\);\n)?(\s+run(?:->|\.)draw\[k\]\.arg = arg;)', r'\nLateStop();\n\1\2', runs)
    assert n == 1
    runs, n = re.subn(r'\n(\s+mine\.Name\(&fresh, )', r'\nLateStopOpening();\n\1', runs)
    assert n == (1 if guarded else 0)
    # port 1654: 'first': the words that a core may show after the exchange, written after it
    runs, n = re.subn(r'\n *run->written\.store\(k \+ 1, std::memory_order_release\);\n(?:POINT\(\);\n)?( *counted = run->state\.compare_exchange_strong\(expect, next, '
                      r'std::memory_order_relaxed, std::memory_order_relaxed\);)',
                      r'\n    if (g_count_first) run->draw[k].arg = g_unwritten;\n    else run->written.store(k + 1, std::memory_order_release);\n\1\n'
                      r'    if (g_count_first) {\n      POINT();\n      run->draw[k].arg = arg;\n      POINT();\n'
                      r'      run->written.store(k + 1, std::memory_order_release);\n    }', runs)
    assert n == 1
    runs, n = re.subn(r'(while \(run\.written\.load\(std::memory_order_acquire\) < count)(\) \[\[unlikely\]\] \{\n)#if defined\(__aarch64__\)\n.*?#endif\n',
                      r'\1 && !g_no_wait\2    WaitForRoom();\n', runs, flags=re.S)
    assert n == 1
    fields = part(state, 'struct alignas(64) RingRunState {', '\n};')
    clear = ''.join('    s.%s = %s;\n' % f for f in (('run', 'nullptr'), ('state', '0'), ('pos', 'UINT64_MAX'), ('count', '0'), ('limit', 'UINT32_MAX'),
                                                     ('guard', 'false'), ('apart', 'false'), ('others', '0'), ('thread', '0'), ('full', '0'))
                    if re.search(r'\b%s( = |\{)' % f[0], fields))
    taken = '      for (RingRunState &s : g_ring_run_states)\n        s.thread = 1;' if guarded else ''
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        for k, v in (('STATE', state), ('OWNER', owner), ('RUNS', runs), ('CLEAR', clear.rstrip('\n')), ('TAKEN', taken)):
            stand = stand.replace('@%s@' % k, v)
        open(src, 'w', encoding='utf-8').write(stand)
        extra = ['-static'] if os.name == 'nt' else ['-pthread']
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        r = subprocess.run([cxx, '-std=c++20', '-O2', '-Wno-deprecated', '-I', os.path.join(HERE, '..', '..', 'app', 'src'), '-o', exe, src, *extra],
                           capture_output=True, text=True, env=env)
        if r.returncode:
            print(r.stderr[:3000])
            return 1

        def run(want, *what):
            nonlocal bad
            p = subprocess.run([exe, *(str(w) for w in what)], capture_output=True, text=True, env=env)
            ok = (p.returncode == 0) == want and p.returncode in (0, 1)
            bad += not ok
            print('%s %s%s' % ('ok  ' if ok else 'BAD ', ' '.join(str(w) for w in what), '' if want else '   (key off: must fail)'))
            print('       ' + (p.stdout.strip().replace('\n', '\n       ') or 'exit %d' % p.returncode))

        run(True, 'late', 1, *(['opening'] if guarded else []))
        if guarded:
            run(False, 'late', 0)
            run(False, 'turns', 0, 16, 300, 1, 4000)  # (port 1651: longer rounds, the runs' buffers come round more seldom)
        for turns, seed in ((16, 1), (4, 100001), (64, 200001), (1, 300001)):
            run(True, 'turns', 1, turns, rounds // 4, seed, 400)
        run(True, 'turns', 1, 16, 300, 1, 4000)
        if guarded:  # (no state left for any of the three: no runs, the same draws)
            run(True, 'turns', 1, 16, 100, 7, 400, 'taken')
        for turns, seed in ((16, 1), (4, 100001)):
            run(True, 'first', 'turns', 1, turns, rounds // 4, seed, 400)
        run(False, 'first', 'nowait', 'turns', 1, 16, rounds // 4, 1, 400)
        for turns in (16, 1, 64, 0):
            run(True, 'free', turns)
        run(True, 'first', 'free', 16)
    print('FAIL' if bad else 'PASS')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
