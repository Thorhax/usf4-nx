#!/usr/bin/env python3
"""Port 798's test (tools/prefetch_ahead.py, RENUT_PREFETCH_AB): the rule block compiled on its own with the Switch's compiler.

1. Without RENUT_PREFETCH_AB a rule makes the same machine code as the macros before port 798 (the statement alone).
2. With it, a rule in no group has no test (no reference to rex_pf_ab_off_); a grouped one has.
3. Run on the PC (the host compiler, plain prefetch): a grouped rule is left out exactly while its group is off.
4. load_groups refuses a rule in two groups and a group out of 1-10.
5. Port 1520, a single rule's group ("+11 <rule>", "-11 <rule>"): in the generated text, and run on the PC: the new rule asks while the
   group is on, the one it took the place of only while it is off, and in a build without RENUT_PREFETCH_AB the new one alone.

  python tools/tests/prefetch_ab_test.py
"""
import os, re, subprocess, sys, tempfile, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import prefetch_ahead as pa

GXX = 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe'
OBJDUMP = 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-objdump.exe'
PRELUDE = '''#include <stdint.h>
#include <stddef.h>
typedef uint32_t u32;
struct PPCContext { uint64_t trail; };
#define REX_RAW_ADDR(x) (base + (u32)(x))
'''
USE = '''
extern "C" void one(const uint8_t* base, u32 p) { REX_PF_LINES(p, 0x82000010u, 64, 128); }
extern "C" void two(const uint8_t* base, u32 p) { REX_PF_LINES(p, 0x82000020u, 64, 128); }
'''
OLD = '#define REX_PF_LINES(p, site, ...) rex_pf_lines_(base, (p), __VA_ARGS__)'
fails = 0


def check(ok, what):
    global fails
    print(('ok    ' if ok else 'FAIL  ') + what)
    fails += not ok


def block():
    d = tempfile.mkdtemp()
    rules, groups = os.path.join(d, 'prefetch_ahead.txt'), os.path.join(d, 'prefetch_ab.txt')
    open(rules, 'w').write('82000010 lines 64 128\n82000020 lines 64 128\n')
    open(groups, 'w').write('3 82000010\n')
    text = pa.block(pa.load_rules(rules), pa.load_groups(groups))
    # the same failures load_groups must refuse
    for bad in ('3 82000010\n4 82000010\n', '11 82000010\n', '0 82000010\n'):
        open(groups, 'w').write(bad)
        try:
            pa.load_groups(groups)
            check(False, 'load_groups refuses %r' % bad)
        except SystemExit:
            check(True, 'load_groups refuses %r' % bad.strip())
    shutil.rmtree(d)
    return text


def compile_obj(src, defs, cxx=GXX, extra=()):
    d = tempfile.mkdtemp()
    c, o = os.path.join(d, 't.cpp'), os.path.join(d, 't.o')
    open(c, 'w').write(src)
    r = subprocess.run([cxx, '-std=gnu++20', '-O2', '-c', c, '-o', o] + ['-D' + x for x in defs] + list(extra),
                       capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-2000:])
        return None, d
    return o, d


def disasm(o, fn):
    out = subprocess.run([OBJDUMP, '-dr', o], capture_output=True, text=True).stdout
    m = re.search(r'<%s>:\n(.*?)(?:\n\n|\Z)' % fn, out, re.S)
    return [re.sub(r'^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+', '', l) for l in m.group(1).splitlines()] if m else []


GUEST = """DEFINE_REX_FUNC(sub_82000000) {
\tPPCRegister r31{};
\t// lwz r11,16(r31)
\tr11.u64 = REX_LOAD_D_U32(r31.u32, 16);
\t// lwz r9,20(r31)
\tr9.u64 = REX_LOAD_D_U32(r31.u32, 20);
}
"""


