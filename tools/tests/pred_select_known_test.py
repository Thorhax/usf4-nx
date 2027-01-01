#!/usr/bin/env python3
"""banjo_pred_select.h (XenosRecomp) on random programs: predicated blocks as selects, and port 1142's known predicate. Every
program is run as written, flattened without the known predicate and with it, as C++ on random inputs: the registers, p0 and the
order and arguments of its fetches must agree (a fetch stands for anything that keeps its branch). No game data, no DXC."""
import os
import random
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xenos_recomp_build as xr  # noqa: E402

PROGRAMS, INPUTS = 240, 48

FLATTEN = r"""
#include <cstdio>
#include <iterator>
#include <iostream>
#include "banjo_pred_select.h"
int main() {
    std::string all(std::istreambuf_iterator<char>(std::cin), {});
    size_t at = 0, end, blocks = 0;
    while ((end = all.find('\x01', at)) != std::string::npos) {
        std::string one = all.substr(at, end - at);
        at = end + 1;
        blocks += banjo_pred_select::Flatten(one);
        std::fwrite(one.data(), 1, one.size(), stdout);
        std::putchar('\x01');
    }
    std::fprintf(stderr, "%zu %zu\n", blocks, banjo_pred_select::g_known.load());
}
"""

RUN = r"""
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
struct float4 { float x, y, z, w; };
struct Regs { float4 r[6]; float ps; bool p0; };
static uint64_t g_trace;
static float tfetch(float v) { uint32_t b; std::memcpy(&b, &v, 4); g_trace = (g_trace ^ b) * 1099511628211ull; return float(int(b % 9u) - 4) * 0.5f; }
template <class T> static T select(bool c, T a, T b) { return c ? a : b; }
static bool and(bool a, bool b) { return a && b; }
#define r0 s.r[0]
#define r1 s.r[1]
#define r2 s.r[2]
#define r3 s.r[3]
#define r4 s.r[4]
#define ps s.ps
#define p0 s.p0
"""


class Program:
    def __init__(self, seed):
        self.rng, self.lines, self.loops = random.Random(seed), [], 0
        self.block(1, 0, self.rng.randint(4, 9), False)

    def reg(self):
        return f'r{self.rng.randint(0, 4)}.{self.rng.choice("xyzw")}'

    def add(self, depth, text):
        self.lines.append('\t' * depth + text)

    def block(self, depth, nest, count, loop):
        for _ in range(count):
            k = self.rng.random()
            if k < 0.30:
                self.add(depth, f'{self.reg()} = {self.reg()} * 0.5 + {self.reg()};')
            elif k < 0.36:
                self.add(depth, f'ps = {self.reg()} - ps;')
            elif k < 0.44:
                self.add(depth, self.rng.choice((f'p0 = {self.reg()} > 0.25;', f'p0 = {self.reg()} == 0.0 && {self.reg()} >= ps;')))
            elif k < 0.55:
                self.add(depth, f'{self.reg()} = tfetch({self.reg()});')
            elif k < 0.59 and loop:
                self.add(depth, f'if ({self.rng.choice(("", "!"))}p0) break;')
            elif nest < 4:
                if k < 0.90:
                    self.add(depth, self.rng.choice(('if (p0)', 'if (!p0)')))
                    self.body(depth, nest, loop)
                    if self.rng.random() < 0.2:
                        self.add(depth, 'else')
                        self.body(depth, nest, loop)
                elif k < 0.94:
                    self.body(depth, nest, loop)
                elif k < 0.97:
                    self.add(depth, 'for (int aL = 0; aL < 3; aL++)')
                    self.body(depth, nest, True)
                else:
                    self.loops += 1
                    n = self.loops
                    self.add(depth, f'int n{n} = 0;')
                    self.add(depth, 'do')
                    self.add(depth, '{')
                    self.block(depth + 1, nest + 1, self.rng.randint(1, 4), True)
                    self.add(depth, f'}} while ({self.rng.choice(("", "!"))}p0 && ++n{n} < 4);')

    def body(self, depth, nest, loop):
        self.add(depth, '{')
        self.block(depth + 1, nest + 1, self.rng.randint(1, 5), loop)
        self.add(depth, '}')

    def text(self):
        return '\nvoid main()\n{\n' + '\n'.join(self.lines) + '\n'


