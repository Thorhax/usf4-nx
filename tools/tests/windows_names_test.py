#!/usr/bin/env python3
"""No variable of ours has a name that windows.h defines as an empty or other word (near, far, interface ...): such a file
compiles for the Switch and fails on the PC with "expected expression" (it happened twice on 2026-12-26 and 27).

  python tools/tests/windows_names_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORDS = 'near|far|interface|pascal|cdecl'
# a declaration (`bool far =`, `const float* near;`, `uint32_t small,`) or a structured binding / parameter of that name
DECL = re.compile(r'\b(?:bool|char|short|int|long|float|double|auto|size_t|unsigned|u?int(?:8|16|32|64)_t|[A-Z]\w*)\s*(?:const\s*)?[&*]*\s+[&*]*(%s)\s*(?=[=;,(){\[:])' % WORDS)
SKIP = re.compile(r'thirdparty|third_party|/generated/|/tests/|_switch\.|/switch/|horizon|deko3d', re.I)
# a file that takes the names back itself
UNDEF = re.compile(r'#\s*undef\s+(%s)\b' % WORDS)


def strip(text):
    text = re.sub(r'/\*.*?\*/', lambda m: '\n' * m[0].count('\n'), text, flags=re.S)
    return re.sub(r'"(?:\\.|[^"\\\n])*"|//[^\n]*', '""', text)


def bad(text):
    free = set(UNDEF.findall(text))
    text = strip(text)
    return [(text.count('\n', 0, m.start()) + 1, m[1]) for m in DECL.finditer(text) if m[1] not in free]


def main():
    assert bad('void f() { const bool far = 1; }') and bad('struct A { float near; };') and bad('int f(int far, int b);')
    assert not bad('int nearest = 1; // bool far = 1\nconst char* s = "bool far = 1";') and not bad('#undef far\nbool far = 1;')
    found, files = [], 0
    for top in ('app/src', 'sdk/src', 'sdk/include'):
        for folder, _, names in os.walk(os.path.join(ROOT, top)):
            for name in names:
                path = os.path.join(folder, name).replace('\\', '/')
                if not name.endswith(('.h', '.hpp', '.cpp', '.inl')) or SKIP.search(path[len(ROOT):]):
                    continue
                files += 1
                with open(path, encoding='utf-8', errors='replace') as f:
                    text = f.read()
                found += ['%s:%d: %s' % (path[len(ROOT) + 1:], line, word) for line, word in bad(text)]
    print('\n'.join(found) or 'ok: %d files, no variable named as one of windows.h\'s words' % files)
    return 1 if found or files < 300 else 0


if __name__ == '__main__':
    sys.exit(main())
