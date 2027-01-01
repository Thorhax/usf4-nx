#!/usr/bin/env python3
"""A setting that one file defines (REXCVAR_DEFINE_...) and another declares (REXCVAR_DECLARE) must not be defined inside an
unnamed namespace: each file compiles, and only the program's link says "undefined reference to FLAGS_..._cell_" (port 1419's
first form, 27 December 2026)."""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOKENS = re.compile(r'namespace\s*\{|\{|\}|REXCVAR_DEFINE_\w+\(\s*(\w+)')


def bare(text):
    text = re.sub(r'//[^\n]*', '', text)
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    text = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', text)
    return re.sub(r"'(?:\\.|[^'\\\n])+'", '0', text)


def defined(text):
    """[(setting, inside an unnamed namespace)]"""
    out, stack = [], []
    for m in TOKENS.finditer(bare(text)):
        if m[0] == '}':
            if stack:
                stack.pop()
        elif m[0].endswith('{'):
            stack.append(m[0] != '{')
        else:
            out.append((m[1], any(stack)))
    return out


def main():
    own = 'namespace {\nint a() { return \'{\'; }  // }\nREXCVAR_DEFINE_BOOL(x, false, "}", "");\n}\nREXCVAR_DEFINE_INT32(y, 1, "", "");\n'
    if defined(own) != [('x', True), ('y', False)]:
        sys.exit('FAIL: the scan itself: %s' % defined(own))
    names = subprocess.run(['git', '-C', ROOT, 'ls-files', 'app/src', 'sdk/src', 'sdk/include', 'app/thirdparty/plume'],
                           capture_output=True, text=True, check=True).stdout.split('\n')
    declared, at = {}, {}
    for name in names:
        if not name.endswith(('.cpp', '.h', '.hpp', '.inl')) or not os.path.exists(os.path.join(ROOT, name)):
            continue
        text = open(os.path.join(ROOT, name), encoding='utf-8', errors='replace').read()
        if 'REXCVAR_' not in text:
            continue
        for m in re.finditer(r'REXCVAR_DECLARE\(\s*[^,()]+,\s*(\w+)\)', text):
            declared.setdefault(m[1], set()).add(name)
        for setting, hidden in defined(text):
            if hidden:
                at.setdefault(setting, set()).add(name)
    bad = ['%s: defined in %s inside an unnamed namespace, read by %s' % (s, ', '.join(sorted(at[s])), ', '.join(sorted(declared[s] - at[s])))
           for s in sorted(at) if declared.get(s, set()) - at[s]]
    if bad:
        sys.exit('FAIL: ' + '; '.join(bad))
    print('setting_scope_test: OK (%d settings declared in other files)' % len(declared))


if __name__ == '__main__':
    main()
