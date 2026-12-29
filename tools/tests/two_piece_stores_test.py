#!/usr/bin/env python3
"""Port 1291 (idea 2913 and its like): what the Switch compiler makes of the small copy helpers in tools/batch9/*.py.

stvrx as two overlapping stores formed `f = b - o`, a pointer in front of its own array. The text was right, a PC run was right;
GCC may take such a pointer as never below b, so it dropped the store that filled b, and stvrx wrote old stack bytes into guest
memory (the game's memcpy; a crash on the console only). So this test reads the helpers out of the rules' own text, compiles
them with the console's compiler and RUNS the machine code (a64_run.py), at all 16 alignments, against the plain rule.
  - every inline helper there with a local array, a vst1 or a memcpy, and every one that calls such a helper, needs an entry in
    PLAIN below (a new one without it fails, and so does one that the test cannot read out of the file);
  - guest bytes outside the rule's range, and registers a call has to keep (the stack pointer), must stay as they were;
  - no rule text may form `array - n` (any compiler, any PC);
  - controls: a helper with a wrong offset has to be found, and the old form has to be caught by the text check.
Without devkitA64's compiler only the text checks run, with a note.
  python tools/tests/two_piece_stores_test.py [folder of the rules] [-v]
"""
import ast
import glob
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import a64_run  # noqa: E402

args = [a for a in sys.argv[1:] if a != '-v']
VERBOSE = '-v' in sys.argv
BASE = os.path.dirname(os.path.dirname(HERE))
RULES = args[0] if args else os.path.join(BASE, 'tools', 'batch9')
if not args and not os.path.isdir(RULES):                      # run from scratch/b10/handoff_R
    BASE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), 'base')
    RULES = os.path.join(BASE, 'tools', 'batch9')
DEVKIT = os.path.join(os.environ.get('DEVKITPRO_WIN', 'C:/devkitPro'), 'devkitA64', 'bin', 'aarch64-none-elf-')
EXE = '.exe' if os.name == 'nt' else ''
failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)
    return cond


# ---- the helpers in the rules' text
def functions(text):
    """(name, whole text) of every function with a body in a C++ text, and of every #define with one"""
    bare = text                                                # the text with its preprocessor lines blanked out, place for place
    for m in re.finditer(r'^[ \t]*#(?:[^\n]*\\\n)*[^\n]*$', text, re.M):
        d = re.match(r'\s*#\s*define\s+(\w+)', m[0])
        if d:
            yield '#' + d[1], m[0]
        bare = bare[:m.start()] + re.sub(r'[^\n]', ' ', m[0]) + bare[m.end():]
    for m in re.finditer(r'^(?!\s|//|return\b)[^\n;{}=]*?\b(\w+)\((?:[^(){};]|\([^(){};]*\))*\)[\s\w]*\{', bare, re.M):
        i, depth = m.end(), 1
        while i < len(bare) and depth:
            depth += {'{': 1, '}': -1}.get(bare[i], 0)
            i += 1
        yield m[1], text[m.start():i]


