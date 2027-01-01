"""tools/localize_native.py, RENUT_LOCALIZE_HOOK_ORIGINALS: a call of a function that Renut hooks hands over what the game's
original takes too, not only the parameters of the hook's C++ function (while Renut's renderer is not chosen the hook runs the
original). First tools/reg_liveness.py's taken_arguments() on small functions made by hand, then what a call hands over.

    python tools/tests/localize_hook_originals_test.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import localize_native as ln  # noqa: E402
import reg_liveness as rl  # noqa: E402

R, F = rl.R, rl.F
bad = []


def node(use=0, defn=0, succ=(), call=None, extra=(), indirect=False, hook=0, exit=False):
    n = rl.NodeX(use, defn)
    n.succ, n.call, n.extra, n.exit, n.tail, n.own = list(succ), call, tuple(extra), exit, False, 0
    if indirect or hook:
        n.own, n.use = use, use | (hook or rl.ARGUMENTS)
        n.indirect, n.hook = indirect, hook
    return n


def taken(functions, hooks=None):
    rl._hook_known = hooks or {}
    change = rl.may_change(functions)
    left = {a: rl.forward_leftovers(ns, [rl.left_by(n, change) for n in ns]) for a, ns in functions.items()}
    return rl.taken_arguments([1], functions, left)[1]


def check(name, got, want):
    if got != want:
        bad.append('%s: %s, not %s' % (name, got if isinstance(got, (list, set)) else rl.reg_names(got),
                                       want if isinstance(want, (list, set)) else rl.reg_names(want)))


def main():
    end = node(exit=True)
    check('read at once', taken({1: [node(use=R(8), succ=[1]), end]}), R(8))
    check('written first', taken({1: [node(defn=R(8), succ=[1]), node(use=R(8), succ=[2]), end]}), 0)
    check('written on one way only', taken({1: [node(succ=[1, 2]), node(defn=R(8), succ=[2]), node(use=R(8), succ=[3]), end]}), R(8))
    check('read in a loop before the write in it', taken({1: [node(succ=[1]), node(use=R(9), succ=[2]), node(defn=R(9), succ=[1, 3]), end]}), R(9))
    check('a register that is no argument', taken({1: [node(use=R(31) | R(1), succ=[1]), end]}), 0)
    leaf = [node(use=R(6) | F(1), succ=[1]), end]
    check('handed on to a direct callee', taken({1: [node(defn=F(1), succ=[1]), node(call=(2, True), succ=[2]), end], 2: leaf}), R(6))
    check('two calls down', taken({1: [node(call=(2, True), succ=[1]), end], 2: [node(call=(3, True), succ=[1]), end], 3: leaf}), R(6) | F(1))
    check('a second call: the first may have changed it',
          taken({1: [node(call=(2, True), succ=[1]), node(call=(3, True), succ=[2]), end], 2: [node(defn=R(6), succ=[1]), end], 3: leaf}), F(1))
    check('functions that call each other',
          taken({1: [node(call=(2, True), succ=[1]), end], 2: [node(use=R(5), succ=[1, 2]), node(call=(1, True), succ=[2]), end]}), R(5))
    check('a further target of a promoted call',
          taken({1: [node(call=(2, True), extra=[(3, True)], indirect=True, succ=[1]), end], 2: [node(use=R(4), succ=[1]), end], 3: leaf}),
          R(4) | R(6) | F(1))
    check('a call through a pointer', taken({1: [node(indirect=True, succ=[1]), end]}), 0)
    check('an import, by what it reads', taken({1: [node(hook=R(3) | R(4), defn=0, succ=[1]), end]}), R(3) | R(4))
    check('an import that tools/import_reads.py does not know (DbgPrint): the general arguments, no f1 and no v1',
          taken({1: [node(hook=rl.ARGUMENTS, succ=[1]), end]}), sum(R(n) for n in range(3, 11)))
    check('... but not what a call before it may have changed',
          taken({1: [node(call=(2, True), succ=[1]), node(hook=rl.ARGUMENTS, succ=[2]), end], 2: [node(defn=R(6), succ=[1]), end]}),
          sum(R(n) for n in (3, 4, 5, 7, 8, 9, 10)))
    check('a hooked callee: the hook\'s parameters and its original',
          taken({1: [node(call=(2, False), succ=[1]), end], 2: leaf}, {2: (R(3) | R(31), (2,))}), R(3) | R(6) | F(1))

    # what the call of a hooked function hands over
    name, address = 'sub_82000010', 0x82000010
    ln._PURE_HOOK_REACH = {name: (['r1', 'r3', 'r4'], ['r3'])}
    index = type('Index', (), {'funcs': {name: {'regs': ['r3', 'r7', 'r12', 'r31', 'f2']}}})
    ln._reg_liveness = {'originals': {address: R(8) | R(11) | F(1)}}
    ln.HOOK_ORIGINALS = True
    mention, change, callees = ln.Reach(index, None).own(name)
    check('handed over', mention, {'r1', 'r3', 'r4', 'r8', 'f1'})
    check('taken back', change, {'r3'})
    check('no callees', list(callees), [])
    ln._reg_liveness = {}
    check('without the table: what the original mentions', ln.Reach(index, None).own(name)[0], {'r1', 'r3', 'r4', 'r7', 'f2'})
    ln.HOOK_ORIGINALS = False
    check('switched off', ln.Reach(index, None).own(name)[0], {'r1', 'r3', 'r4'})
    off = subprocess.run([sys.executable, '-c', 'import localize_native as ln; print(ln.HOOK_ORIGINALS)'], cwd=os.path.join(ROOT, 'tools'),
                         env=dict(os.environ, RENUT_LOCALIZE_HOOK_ORIGINALS='0'), capture_output=True, text=True).stdout.strip()
    check('the switch', [off], ['False'])

    for b in bad:
        print('FAIL:', b)
    print('localize_hook_originals_test: %s' % ('%d failures' % len(bad) if bad else 'OK'))
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
