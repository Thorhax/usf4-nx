"""Game-code idea 271 (tools/reg_liveness.py, RENUT_LIVENESS_LEFTOVERS): what a call leaves in a volatile register is no
argument of a later call, the rest is as before. Small functions made by hand, through the rule's own passes.

    python tools/tests/liveness_leftovers_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import reg_liveness as rl  # noqa: E402

R = rl.R
bad = []


def node(use=0, defn=0, succ=(), call=None, indirect=False, hook=0, exit=False):
    n = rl.NodeX(use, defn)
    n.succ = list(succ)
    n.call = call
    n.exit = exit
    n.tail = False
    n.own = 0
    if indirect or hook:
        n.own = use
        n.use = use | rl.ARGUMENTS
        n.indirect, n.hook = indirect, hook
    return n


def check(name, got, want):
    if got != want:
        bad.append('%s: %s, not %s' % (name, rl.reg_names(got), rl.reg_names(want)))


def arguments(nodes, change):
    """the arguments each unknown call takes, after the rule"""
    left = [rl.left_by(n, change) for n in nodes]
    garbage = rl.forward_leftovers(nodes, left)
    return [rl.conventional(n) & ~g if n.indirect or n.hook else 0 for n, g in zip(nodes, garbage)], left, garbage


def main():
    KNOWN = (0x82000100, True)
    # what a callee may change: its own writes and its callees', not the results
    parsed = {0x82000100: [node(defn=R(4) | R(3) | R(31)), node(call=(0x82000200, True))],
              0x82000200: [node(defn=R(5))],
              0x82000300: [node(indirect=True)],
              0x82000400: [node(call=(0x82000400, True), defn=R(6))]}  # (calls itself)
    change = rl.may_change(parsed)
    check('changed, with the callee\'s', change[0x82000100], R(4) | R(5))
    check('changed by an unknown call', change[0x82000300], rl.LEFT_BY_CALL)
    check('changed by a recursive one', change[0x82000400], R(6))
    if rl.LEFT_BY_CALL & (R(3) | rl.F(1) | rl.V(1) | R(14) | R(31) | R(1)):
        bad.append('a result or a register the callee keeps counts as left over')

    # 1. call (changes r4, r5), then a call through a pointer: r4 and r5 are no arguments, r3 (the result) and r6 are
    line = [node(call=KNOWN, succ=[1]), node(indirect=True, succ=[2]), node(exit=True)]
    args, left, _ = arguments(line, change)
    if args[1] & (R(4) | R(5)) or not args[1] & R(3) or not args[1] & R(6):
        bad.append('1: a leftover counts as an argument, or a live register does not')
    # 2. r4 written between the two: an argument again
    line = [node(call=KNOWN, succ=[1]), node(defn=R(4), succ=[2]), node(indirect=True, succ=[3]), node(exit=True)]
    args, _, _ = arguments(line, change)
    if not args[2] & R(4) or args[2] & R(5):
        bad.append('2: a register written after the call')
    # 3. written on one of two ways only: an argument (it may be)
    line = [node(call=KNOWN, succ=[1, 2]), node(defn=R(4), succ=[2]), node(indirect=True, succ=[3]), node(exit=True)]
    args, _, _ = arguments(line, change)
    if not args[2] & R(4):
        bad.append('3: a register written on one way only')
    # 4. a loop: the second time round it holds what the call in the loop left, the first time the caller's: an argument
    line = [node(succ=[1]), node(indirect=True, succ=[1, 2]), node(exit=True)]
    args, _, _ = arguments(line, change)
    if not args[1] & R(4):
        bad.append('4: the first time round a loop')
    # 5. a hook, as a call through a pointer
    line = [node(call=KNOWN, succ=[1]), node(hook=1, succ=[2]), node(exit=True)]
    args, _, _ = arguments(line, change)
    if args[1] & (R(4) | R(5)):
        bad.append('5: a hook')

    # backward: an argument of the second call is not live before the first when the first may change it
    line = [node(succ=[1]), node(call=KNOWN, succ=[2]), node(indirect=True, succ=[3]), node(exit=True)]
    left = [rl.left_by(n, change) for n in line]
    live = rl.backward_conventional(line, [0, 0, R(4) | R(6) | R(3), 0], left, 0)
    check('live before the first call', live[1], R(6) | R(3))
    check('live before the second call', live[2], R(4) | R(6) | R(3))
    live = rl.backward_conventional(line, [0, 0, 0, 0], left, R(4) | R(7))      # what the function's caller hands on
    check('what the caller hands on, before calls that may change it', live[1] | live[2], 0)
    check('and with none after it', rl.backward_conventional([node(exit=True)], [0], [0], R(4) | R(7))[0], R(4) | R(7))

    text = open(os.path.join(ROOT, 'tools', 'reg_liveness.py'), encoding='utf-8').read()
    if "os.environ.get('RENUT_LIVENESS_LEFTOVERS', '1')" not in text:
        bad.append('no switch')
    for b in bad:
        print('FAIL:', b)
    print('liveness_leftovers_test: %s' % ('%d failures' % len(bad) if bad else 'OK'))
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