def main():
    if not xr.available():
        print('pred_select_known_test: skipped (no host clang++)')
        return 0
    programs = [Program(s).text() for s in range(PROGRAMS)]
    errors = []
    with tempfile.TemporaryDirectory() as folder:
        env = {k: v for k, v in os.environ.items() if not k.startswith(('RENUT_', 'BANJO_'))}
        if xr.CLANG:
            env['PATH'] = xr.CLANG + os.pathsep + env.get('PATH', '')

        def compile_(name, text, *flags):
            path = os.path.join(folder, name + '.cpp')
            open(path, 'w', encoding='utf-8', newline='\n').write(text)
            exe = os.path.join(folder, name + '.exe')
            subprocess.run([xr.CXX, '-std=c++20', '-w', '-static', '-I', os.path.join(xr.RECOMP, 'XenosRecomp'), *flags, path, '-o', exe],
                           check=True, env=env)
            return exe

        flatten = compile_('flatten', FLATTEN, '-O1')

        def flattened(**extra):
            r = subprocess.run([flatten], input='\x01'.join(programs + ['']).encode(), capture_output=True, check=True,
                               env=dict(env, **extra))
            return r.stdout.decode().replace('\r\n', '\n').split('\x01')[:-1], [int(v) for v in r.stderr.split()]

        off, (off_blocks, off_known) = flattened(RENUT_RECOMP_PRED_KNOWN='0')
        on, (on_blocks, on_known) = flattened()
        if off_known != 0:
            errors.append('blocks with a known predicate although it is off')
        if on_known < PROGRAMS // 4:
            errors.append(f'only {on_known} blocks with a known predicate: the programs test nothing')
        # a tree that is not the text's: left as without the known predicate
        broken = '\nvoid main()\n{\n\tif (p0)\n\t{\n\t\tr0.x = tfetch(r1.x); }\n\tif (p0)\n\t{\n\t\tr1.x = r2.x;\n\t}\n'
        programs_kept, programs[:] = programs[:], [broken]
        if flattened()[0] != flattened(RENUT_RECOMP_PRED_KNOWN='0')[0]:
            errors.append('a text with a brace at a line\'s end was not left alone')
        programs[:] = programs_kept
        code = [RUN]
        for i, variants in enumerate(zip(programs, off, on)):
            for v, text in enumerate(variants):
                code.append(text.replace('void main()', f'static void f{i}_{v}(Regs& s)') + '}\n')
        code.append('typedef void (*Fn)(Regs&);\nstatic const Fn kAll[][3] = {' + ', '.join(f'{{f{i}_0, f{i}_1, f{i}_2}}' for i in range(len(programs))) + '};\n')
        code.append(r"""
#undef ps
#undef p0
int main() {
    std::mt19937 rng(7);
    int bad = 0;
    for (size_t i = 0; i < std::size(kAll); i++)
        for (int k = 0; k < """ + str(INPUTS) + r"""; k++) {
            Regs in{};
            for (auto& r : in.r)
                r = {float(int(rng() % 9) - 4) * 0.25f, float(int(rng() % 9) - 4) * 0.25f, float(int(rng() % 9) - 4) * 0.25f, float(int(rng() % 9) - 4) * 0.25f};
            in.ps = float(int(rng() % 5) - 2) * 0.5f;
            in.p0 = rng() & 1;
            Regs out[3];
            uint64_t trace[3];
            for (int v = 0; v < 3; v++) {
                std::memset(&out[v], 0, sizeof(Regs));
                out[v] = in;
                g_trace = 14695981039346656037ull;
                kAll[i][v](out[v]);
                trace[v] = g_trace;
            }
            for (int v = 1; v < 3; v++)
                if (std::memcmp(out[0].r, out[v].r, sizeof(in.r)) || out[0].ps != out[v].ps || out[0].p0 != out[v].p0 || trace[0] != trace[v]) {
                    if (bad++ < 5)
                        std::printf("program %zu, form %d differs\n", i, v);
                }
        }
    std::printf("bad %d\n", bad);
}
""")
        out = subprocess.run([compile_('run', ''.join(code), '-O0', '-fno-operator-names')], capture_output=True, text=True, check=True, env=env).stdout
        if out.split('\n')[-2].strip() != 'bad 0':
            errors.append(out[:600])
    for e in errors:
        print('FAILED:', e)
    print('pred_select_known_test:', 'ok' if not errors else f'{len(errors)} failures',
          f'({off_blocks} -> {on_blocks} blocks as selects, {on_known} with a known predicate)')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
