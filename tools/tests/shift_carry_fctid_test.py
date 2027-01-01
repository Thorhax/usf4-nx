"""Port 467 (2026-12-01): checks two of upstream ReXGlue SDK v0.12's instruction fixes as the base generates them.

1. srad / sraw (shift_carry_exact): the first few plain `srad rA,rS,rB` / `sraw rA,rS,rB` blocks of a generated folder,
   compiled in a small harness and run over edge inputs (INT64_MIN / INT32_MIN, -1, positive values; shifts 0 to 128)
   against the PowerPC rules: a shift of 64 (32) or more gives the sign everywhere and XER[CA] the sign.
2. fctid / fctidz without fcti_inline (fctid_2p63_exact): the builder's own expression (sdk/src/codegen/builders/
   floating_point.cpp, its fctid2p63Exact branch) at exactly 2^63 gives INT64_MAX, as on the 360.

  python tools/tests/shift_carry_fctid_test.py <generated folder> [--expect-fail]
Built with the PC compiler in the PC build's environment for (2) (simde): run tools\\pc_env.bat first.
"""
import glob
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = os.environ.get('CLANGXX', r'C:\devkitPro\msys2\clang64\bin\clang++.exe')
SITE = re.compile(r'^\s*// (srad|sraw) r(\d+),r(\d+),r(\d+)\s*$', re.M)
OK_IDENT = re.compile(r'\b(?:ctx\.)?(?:r\d+|temp|xer)\b')

HARNESS = r'''
#include <cstdint>
#include <cstdio>
union PPCRegister { uint64_t u64; int64_t s64; uint32_t u32; int32_t s32; uint16_t u16; uint8_t u8; };
struct XER { uint8_t so, ov, ca; };
struct Ctx {
#define R(n) PPCRegister r##n;
  R(0) R(1) R(2) R(3) R(4) R(5) R(6) R(7) R(8) R(9) R(10) R(11) R(12) R(13) R(14) R(15)
  R(16) R(17) R(18) R(19) R(20) R(21) R(22) R(23) R(24) R(25) R(26) R(27) R(28) R(29) R(30) R(31)
  XER xer;
};
static void site(Ctx& ctx) {
#define L(n) [[maybe_unused]] PPCRegister& r##n = ctx.r##n;
  L(0) L(1) L(2) L(3) L(4) L(5) L(6) L(7) L(8) L(9) L(10) L(11) L(12) L(13) L(14) L(15)
  L(16) L(17) L(18) L(19) L(20) L(21) L(22) L(23) L(24) L(25) L(26) L(27) L(28) L(29) L(30) L(31)
  [[maybe_unused]] XER& xer = ctx.xer;
  PPCRegister temp{};
BLOCK
}
int main() {
  const int64_t vals[] = {INT64_MIN, -1, -2, 5, INT64_MAX, int64_t(int32_t(0x80000000)), int64_t(0x80000000u),
                          0x123456789LL, -0x123456789LL, int64_t(0xFFFFFFFF80000001ull)};
  const uint64_t shifts[] = {0, 1, 31, 32, 33, 63, 64, 65, 100, 127, 128, 0xFFFFFFFFFFFFFF40ull};
  int bad = 0;
  for (int64_t v : vals) for (uint64_t sh : shifts) {
    Ctx ctx{};
    ctx.rRS.s64 = v; ctx.rRB.u64 = sh;
    site(ctx);
    int64_t want; uint8_t ca;
    if (WORD64) {
      const unsigned n = unsigned(sh & 0x7F);
      if (n > 63) { want = v < 0 ? -1 : 0; ca = v < 0; }
      else { want = v >> n; ca = v < 0 && n && (uint64_t(v) & ((uint64_t(1) << n) - 1)) != 0; }
    } else {
      const unsigned n = unsigned(sh & 0x3F);
      const int32_t s = int32_t(uint32_t(v));
      if (n > 31) { want = s < 0 ? -1 : 0; ca = s < 0; }
      else { want = int64_t(s >> n); ca = s < 0 && n && (uint32_t(s) & ((uint32_t(1) << n) - 1)) != 0; }
    }
    if (RA_IS_RB && ctx.rRA.s64 != want) {}  // (the result register was a source: its value is still checked below)
    if (ctx.rRA.s64 != want || ctx.xer.ca != ca) {
      if (bad++ < 6)
        std::printf("  rS=%llx rB=%llx: rA=%llx ca=%u, wanted %llx ca=%u\n", (unsigned long long)v,
                    (unsigned long long)sh, (unsigned long long)ctx.rRA.s64, ctx.xer.ca, (unsigned long long)want, ca);
    }
  }
  return bad ? 1 : 0;
}
'''

