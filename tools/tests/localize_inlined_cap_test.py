"""The batch 1 fix of 2026-12-11 (tools/localize_native.py, INLINED_CAP; docs/game-code-ideas.md, "Bugs the batch's
checks found"): no function a copy header emits (its root, a member kept out of line) holds more than the cap of
inlined lines once GCC inlines its always_inline members at every call site, unless it has no member inlined twice.
Reads app/generated/hot as tools/localize_native.py wrote it; the source's switch and its guard.

    python tools/tests/localize_inlined_cap_test.py
"""
import functools
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HEAD = re.compile(r'^(\[\[gnu::always_inline\]\] static inline|BANJO_HOT_ROOT_SPEC static|static|'
                  r'\[\[gnu::noinline[^\]]*\]\] static) void (f_sub_[0-9A-F]{8})\(PPCContext& __restrict ctx.*\{$')
CALL = re.compile(r'\b(f_sub_[0-9A-F]{8})\(ctx, base, s')


def header_functions(path):
    lines = open(path, encoding='utf-8').read().split('\n')
    funcs, inline = {}, set()
    i = 0
    while i < len(lines):
        m = HEAD.match(lines[i])
        if not m:
            i += 1
            continue
        name = m.group(2)
        if 'always_inline' in m.group(1):
            inline.add(name)
        j = i + 1
        while j < len(lines) and lines[j] != '}':
            j += 1
        calls = {}
        for l in lines[i + 1:j]:
            for c in CALL.findall(l):
                calls[c] = calls.get(c, 0) + 1
        funcs[name] = (j - i - 1, calls)
        i = j
    return funcs, inline


def check_header(path, cap):
    """[(function, inlined lines, the most copies of one member)] of the emitted functions over the cap."""
    funcs, inline = header_functions(path)

    @functools.lru_cache(None)
    def size(f):
        own, calls = funcs.get(f, (0, {}))
        return own + sum(k * size(c) for c, k in calls.items() if c in inline)

    def most_copies(f):
        mult = {}

        def walk(g, k):
            for c, n in funcs.get(g, (0, {}))[1].items():
                if c in inline:
                    mult[c] = mult.get(c, 0) + k * n
                    walk(c, k * n)
        walk(f, 1)
        return max(mult.values(), default=0)
    out = []
    for f in funcs:
        if f in inline:
            continue
        s = size(f)
        if s > cap:
            out.append((f, s, most_copies(f)))
    return out


def main():
    bad = []
    t = open(os.path.join(ROOT, 'tools', 'localize_native.py'), encoding='utf-8').read()
    for need in ("INLINED_CAP = int(os.environ.get('RENUT_LOCALIZE_INLINED_CAP', '11000'))",
                 "cands = [((mult[b] - 1) * sz(b), b) for b in mult if b in forced and mult[b] > 1]",
                 "if INLINED_CAP > 0 and forced:"):
        if need not in t:
            bad.append('the source lost: ' + need[:80])
    # The cap runs after every rule that forces a member inline (the constant arguments' last) and before the
    # by-reference choice, which takes only forced members.
    i_cap = t.find('if INLINED_CAP > 0 and forced:')
    if not (t.find('CONST_ARG_FORCED[0] += 1') < i_cap < t.find('if MEMBER_REFS and (root not in hand or MEMBER_REFS_HAND):')):
        bad.append('the cap does not run between the last forced rule and the by-reference choice')
    # (The tool counts the generated functions' lines; a copy's body has more: its s.Hit counters and stop checks. The
    # check allows twice the cap in copy lines, which still catches the multiplying the cap is for.)
    cap = 2 * int(os.environ.get('RENUT_LOCALIZE_INLINED_CAP', '11000'))
    heads = glob.glob(os.path.join(ROOT, 'app', 'generated', 'hot', 'n_*.h'))
    over = 0
    if heads and cap > 0:
        for path in heads:
            for f, s, k in check_header(path, cap):
                if k > 1:
                    bad.append('%s: %s inlines to %d lines with a member copied %d times'
                               % (os.path.basename(path), f, s, k))
                else:
                    over += 1
        print('localize_inlined_cap_test: %d headers read; %d functions over %d lines with no member inlined twice'
              % (len(heads), over, cap))
    elif not heads:
        print('localize_inlined_cap_test: no app/generated/hot: the generated check skipped')
    if bad:
        print('\n'.join('FAIL: ' + b for b in bad[:30]))
        sys.exit(1)
    print('localize_inlined_cap_test: OK')


if __name__ == '__main__':
    main()
