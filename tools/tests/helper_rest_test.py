#!/usr/bin/env python3
"""Port 1733 (2026-12-27; memory_helpers_rest_us, rex/helper_rest.h): the memory helpers sleep while every game thread that posts to them waits.

Compiles sdk/src/core/runahead.cpp and trail.cpp whole for this PC (helper_rest_test.cpp has the small Switch in front of them: real threads, the
clock, a wait on a word) and drives them with threads that post, wait and come back:
  word    the sleep and the wake-up alone, 120,000 waits of a few instructions: no wake-up is lost
  runahead, trail   the helpers' own loops: they sleep while all wait, a thread that is back is found at once, one that runs is looked at by the clock,
          one that never posts wakes nobody, a thread's end is not held up, the in-run A/B's off half is as before
  spare   port 1846 (memory_helpers_busy_pct): both stand still while the game's threads together use less than the mark: nothing is read, asked for,
          judged or woken; busy again they go on at once and drop what was written meanwhile; the judge's first look comes first
  held    port 1900 (memory_trail_held_rest): above its limit the trail's helper does not follow the threads it asks nothing for
Then the places in the runtime where a game thread waits, by their text. --mutants: the forms broken on purpose, each has to be seen.
"""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CXX = os.environ.get('CLANGXX') or shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
H, R, T = 'sdk/include/rex/helper_rest.h', 'sdk/src/core/runahead.cpp', 'sdk/src/core/trail.cpp'
MUTANTS = [  # what, the file, old, new, which run has to see it
    ('the thread back looks at the helper before it says it runs', H,
     '  me.turns.store((me.turns.load(std::memory_order_relaxed) | 1u) + 1u, std::memory_order_relaxed);\n  std::atomic_thread_fence(std::memory_order_seq_cst);\n',
     '  const bool there = g_bells[kTrail].rests.load(std::memory_order_seq_cst);\n  me.turns.store((me.turns.load(std::memory_order_relaxed) | 1u) + 1u, std::memory_order_seq_cst);\n  if (!there) return;\n', 'word'),
    ('no second question before the sleep', H, 'const bool rests = still != 0 && now() == still;', 'const bool rests = still != 0;', 'word'),
    ('the second question before the helper says it sleeps', H,
     '  bell.rests.store(1, std::memory_order_relaxed);\n  std::atomic_thread_fence(std::memory_order_seq_cst);\n  const bool rests = still != 0 && now() == still;\n',
     '  const bool rests = still != 0 && now() == still;\n  bell.rests.store(1, std::memory_order_seq_cst);\n', 'word'),
    ('one thread that waits is enough', H, 'all_ &= turns;', 'all_ = turns | (sum_ > 1);', 'word'),
    ('nobody is woken', H, '      Ring(bell);\n  }', '      {}\n  }', 'word'),
    ('the wake-up does not reach the sleeper', R, '  RexSwitchWakeAddress(reinterpret_cast<volatile uint32_t*>(&bell.rings), -1);\n', '', 'runahead'),
    ('the run-ahead helper never sleeps', R, 'const bool stood = still != 0 && still == h.still && !took;', 'const bool stood = false;', 'runahead'),
    ('it sleeps whoever runs', R, 'still.Add(h.poster[k]);', '(void)k;', 'runahead'),
    ('a thread does not ask to be waited for', R, 'helper_rest::Wants(h.poster[k], helper_rest::kRunahead, listens && h.most_rest && !h.spare);', '', 'runahead'),
    ('a thread without posts is waited for all the same', R, 'h.silent[k] < 10; listens', 'true; listens', 'runahead'),
    ('a thread that posts again is not', R, 'h.silent[k] = h.heard[k] >= Helper::kHeard ? 0 : ', 'h.silent[k] = ', 'runahead'),
    ('a thread\'s end does not wake the helper', R, '    helper_rest::Ring(helper_rest::g_bells[helper_rest::kRunahead]);  // port 1733: the pass waited for below is not a rest away\n', '', 'runahead'),
    ('after a wake-up the slow rhythm', R, '      h.rest.worked = armGetSystemTick();  // (a thread is back: it looks as often as while posts come)\n', '', 'runahead'),
    ('the trail\'s too', T, '      worked = armGetSystemTick();  // (a thread is back: it looks as often as while visits come)\n', '', 'trail'),
    ('the A/B has no off half', R, '&& !(&rex_runahead_ab_off_ != nullptr && rex_runahead_ab_off_ == 4) ', '', 'runahead'),
    ('the trail\'s helper never sleeps', T, 'const bool stood = waiting != 0 && waiting == stood_at && !took && !gone;', 'const bool stood = false;', 'trail'),
    ('its threads do not ask to be waited for', T, 'helper_rest::kTrail, !spare && t.trail >= 0 && ', 'helper_rest::kTrail, false && ', 'trail'),
    ('its threads are not known', T, '      one.poster = t->poster;\n', '', 'trail'),
    ('1853: the bell does not say when it rang', R, '  bell.rung.store(armGetSystemTick(), std::memory_order_relaxed);  // port 1853\n', '', 'trail'),
    ('1853: a sleep that ends by itself counts as a ring', T, 'if (word.load(std::memory_order_acquire) != seen)', 'if (true)', 'trail'),
    ('1853: a sleep as long as asked for counts as late', T, 'const u64 until = armGetSystemTick() + armNsToTicks(u64(sleep));', 'const u64 until = armGetSystemTick();', 'trail'),
    ('1849: no short sleep', T, ' ? quick : p.sleep;', ' ? p.sleep : p.sleep;', 'trail'),
    ('1849: a short one after every look', T, 'const s64 soon = took && ', 'const s64 soon = ', 'trail'),
    ('1852: the work beside waits for the helper\'s rest', T, 'std::min(most_rest, most)', 'most_rest', 'trail'),
    ('1852: and is not asked for its next step', T, '      if (!left) more = true;\n', '      if (!left) {}\n', 'trail'),
    ('1852: it is done while there is time to spare', T, 'beside && !spare && p.limit.Beside()', 'beside && p.limit.Beside()', 'spare'),
    ('1851: the clock is read once only', T, '    Clock(p);\n', '', 'trail'),
    ('1851: the followers do not hear of it', T, 'one->follower.ahead = ahead, ', '', 'trail'),
    ('1851: the A/B has no off half', T, 'rex_runahead_ab_off_ == 9 ?', 'rex_runahead_ab_off_ == 99 ?', 'trail'),
    ('1851: the key does nothing', T, '  if (!p.by_clock) return;\n', '', 'spare'),
    ('1849: the A/B has no off half', T, ' && !(&rex_runahead_ab_off_ != nullptr && rex_runahead_ab_off_ == 7)', '', 'trail'),
    ('1846: one calm second is enough', H, 'if (calm_ < kCalm) ++calm_;', 'calm_ = kCalm;', 'spare'),
    ('1846: no room below the mark', H, 'used * 800 < took * pct * 7', 'used * 100 < took * pct', 'spare'),
    ('1846: the trail\'s helper goes on', T, 'if (!one || spare) break;', 'if (!one) break;', 'spare'),
    ('1846: the run-ahead helper goes on', R, 'ring + (spare ? 0 : h.followed)', 'ring + h.followed', 'spare'),
    ('1846: the trail\'s threads wake it all the same', T, 'helper_rest::kTrail, !spare && ', 'helper_rest::kTrail, ', 'spare'),
    ('1846: the run-ahead\'s too', R, 'listens && h.most_rest && !h.spare', 'listens && h.most_rest', 'spare'),
    ('1846: the trail\'s helper looks by the clock', T, '  if (Spares()) return 1;  // (port 1846: whoever runs)\n', '', 'spare'),
    ('1846: old visits are gone over', T, '          else if (back) one->follower.Skip(end);\n', '', 'spare'),
    ('1846: old posts are asked for', R, '= !h.stopped && !h.stale;', '= !h.stopped;', 'spare'),
    ('1846: the judge goes on', T, 'p.phase == Pace::kIdle && p.judged && helper_rest::g_spare', 'false && helper_rest::g_spare', 'spare'),
    ('1846: it does not wait for the judge\'s first look', T, '(p.judged || !p.judge) && ', '', 'spare'),
    ('1846: the A/B has no off half (trail)', T, ' && !(&rex_runahead_ab_off_ != nullptr && rex_runahead_ab_off_ == 5)', '', 'spare'),
    ('1846: the A/B has no off half (run-ahead)', R, ' && !(&rex_runahead_ab_off_ != nullptr && rex_runahead_ab_off_ == 5)', '', 'spare'),
    ('1900: they are followed all the same', T, 'if (!asks && held_rest) {', 'if (false) {', 'held'),
    ('1900: nobody learns what went by', T, 'one->held = false, one->follower.Learn(end);', 'one->held = false;', 'held'),
    ('1900: the A/B has no off half', T, 'rex_runahead_ab_off_ == 10)', 'rex_runahead_ab_off_ == 110)', 'held'),
    ('1900: the visits gone by are not counted', T, 'one->unseen += n, gone += n;', 'gone += n;', 'held'),
    ('1900: the busiest of the moment is the first', T, 'used = Choose(passed, HeldRest(p));', 'used = Choose(passed, false);', 'held'),
    ('1900: who is not followed has no visits', T, 'one.follower.counts.entries + one.unseen', 'one.follower.counts.entries', 'held'),
    ('1900: the others come back with the first', T, 'p.max_pct, HeldRest(p));', 'p.max_pct, false);', 'held'),
    ('1846: only one thread counts', T, 'if (t.ticks) used += ', 'if (t.ticks) used = ', 'spare'),
]
fails = []


