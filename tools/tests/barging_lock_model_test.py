"""Port 1170 (mf2_nx): every interleaving of rex/system/barging_lock.h's words for a few threads.

A model of BargingLock, one shared-memory step at a time (each atomic operation of EnterContended, HandOver and Leave
is a step; the PC's thread test cannot reach every order). Checked in every reachable state:
  - exclusion: at most one thread believes it owns the lock;
  - a grant is never lost or made twice: granted <= tickets, and a granted ticket's thread is still on its way in;
  - no dead end: from every state that is not the end some thread can move. With the sleeps' time limits taken away
    exactly one kind of sleeper is left behind: a ticket drawn during a release, whose thread looked at granted_ before
    the release's wake and slept after it (the lock is free then, nobody else waits: it costs that thread its 1 ms).
    No thread that sleeps on state_, and no ticket behind an owner, ever needs its time limit.
The steps mirror the C++; a change there wants the same change here.

Run: python tools/tests/barging_lock_model_test.py (exit 0: all pass)
"""
import sys

# A thread: (pc, rounds left, ticket or -1, seen). The shared words: state, tickets, granted.
IDLE, LOOK, XCHG, DRAW, SLEEP_S, SLEEP_G, HO1, HO2, HOW, IN, LV1, LV2, LV3, LV4, DONE = range(15)
NAMES = 'IDLE LOOK XCHG DRAW SLEEP_S SLEEP_G HO1 HO2 HOW IN LV1 LV2 LV3 LV4 DONE'.split()


def steps(shared, threads, i, timeouts):
    """All (shared, threads) reachable by one step of thread i."""
    state, tickets, granted = shared
    pc, rounds, ticket, seen = threads[i]
    out = []

    def go(sh, *t, others=None):
        ts = list(others if others is not None else threads)
        ts[i] = t
        out.append((sh, tuple(ts)))

    def wake(which, count):
        """The thread lists after a wake of `count` sleepers (-1 all) on a word: one list for each choice."""
        asleep = [k for k, t in enumerate(threads) if t[0] == which and k != i]
        if not asleep:
            return [threads]
        if count < 0:
            ts = list(threads)
            for k in asleep:
                ts[k] = (LOOK,) + ts[k][1:]
            return [tuple(ts)]
        res = []
        for k in asleep:
            ts = list(threads)
            ts[k] = (LOOK,) + ts[k][1:]
            res.append(tuple(ts))
        return res

    if pc == IDLE:  # TryEnter
        if rounds == 0:
            go(shared, DONE, 0, -1, 0)
        elif state == 0:
            go((1, tickets, granted), IN, rounds, -1, 0)
        else:
            go(shared, LOOK, rounds, -1, 0)
    elif pc == LOOK:  # granted_.load
        if ticket >= 0 and granted > ticket:
            go(shared, IN, rounds, -1, 0)
        else:
            go(shared, XCHG, rounds, ticket, granted)
    elif pc == XCHG:  # state_.exchange(2)
        new = (2, tickets, granted)
        if state == 0:
            if ticket < 0:
                go(new, IN, rounds, -1, 0)
            else:
                go(new, HO1, rounds, ticket, 0)  # out of turn
        elif ticket >= 0:
            if granted == seen:  # the address wait compares and sleeps in one step
                go(new, SLEEP_G, rounds, ticket, seen)
            # the wait's own look is a step after the exchange: the word may have moved on by then
            go(new, HOW, rounds, ticket, seen)
        else:
            go(new, DRAW, rounds, -1, 0)           # 1 ms old
            go(new, SLEEP_S, rounds, -1, 1)        # (seen = 1: about to compare)
    elif pc == HOW:  # about to sleep on granted_
        if granted == seen:
            go(shared, SLEEP_G, rounds, ticket, seen)
        else:
            go(shared, LOOK, rounds, ticket, 0)
    elif pc == DRAW:
        go((state, tickets + 1, granted), LOOK, rounds, tickets, 0)
    elif pc == SLEEP_S:
        if seen == 1:  # compare and sleep
            if state == 2:
                go(shared, SLEEP_S, rounds, ticket, 0)
            else:
                go(shared, LOOK, rounds, ticket, 0)
        elif timeouts:
            go(shared, LOOK, rounds, ticket, 0)
    elif pc == SLEEP_G:
        if timeouts:
            go(shared, LOOK, rounds, ticket, 0)
    elif pc == HO1:  # HandOver by a ticket out of turn (state_ is 2 already)
        go((2, tickets, granted + 1), HO2, rounds, ticket, 0)
    elif pc == HO2:
        for ts in wake(SLEEP_G, -1):
            go(shared, LOOK, rounds, ticket, 0, others=ts)
    elif pc == IN:
        go(shared, LV1, rounds, -1, 0)
    elif pc == LV1:  # Leave: Tickets()
        if tickets != granted:
            go((2, tickets, granted), LV2, rounds, -1, 0)
        else:
            go(shared, LV3, rounds, -1, 0)
    elif pc == LV2:
        go((state, tickets, granted + 1), LV4, rounds - 1, -1, 0)
    elif pc == LV3:  # state_.exchange(0)
        go((0, tickets, granted), IDLE if state != 2 else LV4, rounds - 1, -1, 0 if state != 2 else 1)
    elif pc == LV4:
        if seen == 0:  # after a hand-over: wake all tickets
            for ts in wake(SLEEP_G, -1):
                go(shared, IDLE, rounds, -1, 0, others=ts)
        elif seen == 1:  # wake one sleeper of state_
            for ts in wake(SLEEP_S, 1):
                go(shared, LV4, rounds, -1, 2, others=ts)
        else:
            if tickets != granted:
                for ts in wake(SLEEP_G, -1):
                    go(shared, IDLE, rounds, -1, 0, others=ts)
            else:
                go(shared, IDLE, rounds, -1, 0)
    return out


