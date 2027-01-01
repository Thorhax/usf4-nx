"""Port 1678: rex::thread::MaybeYield counts the quick yields in a row by the Switch's counter (19.2 MHz) and no longer by
steady_clock's nanoseconds. The two numbers in the source are read here and compared with the old rule (a yield within 20 us of the last
is quick; after the backoff's sleep the last one counts as 1 us earlier) for every phase of the conversion and every difference around
them. That clock is port 1489's (nanoseconds, core/library_calls_rule.h) or, without it, libnx's (multiples of 52 ns): at one single tick
(384, or 365 after a sleep) the old answer hung on the rounding; at every other difference the two must agree. Text only, no compiler.  python tools/tests/yield_clock_test.py"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    src = open(os.path.join(ROOT, 'sdk/src/core/threading_posix.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
    part = src[src.index('void MaybeYield() {'):src.index('void SyncMemory() {')]
    m = re.search(r'kQuick = (\d+), kMicrosecond = (\d+);', part)
    assert m, 'the two numbers are gone from MaybeYield'
    quick, micro = int(m.group(1)), int(m.group(2))
    assert 'in_a_row = now - previous < kQuick ? in_a_row + 1 : 0;' in part
    assert part.count('previous = chrono::RawTicks() - kMicrosecond;') == 1 and part.count('previous = chrono::RawTicks();') == 2
    assert part.index('#if defined(__SWITCH__)') < part.index('kQuick') < part.index('#endif')
    raw = open(os.path.join(ROOT, 'sdk/include/rex/chrono/raw_ticks.h'), encoding='utf-8').read()
    assert 'mrs %0, cntpct_el0' in raw and 'ms * 19200' in raw

    def libnx(tick):  # __syscall_clock_gettime: whole seconds, then the rest in steps of its resolution
        return tick // 19200000 * 10**9 + tick % 19200000 * 10000 // 192 // 52 * 52

    rule = open(os.path.join(ROOT, 'sdk/src/core/library_calls_rule.h'), encoding='utf-8').read()
    per_tick = ((625 << 58) + 11) // 12
    assert '(625) << 58) + 11) / 12)' in rule and '(ticks << 6) * per_tick) >> 64)' in rule

    def ours(tick):
        return ((tick << 6) * per_tick) >> 64

    n, both = 0, [set(), set()]
    second = 52 * 19200000
    for start in list(range(10**9, 10**9 + 1300)) + list(range(second - 800, second + 100)):  # (the phases, and a second's end)
        for gone in list(range(300, 460)) + [0, 1, 2, 50, 4096, 19200000]:
            now = start + gone
            for ns in (libnx, ours):
                for i, (old, new) in enumerate((((ns(now) - ns(start) < 20000), now - start < quick),
                                                ((ns(now) - (ns(start) - 1000) < 20000), now - (start - micro) < quick))):
                    if old != new:
                        both[i].add(gone)
                    n += 1
    print('differences where the old clock answered by its rounding:', both)
    assert both[0] <= {384} and both[1] <= {365}, both
    # a thread's first yield: the last one is 0, as the clock's own zero was: quick only in the machine's first 20 us
    assert all((ns(t) < 20000) == (t < quick) for t in range(0, 4096) if t != quick for ns in (libnx, ours))
    print('yield_clock_test: ok, %d cases' % n)


if __name__ == '__main__':
    sys.exit(main())