def check(ok, what):
    if not ok:
        fails.append(what)
        print('FAIL:', what)


def read(path):
    return open(os.path.join(ROOT, path), encoding='utf-8', newline='').read().replace('\r\n', '\n')


def for_pc(text):
    """The file as it stands, but for what only the Switch's compiler takes."""
    text = re.sub(r'#include (<rex/(cvar|logging)\.h>|<rex/ppc/context\.h>|<switch\.h>|<malloc\.h>|<fmt/format\.h>|"[a-z_]+\.h").*\n', '\n', text)
    text = re.sub(r'extern "C" [^\n;]*__attribute__\(\(weak\)\);.*\n', '\n', text)
    text = re.sub(r'  uint32_t v;\n  __asm__ __volatile__\(\n.*?\n  return __builtin_bswap32\(v\);', '  (void)base, (void)ea;\n  return 0;', text, flags=re.S)
    text, n = re.subn(r'__asm__ __volatile__\("prfm [^"]*" : : "r"\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)\);', r'(void)(\1);', text)
    two = '__asm__ __volatile__("prfm pldl2keep, [%0, %w1, uxtw]" : : "r"(base), "r"(a));'  # (port 1848)
    n += text.count(two)
    text = text.replace(two, '(void)(base + a);')
    assert '__asm__' not in text and n, 'something of the Switch is left'
    return text


