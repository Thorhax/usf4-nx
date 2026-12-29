#!/usr/bin/env python3
"""Port 2027 (juiced2-nx, EN07Z): a build with SSASR_NO_AB (no in-run A/B; what a release is built with) makes the A/B's words
g_ab_off and g_ab_off_plain constants (ssasr_no_ab.h). A file that declares them for itself, or writes them, outside an
'#if !defined(SSASR_NO_AB)' does not compile in it. Nobody makes that build here, so this looks at the source."""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
WORD = re.compile(r'\bextern\b[^;]*\bg_ab_off(_plain)?\b|\bg_ab_off_plain\s*=[^=]|\bg_ab_off\s*\.\s*store\s*\(|^\s*(std::atomic<int>|int)\s+g_ab_off(_plain)?\b')
NOT_IN = re.compile(r'!\s*defined\s*\(?\s*SSASR_NO_AB\b|ifndef\s+SSASR_NO_AB\b')
IN = re.compile(r'(?<!!)\bdefined\s*\(?\s*SSASR_NO_AB\b|ifdef\s+SSASR_NO_AB\b')


def outside(text):
    """The lines that a build with SSASR_NO_AB meets and that declare or write a word."""
    found, stack = [], []  # stack: whether this branch is left out of that build; None: not said
    for n, line in enumerate(text.splitlines(), 1):
        code = line.split('//')[0]
        m = re.match(r'\s*#\s*(if|ifdef|ifndef|elif|else|endif)\b(.*)', code)
        if m:
            kind, rest = m.group(1), m.group(1) + m.group(2)
            if kind in ('if', 'ifdef', 'ifndef'):
                without = bool(NOT_IN.search(rest)) and '||' not in rest
                with_it = bool(IN.search(rest)) and '||' not in rest and '&&' not in rest
                stack.append([without, with_it])
            elif kind in ('elif', 'else') and stack:
                stack[-1] = [stack[-1][1], False]
            elif kind == 'endif' and stack:
                stack.pop()
            continue
        if not any(s[0] for s in stack) and WORD.search(code):
            found.append((n, line.strip()))
    return found


def main():
    # the look itself
    assert outside('extern int g_ab_off_plain;') and outside('#if defined(X)\nextern std::atomic<int> g_ab_off;\n#endif')
    assert outside('#if defined(SSASR_NO_AB)\nextern int g_ab_off_plain;\n#endif')
    assert not outside('#if !defined(SSASR_NO_AB)\nextern int g_ab_off_plain;\n#endif')
    assert not outside('#if defined(SSASR_NO_AB)\n#include "a"\n#else\nextern int g_ab_off_plain;\n#endif')
    assert outside('#if !defined(SSASR_NO_AB)\n#endif\ng_ab_off_plain = 3;') and not outside('if (g_ab_off_plain == 3) {}')
    bad = []
    for top, _, files in os.walk(os.path.join(ROOT, 'app', 'src')):
        for f in files:
            if not f.endswith(('.h', '.cpp', '.inc')) or f == 'ssasr_no_ab.h':
                continue
            path = os.path.join(top, f)
            with open(path, encoding='utf-8', errors='replace') as h:
                text = h.read()
            if 'g_ab_off' in text:
                bad += ['%s:%d: %s' % (os.path.relpath(path, ROOT).replace(os.sep, '/'), n, l) for n, l in outside(text)]
    for b in bad:
        print('not for a build with SSASR_NO_AB (take ab_word.h):', b)
    print('no_ab_words_test:', 'FAILED' if bad else 'ok')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
