"""An if, for, while or else without braces with two statements indented under it (28 December 2026).

Only the first is under it. Port 1174 put a line between `if (pool && render_target)` and the statement it guarded
(render/textures.cpp Create): from then on every texture made looked into the pool of render targets, with the pool's key
off too, and the pool's count of misses was every texture's. The host code (app/src, sdk, plume's own files) is searched for the form.

    python tools/tests/unbraced_two_lines_test.py [FILE...]
"""
import os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def bare(line):
    line = re.sub(r'"(\\.|[^"\\])*"', '""', line)
    line = re.sub(r"'(\\.|[^'\\])'", "' '", line)
    return re.sub(r'/\*.*?\*/', '', re.sub(r'//.*', '', line)).rstrip()


def indent(line):
    return len(line) - len(line.lstrip())


def condition_end(lines, at, k):
    """The place in 'at' of the line that closes the condition opened in at[k], when nothing but [[likely]] follows it there; else None."""
    if re.match(r'\s*(\}\s*)?else$', lines[at[k]]):
        return k
    depth = 0
    for j in range(k, min(k + 12, len(at))):
        text = lines[at[j]]
        for p, c in enumerate(text):
            depth += (c == '(') - (c == ')')
            if c == ')' and depth == 0:
                rest = re.sub(r'\[\[.*?\]\]', '', text[p + 1:]).strip()
                return j if not rest else None
    return None


def found(text):
    raw = text.split('\n')
    lines = [bare(line) for line in raw]
    at = [i for i, line in enumerate(lines) if line.strip()]
    out = []
    for k, i in enumerate(at):
        if not re.match(r'\s*((\}\s*)?else\s+)?(if|for|while)\b(\s+constexpr)?\s*\(', lines[i]) and not re.match(r'\s*(\}\s*)?else$', lines[i]):
            continue
        j = condition_end(lines, at, k)
        if j is None:
            continue
        while j + 1 < len(at) and re.fullmatch(r'\s*\[\[\w+\]\]', lines[at[j + 1]]):
            j += 1
        if j + 2 >= len(at):
            continue
        first, second = lines[at[j + 1]], lines[at[j + 2]]
        if first.lstrip().startswith(('#', '{', '[[')) or second.lstrip().startswith(('#', '}', 'else')):
            continue  # (a brace, or one of two lines by the preprocessor)
        if indent(first) > indent(lines[i]) and first.endswith(';') and indent(second) == indent(first):
            out.append((i + 1, raw[i].strip(), raw[at[j + 1]].strip(), raw[at[j + 2]].strip()))
    return out


SEEN = [  # (text, whether it is the form)
    ('  if (a && b)\n    c = d = 0;  // new\n    e = f(g);\n', True),
    ('  if (a &&\n      b(c))\n    d();\n    e();\n', True),
    ('  else\n    d();\n    e();\n', True),
    ('  for (int i = 0; i < 4; ++i)\n    d();\n\n    e();\n', True),
    ('  if (a) [[unlikely]]\n    d();\n    e();\n', True),
    ('  if (a)\n    d();\n  e();\n', False),
    ('  if (a) {\n    d();\n    e();\n  }\n', False),
    ('  if (a)\n    [[unlikely]] {\n    d();\n    e();\n  }\n', False),
    ('  if (a)\n    d(b,\n    c);\n  e();\n', False),
    ('  if (a)\n    d();\n    // a remark\n  e();\n', False),
    ('  if (a) return;\n    d();\n    e();\n', False),
]


def main():
    bad = 0
    for text, is_it in SEEN:
        if bool(found(text)) != is_it:
            bad += 1
            print('FAIL  the search itself: %r' % text)
    names = sys.argv[1:]
    if not names:
        listed = subprocess.run(['git', 'ls-files', 'app/src', 'app/thirdparty/plume/plume_*', 'sdk/src', 'sdk/include'], cwd=ROOT, capture_output=True,
                                text=True, check=True).stdout.split('\n')
        names = [n for n in listed if re.search(r'\.(cpp|cc|c|h|hpp|inl)$', n) and '/generated/' not in n]
    count = 0
    for name in names:
        try:
            with open(os.path.join(ROOT, name), encoding='utf-8', errors='replace') as f:
                text = f.read()
        except OSError:
            continue
        count += 1
        for line, a, b, c in found(text):
            bad += 1
            print('FAIL  %s:%d: %s | %s | %s' % (name, line, a[:80], b[:80], c[:80]))
    print('%d files: %s' % (count, '%d FAILED' % bad if bad else 'ALL OK'))
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
