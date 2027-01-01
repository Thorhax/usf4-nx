#!/usr/bin/env python3
"""Port 439 (2026-11-30; Theft4-NX's guard prefix re-run, its U12 8056393, GPL-3.0): the guard's tally of one guarded
call's passes (app/src/cpu/banjo_hot_guest.cpp, Check), checked without a build. A model of Check's loop before and
after the port is run over every sequence of three pass outcomes (kEqual, kDifferent, kPathsDiffer, kNotComparable,
kPrefixDiffer), and the source is checked to hold the model's statements in the model's order (so the model cannot
drift from the code unnoticed). Checks:
  - banjo_hot_guard_prefix_repeat false: every count and every action is the one before the port;
  - true: a copy is switched off exactly when it was before (the port only changes counts: diagnostic); every call
    still ends with one real run (the original's, or the copy's / the original's after a pass that ran nothing);
    prefix_differ counts a call only when all three passes had the prefix difference; prefix_not_repeated counts a
    prefix difference the next pass did not have, and only that (Theft4 also counted a not-comparable pass after a
    real difference); not_repeated stays "a real difference, then equal".
The real test of the copies is a PC guard run; this checks the bookkeeping. Reads files only.
  python -I tools/tests/guard_prefix_repeat_test.py
"""
import itertools
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, 'app', 'src', 'cpu', 'banjo_hot_guest.cpp')
EQ, DIFF, PATHS, NC, PD = 'kEqual', 'kDifferent', 'kPathsDiffer', 'kNotComparable', 'kPrefixDiffer'
KEYS = ('compared', 'not_comparable', 'differences', 'not_repeated', 'prefix_differ', 'prefix_not_repeated')
ATTEMPTS = 3

failures = 0
checks = 0


def check(cond, what):
    global failures, checks
    checks += 1
    if not cond:
        failures += 1
        print('FAIL:', what)


def before(passes):
    """Check before port 439: Attempt counted a prefix difference at once and gave kNotComparable."""
    c = dict.fromkeys(KEYS, 0)
    for attempt, out in enumerate(passes, 1):
        if out == PD:
            c['prefix_differ'] += 1
            out = NC
        if out == NC:
            c['not_comparable'] += 1
            return c, 'copy', False, attempt
        if out == EQ:
            c['compared'] += 1
            c['not_repeated'] += attempt > 1
            return c, 'original', False, attempt
        if attempt < ATTEMPTS:
            continue
        c['compared'] += 1
        c['differences'] += 1
        return c, 'original', True, attempt


def after(passes, repeat):
    """Check after port 439 (the statements the source must hold: SOURCE below)."""
    c = dict.fromkeys(KEYS, 0)
    previous, prefix_passes, prefix_seen, differed = EQ, 0, False, False
    for attempt, out in enumerate(passes, 1):
        if out == PD and not repeat:  # Attempt without the key: counted at once, not comparable
            c['prefix_differ'] += 1
            out = NC
        if previous == PD and out != PD:
            c['prefix_not_repeated'] += 1
        previous = out
        prefix_passes = prefix_passes + 1 if out == PD else 0
        prefix_seen |= out == PD
        if out == PD and attempt < ATTEMPTS:
            continue
        if out == PD and prefix_passes == ATTEMPTS:
            c['prefix_differ'] += 1
        if out in (NC, PD):
            c['not_comparable'] += 1
            return c, 'copy', False, attempt
        if out == EQ:
            c['compared'] += 1
            c['not_repeated'] += differed
            return c, 'original', False, attempt
        differed = True
        if attempt < ATTEMPTS:
            continue
        if prefix_seen:
            c['not_comparable'] += 1
            return c, 'original', False, attempt
        c['compared'] += 1
        c['differences'] += 1
        return c, 'original', True, attempt


OUTCOMES = (EQ, DIFF, PATHS, NC, PD)
for passes in itertools.product(OUTCOMES, repeat=ATTEMPTS):
    name = '/'.join(p[1:] for p in passes)
    old = before(passes)
    off = after(passes, False)
    on = after(passes, True)
    check(off == old, f'{name}: without the key the counts or actions changed: {off} against {old}')
    check(on[2] == old[2], f'{name}: the key changed whether the copy is switched off')
    check(on[1] in ('copy', 'original'), f'{name}: no real run')
    used = passes[:on[3]]
    check(on[0]['prefix_differ'] == (used == (PD,) * ATTEMPTS),
          f'{name}: prefix_differ {on[0]["prefix_differ"]} (only when every pass has the prefix difference)')
    transitions = sum(1 for a, b in zip(used, used[1:]) if a == PD and b != PD)
    check(on[0]['prefix_not_repeated'] == transitions,
          f'{name}: prefix_not_repeated {on[0]["prefix_not_repeated"]}, prefix differences not repeated {transitions}')
    real_then_equal = used[-1] == EQ and any(p in (DIFF, PATHS) for p in used[:-1])
    check(on[0]['not_repeated'] == int(real_then_equal), f'{name}: not_repeated {on[0]["not_repeated"]}')
    if PD not in used:
        check(on == old, f'{name}: without a prefix difference the key changed something')
    # Theft4's U12 counted every not-comparable pass after the first as not repeated: here only after a prefix one.
    if len(used) > 1 and used[-1] == NC and PD not in used:
        check(on[0]['prefix_not_repeated'] == 0, f'{name}: a not-comparable pass after a real difference counted')