def run_site(host, native):
    """A native's two macros on the PC: 64 and 128 are asked for; 192 in the place of 64 while group 11 is off, no 128 while 12 is. And its own places: 1024;
    while 13 is off 2048 there and 4096 at another."""
    counted = re.sub(r'(?m)^#define REX_PF_ONE_\((\w+)\) .*$', r'#define REX_PF_ONE_(\1) (g_sum += uint32_t((const uint8_t*)(\1) - base))', native)
    src = PRELUDE + 'static uint32_t g_sum;\n' + counted + """extern "C" { int rex_pf_ab_off_ = 0; }
#include <stdio.h>
int main() {
  static uint8_t base[65536]; int bad = 0;
  for (int off = 0; off <= 17; ++off) {
    rex_pf_ab_off_ = off; g_sum = 0;
    REX_PF_SITE_82000000(0u);
    REX_PF_SITE_82000004(0u);
    REX_PF_NATIVE(0x82000000u, 0, 0u);
    REX_PF_NATIVE(0x82000000u, 1, 0u);
#if defined(RENUT_PREFETCH_AB)
    bad |= g_sum != (off == 11 ? 192u : 64u) + (off == 12 ? 0u : 128u) + (off == 13 ? 6144u : 1024u);
#else
    bad |= g_sum != 1216u;
#endif
  }
  printf("%s\\n", bad ? "WRONG" : "RIGHT"); return bad;
}
"""
    for defs in ([], ['-DRENUT_PREFETCH_AB']):
        d = tempfile.mkdtemp()
        c, x = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(c, 'w').write(src)
        r = subprocess.run([host, '-std=gnu++20', '-O1', '-DRENUT_PREFETCH_AHEAD', c, '-o', x] + defs, capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[-1500:])
        out = subprocess.run([x], capture_output=True, text=True).stdout.strip() if not r.returncode else 'no run'
        check(out == 'RIGHT', "single rules in a native's macro on the PC, %s: %s" % ('the A/B build' if defs else 'any other build', out))
        shutil.rmtree(d, ignore_errors=True)


