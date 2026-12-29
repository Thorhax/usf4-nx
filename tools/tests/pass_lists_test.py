#!/usr/bin/env python3
"""pass_lists_test.py: the renderer's short lists on the stack hold what is put into them (port 1864).
FSR 3.1's state pass has five targets, and the list its framebuffer was made from had room for four: the compiler left the fifth store out and the graphics layer took the
word behind the list, an address on the stack, for a texture. The GPU then drew into whatever memory that named: nothing seen in one scene, the whole console stopped in
another (28 December 2026). The list of the first frame's transitions was too short as well (up to ten, room for eight). Read here from the sources: every call that makes a
framebuffer from a list, and every run of transitions between two that are recorded, against the room the list has.
  python tools/tests/pass_lists_test.py [FOLDER]   (default: app/src/renut_engine/gpu/render of this tree)"""
import os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', '..', 'app', 'src', 'renut_engine', 'gpu', 'render')


def body(s, i):
    """the braces that open at or behind i: (their text, end)"""
    a = s.index('{', i); d = 0
    for k in range(a, len(s)):
        d += (s[k] == '{') - (s[k] == '}')
        if d == 0:
            return s[a + 1:k], k
    raise ValueError


def room(s, text):
    """the size a declaration gives: a number, or a constant of the file"""
    if text.isdigit():
        return int(text)
    return int(re.search(r'constexpr \w+ %s = (\d+)' % text, s)[1])


def entries(t):
    """how many entries a list in braces has"""
    d = n = 0
    for c in t:
        d += (c in '([{') - (c in ')]}')
        n += c == ',' and d == 0
    return n + 1 if t.strip() else 0


def look(name, s):
    s = re.sub(r'//[^\n]*', '', s); bad = []; seen = 0
    for m in re.finditer(r'unique_ptr<plume::RenderFramebuffer> (\w+)\((?:[^()]*)initializer_list<', s):  # a helper that makes one from a list
        t, _ = body(s, m.start()); r = re.search(r'RenderTexture \*\w+\[(\w+)\]', t)
        if not r:
            continue
        have = room(s, r[1])
        for c in re.finditer(r'(?<!> )\b%s\(\w+, \{' % m[1], s):
            n = entries(body(s, c.start())[0]); seen += 1
            if n > have:
                bad.append('%s: %s from %d targets, room for %d' % (name, m[1], n, have))
    for m in re.finditer(r'struct (\w+) \{\s*(?:static constexpr \w+ \w+ = \d+;\s*)?plume::RenderTextureBarrier list\[(\w+)\];', s):
        have = room(s, m[2])
        for v in re.finditer(r'\n  +%s (\w+)(?:\(\w+\))?;' % m[1], s):
            step = re.compile(r'for \([^;{}]*: \{([^{}]*)\}\)\s*\n?\s*%s\.(?:Read|Write|To|Add)\([^;]*;|\b%s\.(Read|Write|To|Add|Record)\(|\}\s*else(?: if \([^{}]*\))? \{|[{}]' % (v[1], v[1]))
            # the most entries on any way: a block that may not run leaves what stood before it, or what it ends with; if and else, the larger of the two ends
            k = v.end(); n = most = 0; stack = []
            while q := step.search(s, k):
                k = q.end(); t = q[0]
                if t == '{':
                    stack.append([n, 0, False])  # (what stood before it, the most an earlier branch ended with, whether it is an else)
                elif t == '}':
                    if not stack:
                        break
                    before, other, last = stack.pop(); n = max(n, other) if last else max(n, other, before)
                elif t[0] == '}':
                    stack[-1][1] = max(stack[-1][1], n); stack[-1][2] = 'if' not in t[1:]; n = stack[-1][0]
                elif q[1] is not None:
                    n += entries(q[1])
                elif q[2] == 'Record':
                    n = 0
                else:
                    n += 1
                most = max(most, n)
            seen += 1
            if most > have:
                bad.append('%s: %d transitions in one %s, room for %d' % (name, most, m[1], have))
    return seen, bad


def main():
    seen = 0; bad = []
    for f in sorted(os.listdir(FOLDER)):
        if f.endswith('.cpp'):
            n, b = look(f, open(os.path.join(FOLDER, f), encoding='utf-8', errors='replace').read()); seen += n; bad += b
    print('pass_lists_test: %d lists looked at, %d too short%s' % (seen, len(bad), ''.join('\n  ' + b for b in bad)))
    return 1 if bad or seen < 12 else 0


sys.exit(main())
