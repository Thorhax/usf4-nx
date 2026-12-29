#!/usr/bin/env python3
"""Port 942 (mua2-nx d16a208d): mua2_blank_frames_dump_seconds (default 0 = off), the blank-frame dump, and the wait registry's last setter.

A model of the detector (frames presented while the draw counter has not moved for N seconds: one dump per stretch, a line when drawing
resumes, the watchdog told "no frame" meanwhile) and source checks: the key's default and range, that nothing turns the wait registry on
with the key off, the TurnOn entry, the setter recorded at a set (not at a reset), and the thread id on the PC.

    python tools/tests/blank_frames_dump_test.py
"""
import os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print('FAIL:', what)


def detector(blank_s, frames):
    """frames: [(t_seconds, draws)] -> (dumps, resumed lines, frames reported to the watchdog)."""
    last_draws, last_drawn, dumped = 0, None, False
    dumps = resumed = watchdog = 0
    for t, draws in frames:
        blank = False
        if blank_s > 0:
            if draws != last_draws:
                if dumped:
                    resumed += 1
                last_draws, last_drawn, dumped = draws, t, False
            elif last_drawn is not None and t - last_drawn >= blank_s:
                blank = True
                if not dumped:
                    dumped = True
                    dumps += 1
        if not blank:
            watchdog += 1
    return dumps, resumed, watchdog


still = [(t * 0.1, 7) for t in range(100)]       # 10 s of frames with no draw after one draw
seq = [(0.0, 5)] + still[1:]
check(detector(0, seq) == (0, 0, 100), 'key 0: no dump, every frame reaches the watchdog')
d, r, w = detector(2, seq)
check(d == 1 and r == 0 and w < 100, 'key 2: one dump for the stretch, the watchdog sees fewer frames: %r' % ((d, r, w),))
d, r, w = detector(2, seq + [(10.1, 8)])
check(d == 1 and r == 1, 'a draw after the dump: one "draws again" line')
check(detector(2, [(0.1 * i, i) for i in range(50)])[0] == 0, 'a game that keeps drawing never dumps')

p = read('app/src/profiler/profiler.cpp')
check(re.search(r'REXCVAR_DEFINE_INT32\(mua2_blank_frames_dump_seconds, 0, "Nuts&Bolts/Profiler"', p) and '.range(0, 60)' in p, 'the key, off, range 0..60')
check('if (REXCVAR_GET(mua2_blank_frames_dump_seconds) > 0)\n    rex::system::waitreg::TurnOn(true, true);' in p, 'the wait registry is turned on only with the key')
check('mua2_wait_census' not in p, 'no census key here')
check('if (!blank)' in p and 'os::switch_stall_watch::OnFrame();' in p, 'the watchdog skips blank frames')
w = read('sdk/include/rex/system/wait_registry.h')
check('void TurnOn(bool waits, bool reads);' in w and 'uint32_t last_setter = 0;' in w, 'header: TurnOn and last_setter')
c = read('sdk/src/system/wait_registry.cpp')
def turn_on(body, waits, reads):
    """TurnOn(waits, reads) run by its text: {what it changes: the value}. Only `if (waits)` / `if (reads)` with stores and SetWaitGate are known: anything
    else is an answer of its own, so that a new kind of statement has to be looked at here."""
    body = re.sub(r'//[^\n]*', '', body)
    out, at = {}, 0
    part = re.compile(r'\s*if \((waits|reads)\)\s*(?:\{([^{}]*)\}|([^;{}]*;))')
    while m := part.match(body, at):
        at = m.end()
        if not (waits if m[1] == 'waits' else reads):
            continue
        for s in filter(None, (x.strip() for x in (m[2] or m[3]).split(';'))):
            q = re.fullmatch(r'(\w+)\.store\((true|false), std::memory_order_\w+\)', s) or \
                re.fullmatch(r'(?:rex::kernel::)?SetWaitGate\((?:rex::kernel::)?(\w+), (true|false)\)', s)
            out[q[1] if q else s] = q[2] == 'true' if q else 'unknown'
    if body[at:].strip():
        out[body[at:].strip()] = 'unknown'
    return out


body = re.search(r'\nvoid TurnOn\(bool waits, bool reads\) \{\n(.*?)\n\}\n', c, re.S)
WAITS, READS = {'g_on': True, 'kWaitGateNotes': True}, {'g_reads_on': True}  # (port 1463: the kernel's imports ask the gate)
for a, b in ((False, False), (True, False), (False, True), (True, True)):
    got = turn_on(body[1], a, b) if body else None
    check(got == {**(WAITS if a else {}), **(READS if b else {})}, 'TurnOn(%s, %s) turns on what it is asked for and nothing off: %r' % (a, b, got))
i = c.find('e.last_reset_ns.store')
j = c.find('e.last_setter.store(HostThreadId()')
check(0 < i < j, 'the setter is recorded on the set branch, after the reset branch')
check('rex::thread::current_thread_system_id()' in c and 'threadGetCurHandle()' in c, 'the Switch handle or the PC thread id')
if FAILS:
    sys.exit(1)
print('blank_frames_dump_test: OK')