def singles(host):
    d = tempfile.mkdtemp()
    rules, groups = os.path.join(d, 'prefetch_ahead.txt'), os.path.join(d, 'prefetch_ab.txt')
    open(rules, 'w').write('82000000 lines 64\n82000004 lines 128\n82000000 entry 3 256\n')
    R = pa.load_rules(rules)
    open(groups, 'w').write('+11 82000000 lines 64\n-11 82000004 ahead 512f\n+12 82000000 entry 3 256\n')
    when, placed = pa.single_rules(groups, R)
    done = set()
    L = pa.one(GUEST, placed, done, False, when)
    check(L.count('REX_PF_WHEN(') == 3 and '\tREX_PF_WHEN(11, REX_PF_LINES(r11.u32, 0x82000000u, 64));\n' in L and '\tREX_PF_LINES(r9.u32, 0x82000004u, 128);\n' in L and
          '\tREX_PF_WHEN(-11, REX_PF_AHEAD(r31.u32 + 20, 0x82000004u, REX_PF_FAR + 512));\n' in L and '\tREX_PF_WHEN(12, REX_PF_ENTRY(ctx.r3.u32, 0x82000000u, 3, 256));\n' in L,
          'single rules: the new and the old one each under their group, the third as ever')
    check(pa.one(L, {}, set(), True) == GUEST and pa.one(L, placed, set(), False, when) == L, 'single rules: taken out to the byte, and the same text a second time')
    check(pa.load_groups(groups) == {} and 0x82000004 in R and all(k != 'ahead' for k, _ in R[0x82000004]), 'single rules: no address group, and the old one is no rule of the game')
    # a hand native's macro (REX_PF_SITE_): the same groups; the same asks in another order are another rule
    open(rules, 'a').write('82000000 native 0 1024\n')     # (port 1857: and a native's own place)
    R = pa.load_rules(rules)
    open(groups, 'w').write('+11 82000000 lines 64\n-11 82000000 lines 192\n+12 82000004 lines 128\n+13 82000000 native 0 1024\n-13 82000000 native 0 2048\n-13 82000000 native 1 4096\n')
    when2, placed2 = pa.single_rules(groups, R)
    native = pa.block(placed2, None, when2)
    check('#define REX_PF_SITE_82000000(p) (REX_PF_WHEN(11, REX_PF_LINES((p), 0x82000000u, 64)), REX_PF_WHEN(-11, REX_PF_LINES((p), 0x82000000u, 192)))\n' in native and
          '#define REX_PF_SITE_82000004(p) REX_PF_WHEN(12, REX_PF_LINES((p), 0x82000004u, 128))\n' in native, "single rules: in the hand natives' macros too")
    check('{ REX_PF_WHEN(13, REX_PF_IF_(0x82000000u, (rex_pf_held_(base, p, 1024, held...)))); REX_PF_WHEN(-13, REX_PF_IF_(0x82000000u, (rex_pf_held_(base, p, 2048, held...)))); }' in native and 'struct RexPfNative<0x82000000u, 1>' in native,
          "single rules: a native's place, the new one and the old")
    for bad in ('+11 82000000 lines 65', '-11 82000000 lines 64', '+10 82000000 lines 64', '+18 82000000 lines 64', '+11 82000000 lines 64\n+12 82000000 lines 64', '-11 82000000 log 2 10 0'):
        open(groups, 'w').write(bad + '\n')
        try:
            pa.single_rules(groups, R)
            check(False, 'single_rules refuses %r' % bad)
        except SystemExit:
            check(True, 'single_rules refuses %r' % bad)
    shutil.rmtree(d)
    if not host:
        print('(no host compiler: single rules not run)')
        return
    body = ''.join(l + '\n' for l in L.split('\n') if 'REX_PF_' in l)
    run_site(host, native)
    counted = re.sub(r'(?m)^#define REX_PF_ONE_\((\w+)\) .*$', r'#define REX_PF_ONE_(\1) (g_sum += uint32_t((const uint8_t*)(\1) - base))', pa.block(placed))
    counted = re.sub(r'(?m)^#define REX_PF_TWO_\((\w+)\) .*$', r'#define REX_PF_TWO_(\1) (g_sum += 0x10000 + uint32_t((const uint8_t*)(\1) - base))', counted)     # into the L2: told from the L1's
    src = PRELUDE + 'static uint32_t g_sum; struct R { uint32_t u32; }; struct C { R r3; };\n' + counted + 'static void f(const uint8_t* base, C ctx, R r31, R r11, R r9) {\n' + body + """}
extern "C" { int rex_pf_ab_off_ = 0; }
#include <stdio.h>
int main() {
  static uint8_t mem[65536]; int bad = 0;
  for (int off = 0; off <= 17; ++off) {
    rex_pf_ab_off_ = off; g_sum = 0; f(mem, {{0}}, {0}, {0}, {0});
#if defined(RENUT_PREFETCH_AB)
    const uint32_t want = 128 + (off == 11 ? 0x10000 + 532 : 64) + (off == 12 ? 0 : 256);
#else
    const uint32_t want = 128 + 64 + 256;
#endif
    if (g_sum != want) printf("off %d: %u, not %u\\n", off, g_sum, want), bad = 1;
  }
  printf("%s\\n", bad ? "WRONG" : "RIGHT"); return bad;
}
"""
    for defs in ([], ['-DRENUT_PREFETCH_AB']):
        d = tempfile.mkdtemp()
        c, x = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(c, 'w').write(src)
        r = subprocess.run([host, '-std=gnu++20', '-O1', '-DRENUT_PREFETCH_AHEAD', c, '-o', x] + defs, capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[-1500:])
        run = subprocess.run([x], capture_output=True, text=True) if not r.returncode else None
        check(bool(run) and run.stdout.strip() == 'RIGHT', 'single rules on the PC, %s: %s' % ('the A/B build' if defs else 'any other build', run.stdout.strip().replace('\n', ' | ') if run else 'no run'))
        shutil.rmtree(d, ignore_errors=True)