FCTID = r'''
#include <cmath>
#include <cstdint>
#include <climits>
#include <cstdio>
#include <simde/x86/sse2.h>
union PPCRegister { uint64_t u64; int64_t s64; double f64; };
int main() {
  PPCRegister f1{}, f2{};
  const double ins[] = {9223372036854775808.0, -9223372036854775808.0, 9223372036854774784.0, 1e300, -1e300};
  const int64_t want[] = {INT64_MAX, INT64_MIN, 9223372036854774784LL, INT64_MAX, INT64_MIN};
  int bad = 0;
  for (int i = 0; i < 5; ++i) {
    f2.f64 = ins[i];
EXPR
    if (f1.s64 != want[i]) { std::printf("  fctid(%g) = %lld, wanted %lld\n", ins[i], (long long)f1.s64, (long long)want[i]); ++bad; }
  }
  return bad ? 1 : 0;
}
'''


def compile_run(src, extra=()):
    with tempfile.TemporaryDirectory() as t:
        cpp, exe = os.path.join(t, 't.cpp'), os.path.join(t, 't.exe')
        open(cpp, 'w').write(src)
        r = subprocess.run([CLANG, '-O1', '-std=c++20', '-w', *extra, cpp, '-o', exe], capture_output=True, text=True)
        if r.returncode:
            return None, r.stderr[:1500]
        run = subprocess.run([exe], capture_output=True, text=True)
        return run.returncode, run.stdout


def shift_sites(folder, want=6):
    found = {'srad': 0, 'sraw': 0}
    results = []
    for path in sorted(glob.glob(os.path.join(folder, 'renut_recomp.*.cpp'))):
        text = open(path, encoding='utf-8', errors='replace').read()
        for m in SITE.finditer(text):
            op, ra, rs, rb = m.group(1), m.group(2), m.group(3), m.group(4)
            if found[op] >= want // 2 or rs == rb:
                continue
            rest = text[m.end():]
            end = re.search(r'^\s*(?://|loc_|\})', rest, re.M)
            block = rest[:end.start()] if end else rest
            stripped = re.sub(OK_IDENT, '', block)
            if re.search(r'\b(?:ctx\.\w+|r\d+l|ll_\w+|f\w+\d)\b', stripped) or 'REX_' in block:
                continue  # names the harness does not have
            src = (HARNESS.replace('BLOCK', block).replace('rRS', f'r{rs}').replace('rRB', f'r{rb}')
                   .replace('rRA', f'r{ra}').replace('WORD64', '1' if op == 'srad' else '0')
                   .replace('RA_IS_RB', '1' if ra == rb else '0'))
            code, out = compile_run(src)
            if code is None:
                continue  # did not compile in the harness: another site
            found[op] += 1
            results.append((f'{os.path.basename(path)}: {op} r{ra},r{rs},r{rb}', code == 0, out))
        if all(v >= want // 2 for v in found.values()):
            break
    return results


def fctid_check():
    src = open(os.path.join(ROOT, 'sdk/src/codegen/builders/floating_point.cpp'), encoding='utf-8').read()
    m = re.search(r'if \(ctx\.config\(\)\.fctid2p63Exact\)\s*\n\s*ctx\.println\(((?:\s*"[^"]*")+)', src)
    if not m:
        return None, 'the builder has no fctid2p63Exact branch'
    fmt = ''.join(re.findall(r'"([^"]*)"', m.group(1))).replace('\\t', '\t').replace('{0}', 'f1').replace('{1}', 'f2')
    simde = os.path.join(ROOT, 'sdk', 'thirdparty', 'simde')
    return compile_run(FCTID.replace('EXPR', fmt), ['-I', simde])


def main():
    folder = sys.argv[1]
    expect_fail = '--expect-fail' in sys.argv
    bad = 0
    results = shift_sites(folder)
    if not results:
        sys.exit('shift_carry_fctid_test: no srad / sraw site the harness compiles in ' + folder)
    for name, ok, out in results:
        print(('PASS ' if ok else 'FAIL ') + name)
        if not ok:
            print(out.rstrip())
            bad += 1
    code, out = fctid_check()
    print(('PASS' if code == 0 else 'FAIL') + ' fctid at 2^63 (the builder\'s fctid2p63Exact expression)')
    if code != 0:
        print(out.rstrip())
        bad += 1
    ok = bad == 0
    print('shift_carry_fctid_test:', 'PASS' if ok else f'FAIL ({bad})', '(expected to fail)' if expect_fail else '')
    return 0 if ok != expect_fail else 1


if __name__ == '__main__':
    sys.exit(main())
