#!/usr/bin/env python3
"""tools/codegen_stamp.py (port 762): a fresh tree, the same steps again, other steps, an older tree without a note, and a mixed
one that stays mixed until the code is generated again. And the real post_codegen.py: every step it runs is in the hash.
  python tools/tests/codegen_stamp_test.py"""
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import codegen_stamp as cs  # noqa: E402

bad = []


def check(name, ok, seen=''):
    print('%-78s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


def put(path, text):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


with tempfile.TemporaryDirectory() as d:
    tools, gen = os.path.join(d, 'tools'), os.path.join(d, 'generated')
    os.mkdir(tools)
    os.mkdir(gen)
    put(os.path.join(tools, 'post_codegen.py'), "import os, cfg\nrun(tool('one.py'))\nrun(tool('two.py'), '--gen')\n")
    put(os.path.join(tools, 'one.py'), 'import re\nfrom shared import x\n')
    put(os.path.join(tools, 'two.py'), 'pass\n')
    put(os.path.join(tools, 'shared.py'), 'x = 1\n')
    put(os.path.join(tools, 'cfg.py'), 'y = 1\n')
    put(os.path.join(tools, 'other.py'), 'z = 1\n')
    fresh, done = '#pragma once\n// generated\n', '#pragma once\n// port: the cards (tools/one.py)\n'
    pch = os.path.join(gen, 'game_pch.h')
    put(pch, fresh)
    now = cs.digest(tools)
    check('a fresh tree', cs.state(gen, now) == 'fresh')
    put(pch, done)
    cs.note(gen, now, 'fresh')
    check('the same steps over their own work', cs.state(gen, now) == 'same')
    put(os.path.join(tools, 'other.py'), 'z = 2\n')
    check('a tool post_codegen does not use: no difference', cs.digest(tools) == now)
    for name in ('two.py', 'shared.py', 'cfg.py'):
        keep = open(os.path.join(tools, name)).read()
        put(os.path.join(tools, name), keep + '# changed\n')
        check('changed: %s' % name, cs.digest(tools) != now and cs.state(gen, cs.digest(tools)) == 'other')
        put(os.path.join(tools, name), keep)
    put(os.path.join(tools, 'two.py'), 'pass\r\n')
    check('line endings: no difference', cs.digest(tools) == now)
    put(os.path.join(tools, 'two.py'), 'other\n')
    later = cs.digest(tools)
    cs.note(gen, later, cs.state(gen, later))
    check('run over the other steps\' work: mixed, and it stays so', cs.state(gen, later) == 'other')
    cs.note(gen, later, cs.state(gen, later))
    check('run once more: still mixed', cs.state(gen, later) == 'other')
    put(pch, fresh)
    check('generated again: fresh, the old note does not count', cs.state(gen, later) == 'fresh')
    os.remove(os.path.join(gen, cs.NAME))
    put(pch, done)
    check('a processed tree without a note (before port 762)', cs.state(gen, later) == 'other')
    check('no tree', cs.state(os.path.join(d, 'none'), later) == 'fresh')
    # the header: kept from fresh code, put back under other steps, left alone under the same ones
    put(pch, fresh)
    check('header: kept from fresh code', cs.header(gen, 'fresh') and open(os.path.join(gen, cs.HEADER)).read() == fresh)
    put(pch, done)
    check('header: the same steps again leave it', not cs.header(gen, 'same') and open(pch).read() == done)
    check('header: put back before other steps', cs.header(gen, 'other') and open(pch).read() == fresh)
    put(pch, done)
    put(os.path.join(gen, cs.HEADER), done)
    check('header: one that steps have been over is not put back', not cs.header(gen, 'other') and open(pch).read() == done)
    put(os.path.join(gen, cs.HEADER), 'cut off')
    check('header: nor one that is none', not cs.header(gen, 'other') and open(pch).read() == done)
    os.remove(os.path.join(gen, cs.HEADER))
    check('header: none kept (a tree from before port 762)', not cs.header(gen, 'other') and open(pch).read() == done)

text = open(os.path.join(ROOT, 'tools', 'post_codegen.py'), encoding='utf-8').read()
steps = set(re.findall(r"tool\('(\w+)\.py'\)", text))
check('the real one: %d steps, each in the tools folder' % len(steps), len(steps) > 40 and all(os.path.isfile(os.path.join(ROOT, 'tools', s + '.py')) for s in steps),
      [s for s in steps if not os.path.isfile(os.path.join(ROOT, 'tools', s + '.py'))])
check('the real one: a step changed is seen', cs.STEP.findall(text) and steps <= set(cs.STEP.findall(text)), steps - set(cs.STEP.findall(text)))
print('FAIL: ' + ', '.join(bad) if bad else 'PASS')
sys.exit(bool(bad))