def main():
    text = block()
    singles(shutil.which('g++') or shutil.which('clang++'))
    check('REX_PF_IF_(site, rex_pf_lines_(base, (p), __VA_ARGS__))' in text, 'the rules go through REX_PF_IF_')
    check('case 0x82000010u: return 3;' in text and '0x82000020u' not in text.split('rex_pf_ab_group_')[-1],
          'the group table has the grouped rule alone')
    old_text = text.replace('#define REX_PF_LINES(p, site, ...) REX_PF_IF_(site, rex_pf_lines_(base, (p), __VA_ARGS__))', OLD)
    plain = ['RENUT_PREFETCH_AHEAD', '__SWITCH__']
    new_o, d1 = compile_obj(PRELUDE + text + USE, plain)
    old_o, d2 = compile_obj(PRELUDE + old_text + USE, plain)
    check(bool(new_o and old_o), 'both forms compile for the Switch')
    if new_o and old_o:
        same = all(disasm(new_o, f) == disasm(old_o, f) and disasm(new_o, f) for f in ('one', 'two'))
        check(same, 'without RENUT_PREFETCH_AB: the same machine code as before port 798')
    ab_o, d3 = compile_obj(PRELUDE + text + USE, plain + ['RENUT_PREFETCH_AB'])  # the global elsewhere, as in the app
    check(bool(ab_o), 'RENUT_PREFETCH_AB compiles for the Switch')
    if ab_o and old_o:
        one, two = disasm(ab_o, 'one'), disasm(ab_o, 'two')
        check(any('rex_pf_ab_off_' in l for l in one), 'the grouped rule reads rex_pf_ab_off_')
        check(not any('rex_pf_ab_off_' in l for l in two) and two == disasm(old_o, 'two'),
              'the rule in no group: no test, the same code as before')
        check(sum('prfm' in l for l in one) == 2, 'the grouped rule still makes its two prefetches')
        check(any(re.search(r'cmp\s+w\d+, #0x3\b', l) for l in one), 'the grouped rule compares the global with its group (3)')
    # 3: on the PC, the statement is left out exactly while its group is off (a count of the calls instead of the prefetch)
    host = shutil.which('g++') or shutil.which('clang++')
    if host:
        counted = re.sub(r'(?m)^#define REX_PF_ONE_\((\w+)\) .*$', r'#define REX_PF_ONE_(\1) (++g_n)', text)  # the block defines it itself
        src = PRELUDE + 'static int g_n;\n' + counted + USE + '''extern "C" { int rex_pf_ab_off_ = 0; }
#include <stdio.h>
int main() {
  static uint8_t mem[4096]; int bad = 0;
  for (int off = 0; off <= 4; ++off) {
    rex_pf_ab_off_ = off; g_n = 0; one(mem, 0); const int a = g_n; g_n = 0; two(mem, 0); const int b = g_n;
    bad |= a != (off == 3 ? 0 : 2) || b != 2;
  }
  printf("%s\\n", bad ? "WRONG" : "RIGHT"); return bad;
}
'''
        d = tempfile.mkdtemp()
        c, x = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(c, 'w').write(src)
        r = subprocess.run([host, '-std=gnu++20', '-O2', '-DRENUT_PREFETCH_AHEAD', '-DRENUT_PREFETCH_AB', c, '-o', x],
                           capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[-1500:])
        run = subprocess.run([x], capture_output=True, text=True) if not r.returncode else None
        check(bool(run) and run.stdout.strip() == 'RIGHT', 'on the PC: left out while group 3 is off, and only then')
        shutil.rmtree(d, ignore_errors=True)
    else:
        print('(no host compiler: step 3 skipped)')
    for d in (d1, d2, d3):
        shutil.rmtree(d, ignore_errors=True)
    print('ALL OK' if not fails else '%d FAILED' % fails)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