# The source holds the model's statements, in its order.
src = open(SRC, encoding='utf-8').read()
m = re.search(r'\nvoid Check\(Hook& h, PPCContext& ctx, uint8_t\* base, uint32_t& counter\) \{\n(.*?)\n\}\n', src, re.S)
check(m is not None, 'banjo_hot_guest.cpp: Check not found')
SOURCE = ['constexpr int kAttempts = kGuardPasses;',
          'Outcome previous = Outcome::kEqual;',
          'int prefix_passes = 0;',
          'bool prefix_seen = false;',
          'bool differed = false;',
          # port 1167: with renut_hot_guard_patience 0, again() is attempt < kAttempts and the last pass is number kAttempts
          'if (attempt >= kAttempts + patience) return false;',
          'const Outcome outcome = Attempt(h, ctx, base, t, diff);',
          'if (previous == Outcome::kPrefixDiffer && outcome != Outcome::kPrefixDiffer)',
          'h.prefix_not_repeated.fetch_add(1, std::memory_order_relaxed);',
          'previous = outcome;',
          'prefix_passes = outcome == Outcome::kPrefixDiffer ? prefix_passes + 1 : 0;',
          'prefix_seen |= outcome == Outcome::kPrefixDiffer;',
          'if (outcome == Outcome::kPrefixDiffer && again(attempt)) continue;',
          'if (outcome == Outcome::kPrefixDiffer && prefix_passes == attempt) {',
          'h.prefix_differ.fetch_add(1, std::memory_order_relaxed)',
          'if (outcome == Outcome::kNotComparable || outcome == Outcome::kPrefixDiffer) {',
          'h.not_comparable.fetch_add(1, std::memory_order_relaxed);',
          'h.native(ctx, base);',
          'if (outcome == Outcome::kEqual) {',
          'if (differed) h.not_repeated.fetch_add(1, std::memory_order_relaxed);',
          'differed = true;',
          'if (attempt < kAttempts + (prefix_seen ? 0 : patience)) {',
          'continue;',
          'if (prefix_seen) {',
          'h.not_comparable.fetch_add(1, std::memory_order_relaxed);',
          'if (outcome == Outcome::kPathsDiffer) h.orig(ctx, base);',
          'return;',
          'h.differences.fetch_add(1, std::memory_order_relaxed)',
          'h.state.store(kOff, std::memory_order_relaxed);']
if m:
    body, at = m.group(1), 0
    for s in SOURCE:
        k = body.find(s, at)
        check(k >= 0, f'Check: "{s}" not found after the statements before it')
        at = k + len(s) if k >= 0 else at
    code = re.sub(r'//[^\n]*', '', body)
    check(code.count('kPrefixDiffer') == 7, 'Check: kPrefixDiffer used other than the model says')
# Attempt gives kPrefixDiffer only with the key; the key is read once, on by default.
check(re.search(r'\} else if \(PrefixRepeat\(\)\) \{\n\s+diff = std::move\(where\);[^\n]*\n\s+return Outcome::kPrefixDiffer;',
                src) is not None, 'Attempt: kPrefixDiffer not behind PrefixRepeat()')
check(src.count('return Outcome::kPrefixDiffer;') == 1, 'Attempt: kPrefixDiffer returned elsewhere too')
check(re.search(r'static const bool on = REXCVAR_GET\(banjo_hot_guard_prefix_repeat\);|LatchedFlag\(\w+, \[\] { return bool\(REXCVAR_GET\(banjo_hot_guard_prefix_repeat\)\); }\);', src) is not None,
      'PrefixRepeat: the key not read once')
check(re.search(r'REXCVAR_DEFINE_BOOL\(banjo_hot_guard_prefix_repeat, true, "Banjo/Enhancements",.*?\)\n'
                r'\s+\.lifecycle\(rex::cvar::Lifecycle::kInitOnly\);', src, re.S) is not None,
      'banjo_hot_guard_prefix_repeat: not an init-only key, true by default')
hdr = open(os.path.join(ROOT, 'app', 'src', 'cpu', 'banjo_hot_guest.h'), encoding='utf-8').read()
check('std::atomic<uint64_t> prefix_not_repeated{0};' in hdr, 'banjo_hot_guest.h: Hook::prefix_not_repeated')

print(f'guard_prefix_repeat_test: {checks} checks,', 'ALL OK' if not failures else f'{failures} FAILED')
sys.exit(1 if failures else 0)
