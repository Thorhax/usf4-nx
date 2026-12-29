#!/usr/bin/env python3
"""Port 1922: the settings' descriptions, packed. Every one that stands in the sources comes back letter by letter with the words of the
committed sdk/include/rex/cvar_words.h; the compiler's packing (rex/cvar_text.h) gives the bytes that tools/cvar_words.py gives, and the
program's unpacking the text.
Run: python tools/tests/cvar_words_test.py   (clang++ in the PATH)
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import cvar_words as w


def array(text, name):
    body = re.search(r'char %s\[\] =\n(.*?);\n' % name, text, re.S).group(1)
    out = bytearray()
    for part in re.findall(r'"((?:[^"\\]|\\.)*)"', body):
        for m in re.finditer(r'\\(\d{3})|\\(.)|(.)', part, re.S):
            out.append(int(m[1], 8) if m[1] else ord(m[2] or m[3]))
    return bytes(out)


with open(os.path.join(ROOT, w.HEADER), encoding='utf-8') as f:
    head = f.read()
data, names, at = array(head, 'kWordList'), [], 0
while at < len(data):
    names.append(data[at + 1:at + 1 + data[at]])
    at += 1 + data[at]
assert w.header(names) == head, 'cvar_words.h is not what tools/cvar_words.py writes of its words'
assert len(set(names)) == len(names) and min(map(len, names)) >= 2 and max(map(len, names)) <= w.LONGEST

words = w.codes(names)
texts = w.descriptions()
before = after = 0
for name, text in texts.items():
    p, _ = w.pack(text, words)
    assert 0 not in p and w.unpack(p, names) == text, name
    before += len(text.encode('utf-8')) + 1
    after += len(p) + 1
assert len(texts) > 2000 and after < before * 0.45, (len(texts), before, after)

some = [t for _, t in sorted(texts.items())][::60] + w.made_texts(28) + [
    '', 'a', ' ', 'zq', '\u00e9', '\u2192 \u00d7 "x" \\ \n\t?', 'the', 'the the', '\x01\x02\x7f']
quoted = lambda t: '"' + ''.join('\\%03o' % b if b < 32 or b > 126 or chr(b) in '"\\?' else chr(b) for b in t.encode('utf-8')) + '"'
source = '#include <rex/cvar_text.h>\n#include <cstdio>\nusing namespace rex::cvar::text;\n#define T(s) {\\\n' \
         '  static constexpr auto l = Pack<Length(s)>(s); static constexpr auto p = Fit<l.size>(l);\\\n' \
         '  for (auto b : p.bytes) std::printf("%02x", b);\\\n  std::printf(" %d\\n", Unpack(p.bytes) == s); }\nint main() {\n' + \
         ''.join('T(%s)\n' % quoted(t) for t in some) + '  std::printf("%d\\n", Unpack(nullptr).empty());\n}\n'
with tempfile.TemporaryDirectory() as tmp:
    cpp, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
    with open(cpp, 'w', encoding='utf-8') as f:
        f.write(source)
    r = subprocess.run(['clang++', '-std=c++23', '-O1', '-static', '-fsanitize=undefined', '-fsanitize-trap=undefined', '-I',
                        os.path.join(ROOT, 'sdk/include'), cpp, '-o', exe], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[:3000]
    r = subprocess.run([exe], capture_output=True, text=True)
    assert r.returncode == 0
    lines = r.stdout.split('\n')
for text, line in zip(some, lines):
    assert line == w.pack(text, words)[0].hex() + '00 1', (text, line)
assert lines[len(some)] == '1'
print('cvar_words_test: ok (%d descriptions, %d -> %d bytes; %d words of %d bytes)' % (len(texts), before, after, len(names), len(data)))
