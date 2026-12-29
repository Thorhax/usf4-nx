# Port 1000 (sleeping-dogs-nx, 2026-12-26): a mutant's owner and count are changed in an order that never lets the thread
# that released it last free the next owner's mutant. Checks the order in both waiting files, then runs every interleaving
# of "B takes the free mutant" with "A releases it once more" for the old order and the new.
#   python tools/tests/mutant_owner_order_test.py
import itertools
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
fails = 0


def check(ok, what):
    global fails
    print(('ok   ' if ok else 'FAIL ') + what)
    fails += not ok


for name in ('threading_posix.cpp', 'threading_posix_horizon_waits.cpp'):
    t = open(os.path.join(ROOT, 'sdk', 'src', 'core', name), encoding='utf-8').read().replace('\r\n', '\n')
    c = t[t.index('class PosixCondition<Mutant>'):]
    c = c[:c.index('class PosixCondition<Timer>')]
    rel = c[c.index('bool Release() {'):c.index('void', c.index('bool Release() {') + 20)]
    clears = [m.start() for m in re.finditer(r'owner_ = std::thread::id\{\};', rel)]
    lowers = [m.start() for m in re.finditer(r'__atomic_fetch_sub\(&count_|--count_;', rel)]
    check(len(clears) == 2 and len(lowers) == 2 and clears[0] < lowers[0] < clears[1] < lowers[1],
          name + ': the owner is cleared before each lowering of the count')
    post = c[c.index('void post_execution() override {'):]
    post = post[:post.index('\n  }\n')]
    own, raise_ = post.rindex('owner_ = std::this_thread::get_id();'), post.rindex('__atomic_fetch_add(&count_')
    check(own < raise_ < post.rindex('count_++;'), name + ': the owner is written before the count is raised')


def wrong_release(new):
    """True when some interleaving lets A's extra release lower B's count."""
    a_free = [('own', None), ('sub',)] if new else [('sub',)]          # A's proper release
    a_again = [('test_owner',), ('test_count',), ('sub_if',)]           # A releases what it does not hold any more
    b_take = [('own', 'B'), ('add',)] if new else [('add',), ('own', 'B')]
    steps_a = a_free + a_again
    for order in set(itertools.permutations('a' * len(steps_a) + 'b' * len(b_take))):
        owner, count, ok, seen_free, ia, ib = 'A', 1, True, False, 0, 0
        passed = [False, False]
        bad = False
        for who in order:
            if who == 'b':
                if ib == 0 and count != 0:
                    break  # B takes it only once it is free
                s = b_take[ib]
                ib += 1
                if s[0] == 'own':
                    owner = s[1]
                else:
                    count += 1
            else:
                s = steps_a[ia]
                ia += 1
                if s[0] == 'own':
                    owner = s[1]
                elif s[0] == 'sub':
                    count -= 1
                elif s[0] == 'test_owner':
                    passed[0] = owner == 'A'
                elif s[0] == 'test_count':
                    passed[1] = count > 0
                elif all(passed):
                    count -= 1
                    bad = True
        if bad:
            return True
    return False


check(wrong_release(False), 'the old order: an interleaving frees the new owner\'s mutant')
check(not wrong_release(True), 'the new order: none does')
print('FAILED' if fails else 'ALL OK')
sys.exit(1 if fails else 0)