def sources(folder, changed=None):
    """What the program is made of, from the tree's files, or with one of them changed: (path, old, new)."""
    texts = {p: read(p) for p in (H, R, T)}
    if changed:
        path, old, new = changed
        assert texts[path].count(old) == 1, 'the place is not there once: ' + old
        texts[path] = texts[path].replace(old, new)
    os.makedirs(os.path.join(folder, 'rex'), exist_ok=True)
    open(os.path.join(folder, 'rex', 'helper_rest.h'), 'w', encoding='utf-8').write(texts[H])
    open(os.path.join(folder, 'runahead.inc'), 'w', encoding='utf-8').write(for_pc(texts[R]))
    open(os.path.join(folder, 'trail.inc'), 'w', encoding='utf-8').write(for_pc(texts[T]))


def build(folder, changed=None):
    sources(folder, changed)
    exe = os.path.join(folder, 'helper_rest_test.exe')
    r = subprocess.run([CXX, '-std=c++23', '-O2', '-static', '-pthread', '-D__SWITCH__', '-Wno-everything', '-I' + folder,
                        '-I' + os.path.join(ROOT, 'sdk/include'), os.path.join(ROOT, 'tools/tests/helper_rest_test.cpp'), '-o', exe],
                       capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[:3000])
        return None
    return exe


def run(exe, which):
    try:
        r = subprocess.run([exe, which], capture_output=True, text=True, timeout=90)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return 99, 'no end after 90 s'


