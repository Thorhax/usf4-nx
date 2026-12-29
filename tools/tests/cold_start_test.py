#!/usr/bin/env python3
"""Port 1562 (memory round 3, 2026-12-27): the render thread's lines asked for in one burst after a long wait.

1. backend/cold_start_rule.h, compiled for this PC: every line of a span once, in order, none outside it, at most kMostLines; nothing for an empty,
   a backward or a missing span; the stack's part ends above the loop's frame; when a wait counts as long.
2. tools/hot_data_ld.py --code with libnx's own linker script and the Switch's compiler: a small program whose functions of the lists (one with a
   changed argument list, one a [[gnu::hot]] one, one with a clone's name) lie between their thread's block's two names (port 1564: a block a
   thread, a function of both in the first) and the others outside, the groups' names around their variables; the same program without the block links, and every one of the names is 0 there; a script that is not libnx's
   is left as it is.
3. tools/hot_code.py's patterns: a function's name without its arguments.
   And its two blocks from a list with a function of both threads. backend/cold_start.cpp names the same blocks the tool makes.
4. The draws' own state (render/draw.cpp ForDrawOwnData): the five variables it names, and no more pieces than there is room for.

    python tools/tests/cold_start_test.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, '..')
SRC = os.path.join(HERE, '..', '..', 'app', 'src')
sys.path.insert(0, TOOLS)
import hot_code  # noqa: E402
import hot_data  # noqa: E402

DKP = os.environ.get('DEVKITPRO', 'C:/devkitPro')
if not os.path.isdir(DKP + '/libnx'):
    DKP = 'C:/devkitPro'
BIN = DKP + '/devkitA64/bin/aarch64-none-elf-'

RULE = r'''
#include "renut_engine/gpu/backend/cold_start_rule.h"
#include <cstdio>
#include <vector>
using namespace renut::gpu::cold_start;
static int bad = 0;
static void want(bool good, const char *what) { if (!good) { ++bad; std::printf("WRONG %s\n", what); } }
static std::vector<uintptr_t> asked(const Span &s, size_t *n = nullptr) {
  std::vector<uintptr_t> v;
  const size_t k = AskSpan(s, [&](uintptr_t p) { v.push_back(p); });
  if (n) *n = k;
  want(k == v.size(), "the number returned is the number asked for");
  return v;
}
int main() {
  for (uintptr_t begin = 0x1000; begin < 0x1000 + 130; ++begin)
    for (uintptr_t size = 1; size < 400; size += 1 + size / 9) {
      const auto v = asked({begin, begin + size});
      std::vector<uintptr_t> need;
      for (uintptr_t p = begin; p < begin + size; ++p)
        if (need.empty() || need.back() != (p & ~uintptr_t(63))) need.push_back(p & ~uintptr_t(63));
      want(v == need, "each line of the span once, in order");
    }
  want(asked({0, 0}).empty() && asked({0, 640}).empty(), "a missing span asks for nothing");
  want(asked({640, 640}).empty() && asked({704, 640}).empty(), "an empty or backward span asks for nothing");
  const auto far = asked({0x100000, 0x100000 + 64 * (kMostLines + 900)});
  want(far.size() == kMostLines && far.front() == 0x100000, "a span that is too large is cut");
  const Span st = StackSpan(0x7fff1230, 6144);
  const auto sv = asked(st);
  want(sv.front() <= 0x7fff1230 - 6144 && sv.back() >= (0x7fff1230 & ~63u) && sv.size() <= 6144 / 64 + 3, "the stack from its depth to the loop's frame");
  want(asked(StackSpan(4096, 6144)).empty(), "no stack below address 0");
  want(!WasLong(999999, 1000) && WasLong(1000000, 1000) && !WasLong(int64_t(1) << 60, 0) && !WasLong(-5, 1000) && !WasLong(5, -1), "when a wait is long");
  std::puts(bad ? "rule: WRONG" : "rule: ok");
  return bad != 0;
}
'''

PROGRAM = r'''
#define U __attribute__((used, noinline))
__attribute__((used)) volatile int g_read = 5, g_mine = 6, g_other = 7;
namespace renut { namespace { U int Draw(int a, long b) { return a + (int)b + g_read; } U int Rare(int a) { return a * 3 + g_other; } } }
__asm__(".section .crt0,\"ax\",%progbits\n.word 0,0,0,0\n.text");  // (address 0, as the real start code)
extern "C" {
#define W extern const char __attribute__((weak, visibility("hidden")))
W __rex_code_renut_render_start[]; W __rex_code_renut_render_end[]; W __rex_code_renut_stage_start[]; W __rex_code_renut_stage_end[]; W __rex_hot_read_start[]; W __rex_hot_read_end[]; W __rex_hot_renut_render_start[];
W __rex_hot_renut_render_end[];
U int plain(int a) { return a ^ g_mine; }
U int cloned(int a) __asm__("cloned.isra.0"); int cloned(int a) { return a - g_mine; }
__attribute__((hot)) U int busy(int a) { return a * g_mine; }
U int notlisted(int a) { return a / 7; }
__attribute__((used)) const char *volatile g_names[8];
U void _start() {
  g_names[0] = __rex_code_renut_render_start; g_names[1] = __rex_code_renut_render_end; g_names[6] = __rex_code_renut_stage_start; g_names[7] = __rex_code_renut_stage_end; g_names[2] = __rex_hot_read_start; g_names[3] = __rex_hot_read_end;
  g_names[4] = __rex_hot_renut_render_start; g_names[5] = __rex_hot_renut_render_end;
  for (int i = 0;; ++i) { renut::Draw(i, i); renut::Rare(i); plain(i); cloned(i); busy(i); notlisted(i); }
}
}
'''


def run(*a, ok=True):
    p = subprocess.run([str(x) for x in a], capture_output=True, text=True, errors='replace')
    if ok and p.returncode:
        sys.exit('cold_start_test: %s\n%s%s' % (' '.join(map(str, a))[:300], p.stdout, p.stderr))
    return p


def main():
    bad = []

    def want(what, good):
        print('%s %s' % ('ok   ' if good else 'WRONG', what))
        if not good:
            bad.append(what)

    with tempfile.TemporaryDirectory() as t:
        d = t.replace('\\', '/') + '/'
        cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or DKP + '/msys2/clang64/bin/clang++.exe'
        open(d + 'rule.cpp', 'w').write(RULE)
        os.environ['PATH'] = os.path.dirname(cxx) + os.pathsep + os.environ['PATH']  # (its runtime's libraries)
        run(cxx, '-std=c++20', '-O1', '-Wall', '-I', SRC, d + 'rule.cpp', '-o', d + 'rule.exe')
        p = run(d + 'rule.exe', ok=False)
        want('the choice of the lines: ' + p.stdout.strip().split('\n')[-1], p.returncode == 0)
        libnx = open(DKP + '/libnx/switch.ld', encoding='utf-8').read()
        open(d + 'data.txt', 'w').write('[read]\n.data.g_read 4 9\n[renut render]\n.data.g_mine 4 5\n[renut stage]\n')
        open(d + 'code.txt', 'w').write('# a word\n[renut render]\nbusy 8 9\n_ZN5renut12_GLOBAL__N_1L4DrawE* 24 8\n_ZN5renut12_GLOBAL__N_14DrawE* 24 8\nplain 8 3\ngone 8 1\n[renut stage]\nplain 8 3\ncloned 8 2\n')
        p = run(sys.executable, TOOLS + '/hot_data_ld.py', '--ld', DKP + '/libnx/switch.ld', '--list', d + 'data.txt', '--code', d + 'code.txt',
                '--out', d + 'with.ld', '--no-fini-array')
        want('the tool says what it did: ' + p.stdout.strip(), '5 + 2 functions of the frame together' in p.stdout)
        run(sys.executable, TOOLS + '/hot_data_ld.py', '--ld', DKP + '/libnx/switch.ld', '--list', d + 'data.txt', '--out', d + 'without.ld')
        want('without --code .text is as it was', open(d + 'without.ld', encoding='utf-8').read().split('.init :')[0] == libnx.split('.init :')[0])
        open(d + 'a.cpp', 'w').write(PROGRAM)
        run(BIN + 'g++', '-O2', '-fPIE', '-ffunction-sections', '-fdata-sections', '-c', d + 'a.cpp', '-o', d + 'a.o')
        at = {}
        for form, script in (('with', d + 'with.ld'), ('none', DKP + '/libnx/switch.ld')):
            run(BIN + 'g++', '-nostdlib', '-pie', '-T', script, d + 'a.o', '-o', d + form + '.elf', '-Wl,--no-warn-rwx-segments')
            at[form] = {n: int(a, 16) for a, _, n in re.findall(r'^([0-9a-f]+) (\w) (\S+)$', run(BIN + 'nm', d + form + '.elf').stdout, re.M)}
        w = at['with']
        lo, hi = w.get('__rex_code_renut_render_start', 0), w.get('__rex_code_renut_render_end', 0)
        lo2, hi2 = w.get('__rex_code_renut_stage_start', 0), w.get('__rex_code_renut_stage_end', 0)
        find = lambda word: next(a for n, a in w.items() if n == word or word in n and '__rex' not in n)
        want('the blocks begin and end on a line', lo and hi > lo and hi2 > lo2 >= hi and not any(x % 64 for x in (lo, hi, lo2, hi2)))
        want("the first list is in its block, a function of both with it", all(lo <= find(x) < hi for x in ('4DrawE', 'plain', 'busy')))
        want("the second's own function is in the second", lo2 <= find('cloned') < hi2)
        want('the others are in neither', not any(lo <= find(x) < hi2 for x in ('4RareE', 'notlisted', '_start')))
        want("each group's names stand around its variables",
             w['__rex_hot_read_start'] <= w['g_read'] < w['__rex_hot_read_end'] <= w['__rex_hot_renut_render_start'] <= w['g_mine'] <
             w['__rex_hot_renut_render_end'] and not w['__rex_hot_read_start'] <= w['g_other'] < w['__rex_hot_renut_render_end'])
        want('a build without the blocks links', at['none'].get('_start') is not None and '__rex_code_renut_render_end' not in at['none'])
        got = run(BIN + 'objdump', '-s', '-j', '.got', d + 'none.elf', ok=False).stdout
        words = [x for l in got.split('\n') if re.match(r'^ [0-9a-f]+ ', l) for x in l[1:].split('  ')[0].split()[1:]]
        rel = run(BIN + 'readelf', '-rW', d + 'none.elf').stdout
        want('and every name is 0 there (no value in the table, no relocation for it)', '__rex' not in rel and
             all(int(x, 16) == 0 or int.from_bytes(bytes.fromhex(x), 'little') >= 64 for x in words))
        open(d + 'other.ld', 'w').write(libnx.replace('*(.text.unlikely .text.*_unlikely .text.unlikely.*)', '*(.text.unlikely)'))
        p = run(sys.executable, TOOLS + '/hot_data_ld.py', '--ld', d + 'other.ld', '--list', d + 'data.txt', '--code', d + 'code.txt', '--out', d + 'o.ld')
        want("another layout's .text is left as it is", 'stays where it is' in p.stdout and '__rex_code' not in open(d + 'o.ld').read())
    draw = open(os.path.join(SRC, 'renut_engine', 'gpu', 'render', 'draw.cpp'), encoding='utf-8').read()
    cold = open(os.path.join(SRC, 'renut_engine', 'gpu', 'backend', 'cold_start.cpp'), encoding='utf-8').read()
    own = re.search(r'void ForDrawOwnData\(.*?\n}\n', draw, re.S).group(0)
    pieces = len(re.findall(r'\n  add\(', own)) + len(re.search(r'\{(&g_bound\.[^}]*)\}', own).group(1).split(','))
    want("the draws' own state: %d pieces, room for all" % pieces, 5 < pieces <= int(re.search(r'kOwn = (\d+)', cold).group(1)))
    want('and all five variables', all(x in own for x in ('&g_fast_single, sizeof(g_fast_single)', '&g_bound, 512', '&g_draw_sc', 'g_range_proofs', 'blend_constant_set')))
    for name, pat in (('_ZN5renut3gpu12_GLOBAL__N_1L9PartCleanEPKhjm.part.0', '_ZN5renut3gpu12_GLOBAL__N_1L9PartCleanE*'),
                      ('hot._ZN5renut3gpu12_GLOBAL__N_1L14RunCaptureItemEPv', '_ZN5renut3gpu12_GLOBAL__N_1L14RunCaptureItemE*'),
                      ('_ZNK5plume3Foo3getEv', '_ZNK5plume3Foo3getE*'), ('mutexLock', 'mutexLock'), ('_Znwm', '_Znwm'),
                      ('_ZN1a3FooIiE3barEv', '_ZN1a3FooIiE3barEv'), ('_ZZN1a3barEvE1x', '_ZZN1a3barEvE1x')):
        want('%s -> %s' % (name, pat), hot_code.pattern(name) == pat)
    here = os.path.join(HERE, '..', '..', 'app', 'config', 'frame_code.txt')
    lists, q = {}, None
    for l in open(here, encoding='utf-8'):
        if l.startswith('['):
            q = lists.setdefault(l.strip().strip('[]'), [])
        elif l.strip() and not l.startswith('#'):
            q.append(l.split())
    for thread, rows in lists.items():
        lines = sum((int(r[1]) + 63) // 64 for r in rows)
        want('app/config/frame_code.txt [%s]: %d functions, %d lines, under the limit of 4096' % (thread, len(rows), lines), (20 < len(rows) or thread.startswith('pass ')) and lines < 4096)
    import hot_data_ld
    # (a block nobody asks for in a burst may stand in the list too, for its place alone: the drawing thread's, port 1587)
    asked = set(re.findall(r'\b(__rex_code_\w+?)_start\[\]', cold))
    want("backend/cold_start.cpp asks for blocks the tool makes: %s" % ', '.join(sorted(asked)), len(asked) >= 2 and asked <=
         {hot_data_ld.symbol(x, '__rex_code_') for x in lists})
    # Port 1889: the passes' blocks stand together in front, the first where the distances are counted from; each function is one of the program's; a
    # list made anew keeps them.
    passes = [x for x in lists if x.startswith('pass ')]
    want('the passes\' blocks (%s) stand first, each is asked for' % ', '.join(passes), passes == list(lists)[:len(passes)] and passes[:1] == ['pass clear'] and
         {hot_data_ld.symbol(x, '__rex_code_') for x in passes} == {x for x in asked if '_pass_' in x} and len(passes) == cold.count('{__rex_code_pass_'))
    order = re.findall(r'\{__rex_code_pass_(\w+)_start, __rex_code_pass_(\w+)_end\}', cold)
    rule = open(os.path.join(SRC, 'renut_engine/gpu/backend/cold_start_rule.h'), encoding='utf-8').read()
    kinds = re.search(r'enum class Pass : uint8_t \{ (.*?), kCount \}', rule).group(1).split(', ')
    want('in the order of their numbers', [a for a, b in order] == [k[1:].lower() for k in kinds] and all(a == b for a, b in order))
    text = ''.join(open(os.path.join(SRC, 'renut_engine/gpu', f), encoding='utf-8').read() for f in (
        'render/draw.cpp', 'render/surfaces.cpp', 'backend/video.cpp', 'backend/render_thread.cpp', 'banjo_renut_checks.cpp', 'banjo_renut_record.cpp',
        'render/upload_ring.cpp', 'render/upload_ring.h', 'd3d/hooks/draw.cpp', 'render/textures.cpp'))
    gone = []
    for x in passes:
        for r in lists[x]:
            name, at = '', re.match(r'_ZN(12_GLOBAL__N_1)?', r[0]).end()
            while q := re.match(r'L?(\d+)', r[0][at:]):  # (length and name, the last one the function's)
                at += q.end() + int(q.group(1))
                name = r[0][at - int(q.group(1)):at]
            if not name or not re.search(r'\b%s\(' % name, text):
                gone.append(r[0])
    want('every one of their functions is in the source%s' % (': not ' + ', '.join(gone) if gone else ''), not gone)
    again, kept = hot_code.kept_blocks(here)
    want('a list made anew keeps them', kept == [r[0] for x in passes for r in lists[x]] and len(re.findall(r'(?m)^\[pass ', again)) == len(passes) and
         again.startswith('# Port 1889') and again in open(here, encoding='utf-8').read())
    want('no function in two lists', len({r[0] for v in lists.values() for r in v}) == sum(map(len, lists.values())) and not
         [r[0] for x, v in lists.items() if x not in passes for r in v if any(r[0].startswith(k[:-1]) for k in kept)])
    hot = open(os.path.join(HERE, '..', '..', 'app', 'config', 'hot_data.txt'), encoding='utf-8').read()
    want("and for the hot list's groups", set(re.findall(r'\b__rex_hot_(\w+?)_start\[\]', cold)) <=
         {hot_data_ld.symbol(x, '') for x in re.findall(r'(?m)^\[(.*)\]', hot)})
    print('ALL OK' if not bad else '%d WRONG' % len(bad))
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
