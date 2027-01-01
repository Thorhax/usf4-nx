#!/usr/bin/env python3
"""Port 932 (mua2-nx d16a208d): thread_semaphore_spin in threading_posix_horizon_waits.cpp (default 0 = off).

A model of the watch (yields until the count shows or the bound), and source checks: the key (default 0, range 0..100000), the watch only
when spin > 0, the wait is not a poll, no count shows, and it runs before the mutex is taken (no lock held), stops on a queued user callback
(interrupt), and never takes the count itself (the locked path below does, as before).

    python tools/tests/horizon_semaphore_spin_test.py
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


def watch(spin, timeout_ms, signaled_at, interrupt_at=None):
    """Yields spent in the watch: mirrors the source's loop."""
    if not (spin > 0 and timeout_ms != 0 and signaled_at != 0):
        return 0
    spent = 0
    for i in range(spin):
        spent += 1
        if signaled_at <= i + 1 or (interrupt_at is not None and interrupt_at <= i + 1):
            break
    return spent


check(watch(0, 100, 5) == 0, 'spin 0: no watch')
check(watch(50, 0, 5) == 0, 'a poll (timeout 0) never watches')
check(watch(50, 100, 0) == 0, 'a count already there: no watch')
check(watch(50, 100, 7) == 7, 'the release shows after 7 yields: stops there')
check(watch(50, 100, 1000) == 50, 'no release: bounded by the key')
check(watch(50, 100, 1000, interrupt_at=3) == 3, 'a queued user callback ends the watch')

h = read('sdk/src/core/threading_posix_horizon_waits.cpp')
m = re.search(r'REXCVAR_DEFINE_INT32\(thread_semaphore_spin, (\d+),.*?\.range\((\d+), (\d+)\)', h, re.S)
check(m and m.groups() == ('0', '0', '100000'), 'key default 0, range 0..100000')
i = h.find('Port 932 (mua2-nx, thread_semaphore_spin;')
blk = h[i:i + 1600]
check('if (spin > 0 && timeout.count() != 0 && !LikelySignaled())' in blk, 'only with the key on, not a poll, no count showing')
check('interrupt->load(std::memory_order_acquire)' in blk, 'a queued user callback ends it')
check(blk.find('for (int32_t i = 0; i < spin; ++i)') < blk.find('std::unique_lock<std::mutex> lock(mutex_, std::defer_lock);'), 'the watch runs before the mutex')
check('post_execution' not in blk.split('std::unique_lock')[0], 'the watch takes no count itself')
check('spin_latch' in blk, 'latched once (port 459)')
if FAILS:
    sys.exit(1)
print('horizon_semaphore_spin_test: OK')