OWNING = {IN, LV1, LV2, LV3, HO1}


def explore(rounds, timeouts):
    start = ((0, 0, 0), tuple((IDLE, r, -1, 0) for r in rounds))
    seen, todo, bad, stuck, ends = {start}, [start], [], [], 0
    while todo:
        shared, threads = todo.pop()
        state, tickets, granted = shared
        owners = [k for k, t in enumerate(threads) if t[0] in OWNING]
        # a granted ticket whose thread has not looked yet owns the lock as well
        owners += [k for k, t in enumerate(threads) if t[2] >= 0 and granted > t[2] and t[0] not in OWNING]
        if len(owners) > 1:
            bad.append(('two owners', shared, threads))
        if granted > tickets:
            bad.append(('a grant without a ticket', shared, threads))
        if owners and state == 0:
            bad.append(('owned but free', shared, threads))
        moves = [n for i in range(len(threads)) for n in steps(shared, threads, i, timeouts)]
        if not moves:
            if all(t[0] == DONE for t in threads):
                ends += 1
                if state != 0 or tickets != granted:
                    bad.append(('not clean at the end', shared, threads))
            else:
                stuck.append((shared, threads))
        for n in moves:
            if n not in seen:
                seen.add(n)
                todo.append(n)
    return len(seen), bad, stuck, ends


def main():
    failed = 0
    for rounds in ((1, 1), (2, 2), (3, 2), (1, 1, 1), (2, 1, 1)):
        for timeouts in (True, False):
            n, bad, stuck, ends = explore(rounds, timeouts)
            if not timeouts:  # the one kind the time limit is for
                stuck = [(sh, ts) for sh, ts in stuck
                         if not (sh[0] == 0 and all(t[0] in (DONE, SLEEP_G) for t in ts))]
            ok = not bad and ends > 0 and not stuck
            print(f'{"ok  " if ok else "FAIL"} {len(rounds)} threads {rounds}, sleeps '
                  f'{"end by themselves" if timeouts else "end by a wake only"}: {n} states, {ends} ends, '
                  f'{len(stuck)} stuck, {len(bad)} bad')
            for b in (bad[:2] + stuck[:2] if not ok else []):
                print('    ', b[-2], [(NAMES[t[0]],) + t[1:] for t in b[-1]])
            failed += not ok
    print('all passed' if not failed else f'{failed} FAILED')
    return failed != 0


if __name__ == '__main__':
    sys.exit(main())