def places():
    """Where a game thread's waits are told, and its start and end."""
    x = read('sdk/src/system/xthread.cpp')
    start = x.find('rex::helper_rest::ThreadStarts(ctx);')
    check(0 < start < x.find('rex::trail::ThreadStarts(ctx') and start < x.find('rex::runahead::ThreadStarts(ctx'), 'a thread is known before the helpers hear of it')
    ends = [m.start() for m in re.finditer(r'rex::runahead::ThreadEnds\(', x)]
    check(len(ends) == 3 and all('rex::helper_rest::ThreadEnds(' in x[e:e + 260] for e in ends), 'and given back after they have let go of it')
    check(re.search(r'const rex::helper_rest::Blocked blocked\(own\.poster\);[^\n]*\n#if REX_PLATFORM_SWITCH\n\s*svcSleepThread\(int64_t\(timeout_ms\) \* 1\'000\'000\);[^\n]*\n#else\n\s*rex::thread::Sleep\(std::chrono::milliseconds\(timeout_ms\)\);', x), 'KeDelayExecutionThread')  # (port 1912)
    o = read('sdk/src/system/xobject.cpp')
    check(re.search(r'GuestWaitRelease\(bool blocks, const rex::thread::OwnLine& own\)[^{]*blocked_\(blocks \? own\.poster : nullptr\)', o) and 'const rex::helper_rest::Blocked blocked_;' in o and o.count('GuestWaitRelease release(') == 4, 'the kernel\'s waits')
    check('const rex::helper_rest::Blocked blocked;' in read('sdk/src/core/frame_latency.cpp'), 'the late input\'s sleep')
    check(re.search(r'const rex::helper_rest::Blocked blocked\(a\.queue_pending\);[^\n]*\n\s*while \(a\.queue_pending\) \{', read('sdk/src/ui/switch_perf.cpp')), 'the present')
    # (port 2045: two ways to it, with and without a render thread, both behind the note)
    waits = re.search(r'const uint64_t done = \[\] \{\n(.*?)\n  \}\(\);', read('app/src/renut_engine/gpu/backend/render_thread.cpp').replace('\r\n', '\n'), re.S)
    check(waits and waits.group(1).lstrip().startswith('const rex::helper_rest::Blocked blocked;') and waits.group(1).count('return FrameWait();') == 2 and
          waits.group(1).rstrip().endswith('return FrameWait();'), 'the frame\'s wait')
    # (a race of a few instructions, not seen by running it: by the text)
    check(re.search(r'uint64_t StillOf\(const Helper& h\) \{\n  if \(g_changes\.load\(std::memory_order_acquire\) != h\.changes\) return 0;', read(R)), 'no sleep over a thread\'s end')
    check('target >= 1300 && target <= 1304 ? target - 1290' in read('app/src/renut_engine/gpu/banjo_renut_tuning.cpp'), 'the in-run A/B 1300')
    check('target == 689 ? 9' in read('app/src/renut_engine/gpu/banjo_renut_tuning.cpp'), 'the in-run A/B 689')
    check('target == 679 ? 7' in read('app/src/renut_engine/gpu/banjo_renut_tuning.cpp'), 'the in-run A/B 679')
    check('target == 677 ? 5' in read('app/src/renut_engine/gpu/banjo_renut_tuning.cpp'), 'the in-run A/B 677')
    check('target == 676 ? 4' in read('app/src/renut_engine/gpu/banjo_renut_tuning.cpp'), 'the in-run A/B 676')


def main():
    if not os.path.exists(CXX):
        print('no clang++: skipped')
        return 0
    places()
    only = [a for a in sys.argv[1:] if a.isdigit()]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        exe = build(tmp)
        if not exe:
            return 1
        for which in ('word', 'runahead', 'trail', 'spare', 'held'):
            code, out = run(exe, which)
            print(out, end='')
            check(code == 0, which)
        if '--mutants' in sys.argv:
            seen = 0
            todo = [m for i, m in enumerate(MUTANTS) if not only or str(i) in only]
            for i, (what, path, old, new, which) in enumerate(todo):
                folder = os.path.join(tmp, 'm%d' % i)
                exe = build(folder, (path, old, new))
                code, out = run(exe, which) if exe else (0, 'does not compile')
                seen += code != 0
                print('%-60s %s' % (what, 'seen' if code else 'NOT SEEN: ' + out[-200:]))
            check(seen == len(todo), '%d of %d broken forms seen' % (seen, len(todo)))
            print('%d of %d broken forms seen' % (seen, len(todo)))
    print('helper_rest_test:', 'ok' if not fails else '%d wrong' % len(fails))
    return bool(fails)


if __name__ == '__main__':
    sys.exit(main())