def strings(tree):
    """the C++ texts of a rule file: its strings, a list of lines put together, an f-string with X where a value goes in"""
    inner = set()

    def value(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            return n.value
        if isinstance(n, ast.JoinedStr):
            inner.update(map(id, n.values))
            return ''.join(value(v) or 'X' for v in n.values)
        return None
    for n in ast.walk(tree):
        if isinstance(n, (ast.List, ast.Tuple)):
            lines = [value(e) for e in n.elts]
            if len(lines) > 1 and any(v and '{' in v for v in lines):
                inner.update(map(id, n.elts))
                yield '\n'.join(v if v is not None else 'X' for v in lines)
        elif id(n) not in inner and '{' in (value(n) or ''):
            yield value(n)


ARRAY = re.compile(r'\b(?:u?int(?:8|16|32|64)_t|[usf](?:8|16|32|64)|float|double|char)\s+(\w+)\s*\[\s*\w+\s*\]\s*[;={]')


def in_front(body):
    """a pointer formed in front of a local array: `array - n` or `&array[0] - n`"""
    for a in set(ARRAY.findall(body)):
        m = re.search(r'(?<![\w.>])(?:&\s*)?%s(?:\[0\])?\s*-(?![->=])[^;]*' % a, body)
        if m:
            return m[0]
    return None


found, every, looked, ran = {}, {}, 0, set()
for path in sorted(glob.glob(os.path.join(RULES, '*.py'))):
    base = os.path.basename(path)
    with open(path, encoding='utf-8') as f:
        source = f.read()
    here = set()
    for text in strings(ast.parse(source)):
        for name, body in functions(text):
            where = '%s: %s' % (base, name)
            looked += 1
            here.add(name)
            check(in_front(body) is None, '%s forms a pointer in front of its array: %s' % (where, in_front(body)))
            if name[0] == '#' or not re.search(r'\binline\b', body):
                continue
            every.setdefault(name, body)
            if ARRAY.search(body) or re.search(r'\bvst1|memcpy', body):
                if name in found:
                    check(found[name][1] == body, '%s stands there twice and differs' % where)
                found[name] = (where, body)
    # every helper that stands in the file has to have been read above, however the file writes its text down
    for name in set(re.findall(r'\binline\b[^\n(){;#"\']*?\b([A-Za-z]\w*)\([^\n]*\{', re.sub(r're\.compile\([^\n]*', '', source))):      # (a pattern that looks for a function is none)
        check(name in here or '#' in name, '%s: this test cannot read the helper %s out of the file' % (base, name))
grown = True
while grown:                                                   # and what only hands its bytes on to one of them
    grown = [n for n in every if n not in found and any(re.search(r'\b%s\b' % f, every[n]) for f in found)]
    found.update((n, ('a caller of these: ' + n, every[n])) for n in grown)
check(bool(found), 'no helper found in ' + RULES)

# ---- the plain rules. mem: the 16 (or n) bytes the helper is given; o: ea & 15. What the helper has to have written: {offset from
#      the 16-byte block that holds ea: byte}. A PPC vector register holds its guest bytes in reverse order (u8[15] is the first).
PLAIN = {
    'RexStvlxTwo': ('void {n}_t(uint8_t* p, uint32_t ea, const uint8_t* v) { {n}(p, ea, v); }',
                    lambda v, o: {o + i: v[15 - i] for i in range(16 - o)}),
    'RexStvrxTwo': ('void {n}_t(uint8_t* p, uint32_t ea, const uint8_t* v) { {n}(p, ea, v); }',
                    lambda v, o: {i: v[15 - (16 - o + i)] for i in range(o)}),
    'RexStoreLeftV': ('void {n}_t(uint8_t* p, uint32_t ea, const uint8_t* v) { {n}(p, ea, v); }',
                      lambda v, o: {o + i: v[15 - i] for i in range(16 - o)}),
    'RexStoreRightV': ('void {n}_t(uint8_t* p, uint32_t ea, const uint8_t* v) { {n}(p - (ea & 15), ea, v); }',
                       lambda v, o: {i: v[15 - (16 - o + i)] for i in range(o)}),
    'RexPcLanesToBe': ('void {n}_t(uint8_t* p, uint32_t, const uint8_t* v) { float32x4_t x; __builtin_memcpy(&x, v, 16); {n}<float32x4_t>(p, x); }',
                       lambda v, o: {o + i: v[i ^ 3] for i in range(16)}),
    'RexPcLanesBe': ('void {n}_t(uint8_t* p, uint32_t, const uint8_t* v) { const float32x4_t x = {n}<float32x4_t>(v); __builtin_memcpy(p, &x, 16); }',
                     lambda v, o: {o + i: v[i ^ 3] for i in range(16)}),
    'LoadFw': ('void {n}_t(uint8_t* p, uint32_t, const uint8_t* v) { const float f = {n}(v); __builtin_memcpy(p, &f, 4); }',
               lambda v, o: {o + i: v[3 - i] for i in range(4)}),
    # (a word of a vector as guest memory has it: every lane, in the machine's order)
    'rex_raw_w_': ('void {n}_t(uint8_t* p, uint32_t, const uint8_t* v) { uint8x16_t x; __builtin_memcpy(&x, v, 16); const uint32_t r[4] = {uint32_t({n}<0>(x)), uint32_t({n}<1>(x)), uint32_t({n}<2>(x)), uint32_t({n}<3>(x))}; '
                   '__builtin_memcpy(p, r, 16); }',
                   lambda v, o: {o + i: v[i ^ 3] for i in range(16)}),
    'rex_raw_d_': ('void {n}_t(uint8_t* p, uint32_t, const uint8_t* v) { uint8x16_t x; __builtin_memcpy(&x, v, 16); const uint64_t r[2] = {uint64_t({n}<0>(x)), uint64_t({n}<1>(x))}; '
                   '__builtin_memcpy(p, r, 16); }',
                   lambda v, o: {o + i: v[i ^ 7] for i in range(16)}),
    'rex_raw_h_': ('void {n}_t(uint8_t* p, uint32_t, const uint8_t* v) { uint8x16_t x; __builtin_memcpy(&x, v, 16); const uint16_t r[8] = {uint16_t({n}<0>(x)), uint16_t({n}<1>(x)), uint16_t({n}<2>(x)), uint16_t({n}<3>(x)), uint16_t({n}<4>(x)), uint16_t({n}<5>(x)), uint16_t({n}<6>(x)), uint16_t({n}<7>(x))}; '
                   '__builtin_memcpy(p, r, 16); }',
                   lambda v, o: {o + i: v[i ^ 1] for i in range(16)}),
    'rex_raw_b_': ('void {n}_t(uint8_t* p, uint32_t, const uint8_t* v) { uint8x16_t x; __builtin_memcpy(&x, v, 16); const uint8_t r[16] = {uint8_t({n}<0>(x)), uint8_t({n}<1>(x)), uint8_t({n}<2>(x)), uint8_t({n}<3>(x)), uint8_t({n}<4>(x)), uint8_t({n}<5>(x)), uint8_t({n}<6>(x)), uint8_t({n}<7>(x)), uint8_t({n}<8>(x)), uint8_t({n}<9>(x)), uint8_t({n}<10>(x)), uint8_t({n}<11>(x)), uint8_t({n}<12>(x)), uint8_t({n}<13>(x)), uint8_t({n}<14>(x)), uint8_t({n}<15>(x))}; '
                   '__builtin_memcpy(p, r, 16); }',
                   lambda v, o: {o + i: v[i] for i in range(16)}),
}
PART = {'RexPieceLoad', 'RexPieceStore', 'RexStoreBytesV'}     # run inside the ones above
for name, (where, _) in found.items():
    check(name in PLAIN or name in PART, '%s copies bytes and has no plain rule in this test: give it one (PLAIN)' % where)
for name in PLAIN:
    if name not in found:
        print('note: %s is not in the rules any more' % name)

# ---- controls
OLD = re.sub(r'\(b \+ \((\d+) - o\)\)', r'(f + \1)', found['RexStvrxTwo'][1]).replace('uint8_t* const k', 'const uint8_t* const f = b - o; uint8_t* const k', 1) \
    if 'RexStvrxTwo' in found else ''
if OLD:
    check(in_front(OLD) is not None, 'control: the old form (b - o) is not caught by the text check')
check(in_front('{ uint8_t b[16]; g(b + 16 - n, b[3] - n, a.b - n); --b[0]; }') is None, 'control: the text check calls right forms wrong')

HEAD = '''#include <arm_neon.h>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstring>
using u8 = uint8_t; using u16 = uint16_t; using u32 = uint32_t; using u64 = uint64_t;
'''


def with_parts(helpers):
    """the texts of the helpers behind those of all the helpers they call"""
    order = []

    def visit(name, body):
        for n in every:
            if n != name and n not in helpers and n not in order and re.search(r'\b%s\b' % n, body):
                visit(n, every[n])
                order.append(n)
    for n, body in helpers.items():
        visit(n, body)
    return [every[n] for n in dict.fromkeys(order)]


def build(tmp, opt, std, helpers, tag):
    """the helpers' drivers, compiled and linked at a fixed place"""
    src, obj, elf = (os.path.join(tmp, tag + e) for e in ('.cpp', '.o', '.elf'))
    text = HEAD + '\n'.join(with_parts(helpers)) + '\n'
    text += ''.join('%s\nextern "C" %s\n' % (body, PLAIN[n][0].replace('{n}', n)) for n, body in helpers.items())
    with open(src, 'w', encoding='utf-8') as f:
        f.write(text)
    flags = [opt, std, '-march=armv8-a+crc+crypto', '-mtune=cortex-a57', '-fno-strict-aliasing', '-ffp-contract=off', '-fno-exceptions', '-w']
    r = subprocess.run([DEVKIT + 'g++' + EXE, *flags, '-c', src, '-o', obj], capture_output=True, text=True)
    if not check(r.returncode == 0, 'the helpers do not compile (%s): %s' % (opt, r.stderr[:800])):
        return None
    r = subprocess.run([DEVKIT + 'ld' + EXE, '-Ttext=0x10000000', '-e', '0', obj, '-o', elf], capture_output=True, text=True)
    if not check(r.returncode == 0, 'the helpers do not link: ' + r.stderr[:800]):
        return None
    return a64_run.Image(elf, DEVKIT + 'objdump' + EXE)


BLOCK, VALUE, STACK = 0x40000000, 0x50000000, 0x60000000


def wrong(img, name, rounds=12):
    """how many runs are not what the plain rule says, the number of runs, one example"""
    rng, bad, runs, example = random.Random(2913), 0, 0, None
    for o in range(16):
        for _ in range(rounds):
            v = bytes(rng.randrange(256) for _ in range(16))
            mem = {BLOCK - 32 + i: rng.randrange(256) for i in range(96)}
            mem.update({VALUE + i: v[i] for i in range(16)})
            mem.update({STACK - 512 + i: rng.randrange(256) for i in range(512)})   # what earlier calls left there
            want = dict(mem)
            want.update({BLOCK + k: b for k, b in PLAIN[name][1](v, o).items()})
            img.run(name + '_t', mem, {0: BLOCK + o, 1: BLOCK + o, 2: VALUE}, STACK)
            off = [a - BLOCK for a in want if a < STACK - 512 and mem[a] != want[a]]
            runs += 1
            if off:
                bad += 1
                example = example or 'ea & 15 = %d: wrong bytes at %s of the block' % (o, off)
    return bad, runs, example


if not shutil.which(DEVKIT + 'g++' + EXE):
    print('note: no %sg++, the machine code was not looked at' % DEVKIT)
else:
    cm = os.path.join(BASE, 'app', 'CMakeLists.txt')
    m = re.search(r'set\(CMAKE_CXX_STANDARD (\d+)\)', open(cm, encoding='utf-8').read()) if os.path.exists(cm) else None
    std = '-std=gnu++' + (m[1] if m else '23')
    todo = {n: found[n][1] for n in PLAIN if n in found}
    with tempfile.TemporaryDirectory() as tmp:
        for opt in ('-O3', '-O2'):                             # a release's level, and RENUT_HOT_OPT's
            img = build(tmp, opt, std, todo, 'now' + opt[-1])
            for name in todo if img else ():
                try:
                    bad, runs, example = wrong(img, name)
                except a64_run.Unknown as e:
                    check(False, '%s at %s: the interpreter (a64_run.py) stops: %s' % (name, opt, e))
                    continue
                ran.add(name)
                check(not bad, '%s at %s: %d of %d runs wrong; %s' % (name, opt, bad, runs, example))
                if VERBOSE:
                    print('%s %s: %d runs, %d wrong' % (name, opt, runs, bad))
        if 'RexStvrxTwo' in todo:
            body = todo['RexStvrxTwo']
            img = build(tmp, '-O3', std, {'RexStvrxTwo': body.replace('b + (16 - o)', 'b + (15 - o)', 1)}, 'control')
            check(img and wrong(img, 'RexStvrxTwo')[0], 'control: a stvrx that reads one byte too low is not found')
            img = build(tmp, '-O3', std, {'RexStvrxTwo': OLD}, 'old') if VERBOSE and in_front(body) is None else None
            if img:                                            # told, not asked for: another compiler may leave the store in
                print('control: the old form (b - o): %d of %d runs wrong' % wrong(img, 'RexStvrxTwo')[:2])

if VERBOSE:
    print('helpers found:', ', '.join(w for w, _ in found.values()), '| texts looked at:', looked)
print('two_piece_stores_test:', 'FAILED (%d)' % failures if failures else 'ok (%d helpers, the machine code of %d run)' % (len(found), len(ran)))
sys.exit(1 if failures else 0)
