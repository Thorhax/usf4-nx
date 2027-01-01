"""Port 1770 (svr2007-nx, 2026-12-27): no std::thread::detach() in code the Switch build compiles. devkitA64's newlib has no pthread_detach:
detach() throws std::system_error ("Function not implemented") and the game ends there (ports 284, 537, 1770). A thread that lives as
long as the process is kept instead (`new std::thread(...)`), or is a libnx thread. detach() may stand where the Switch does not go:
in the #else of `#if defined(__SWITCH__)` / `#if REX_PLATFORM_SWITCH`, or under their #if !.
Run: python tools/tests/no_detach_on_switch_test.py
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SWITCH = re.compile(r'__SWITCH__|REX_PLATFORM_SWITCH')
PC_ONLY = re.compile(r'\b_WIN32\b|\b_MSC_VER\b')


def on_switch(condition):
    """What an #if says about the Switch: True (its code), False (not its code), None (says nothing)."""
    c = re.sub(r'\s+', '', condition)
    if re.fullmatch(r'(!defined\(?__SWITCH__\)?|!REX_PLATFORM_SWITCH|!\(?defined\(__SWITCH__\)\)?)(&&.*)?', c):
        return False
    if re.fullmatch(r'(defined\(?__SWITCH__\)?|REX_PLATFORM_SWITCH)', c):
        return True
    if PC_ONLY.search(c) and '!' not in c and '||' not in c:
        return False
    return None


def detaches(text):
    """The lines of `text` with a detach() that the Switch compiles."""
    found, stack = [], []
    for number, line in enumerate(text.split('\n'), 1):
        m = re.match(r'\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b(.*)', line)
        if m:
            word, rest = m[1], m[2].split('//')[0].strip()
            if word == 'if':
                stack.append(on_switch(rest))
            elif word == 'ifdef':
                stack.append(on_switch('defined(' + rest + ')'))
            elif word == 'ifndef':
                stack.append(on_switch('!defined(' + rest + ')'))
            elif word == 'else' and stack:
                stack[-1] = None if stack[-1] is None else not stack[-1]
            elif word == 'elif' and stack:
                stack[-1] = False if stack[-1] else None
            elif word == 'endif' and stack:
                stack.pop()
            continue
        if re.search(r'\.detach\(\)', line.split('//')[0]) and False not in stack:
            found.append(number)
    return found


def main():
    bad = []
    # The reading itself.
    cases = [('std::thread(f).detach();', [1]),
             ('#if defined(__SWITCH__)\nx();\n#else\nstd::thread(f).detach();\n#endif', []),
             ('#if REX_PLATFORM_SWITCH\nstd::thread(f).detach();\n#else\n#endif', [2]),
             ('#ifndef __SWITCH__\nt.detach();\n#endif\nt.detach();', [4]),
             ('#ifdef _WIN32\nt.detach();\n#endif', []),
             ('// t.detach();', [])]
    for text, want in cases:
        if detaches(text) != want:
            bad.append('the reader: %r gives %r' % (text, detaches(text)))
    files = [p for top in ('app/src', 'sdk/src', 'sdk/include') for p in (ROOT / top).rglob('*') if p.suffix in ('.cpp', '.h', '.inc', '.inl', '.hpp')]
    for path in files:
        text = path.read_text(encoding='utf-8', errors='replace')
        if '.detach()' in text:
            bad += ['%s:%d: a detached thread in code of the Switch' % (path.relative_to(ROOT).as_posix(), n) for n in detaches(text)]
    if len(files) < 100:
        bad.append('only %d files read' % len(files))
    print('\n'.join(bad) if bad else 'no_detach_on_switch_test: OK (%d files)' % len(files))
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
