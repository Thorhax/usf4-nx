#!/usr/bin/env python3
"""The redesign table's T4 (2026-12-17/18): Beautiful Katamari's hand natives move 16 bytes at a time in one of two forms
(app/src/cpu/hot/banjo_hand_natives.h, detail::B16T<false> an inline memcpy, B16T<true> a NEON q register), chosen by
detail::WithB16: the memcpy form by default, the NEON form with RENUT_HAND_B16_NEON, and in a RENUT_HAND_B16_AB build the NEON form
except in the off half of the in-run A/B's target 662 (read once a call from banjo::renut_gpu::g_ab_off_plain).

Checks: the forms and the switches are in the header; the helpers, taken out of the header and compiled with the Switch's compiler
(when present) at -O3 for the Cortex-A57: the NEON build uses q registers and no stack, the A/B build has both forms and reads the
A/B word, the default build has no NEON form in it; on the host, CopySmall / CopyMedium / FillSmall (the memcpy form) copy exactly
the bytes of memmove / memset for every length 1..128 and offset pair (overlaps with dst <= src included).
"""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HDR = os.path.join(ROOT, 'app', 'src', 'cpu', 'hot', 'banjo_hand_natives.h')
GXX = os.environ.get('DEVKITA64_GXX') or 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe'
fails = []


def check(ok, what):
    if not ok:
        fails.append(what)
        print('FAIL:', what)


def helpers(text):
    a = text.index('// 16 bytes through a register')
    b = text.index('// 1 <= n <= 64, every byte = v.')
    c = text.index('\n}\n', text.index('inline void FillSmall', b)) + 3
    return text[a:c]


def main():
    text = open(HDR, encoding='utf-8').read()
    check('#if defined(__aarch64__) && !defined(RENUT_HAND_B16_MEMCPY)' in text, 'the NEON form only on AArch64')
    check('vld1q_u8(p)' in text and 'vst1q_u8(p, v.v)' in text and 'vdupq_n_u8(x)' in text, 'the NEON form')
    check('std::memcpy(v.b, p, 16)' in text and 'std::memset(v.b, x, 16)' in text, 'the memcpy form')
    check('kB16AbTarget = 662' in text and 'g_ab_off_plain != kB16AbTarget' in text, 'the A/B form choice (662)')
    check(text.count('detail::WithB16(') >= 7, 'the natives choose through WithB16 (%d)' % text.count('detail::WithB16('))
    body = helpers(text)
    prog = ('#include <cstdint>\n#include <cstring>\n#include <type_traits>\n#if defined(__aarch64__)\n#include <arm_neon.h>\n#endif\n'
            'namespace banjo::renut_gpu { extern int g_ab_off_plain; }\n'
            'namespace detail {\n' + body + '\n}\n'
            'extern "C" void copy_any(uint8_t* d, const uint8_t* s, uint32_t n) {\n'
            '  if (n <= 64) detail::WithB16([&](auto k) { detail::CopySmall<decltype(k)::value>(d, s, n); });\n'
            '  else if (n <= 128) detail::WithB16([&](auto k) { detail::CopyMedium<decltype(k)::value>(d, s, n); });\n'
            '  else std::memmove(d, s, n); }\n'
            'extern "C" void fill_any(uint8_t* d, uint8_t v, uint32_t n) {\n'
            '  if (n >= 1 && n <= 64) detail::WithB16([&](auto k) { detail::FillSmall<decltype(k)::value>(d, v, n); }); }\n')
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'b16.cpp')
        open(src, 'w').write(prog)
        if os.path.exists(GXX):
            for extra in ([], ['-DRENUT_HAND_B16_NEON'], ['-DRENUT_HAND_B16_AB']):
                asm = os.path.join(tmp, 'b16.s')
                r = subprocess.run([GXX, '-O3', '-std=gnu++23', '-mcpu=cortex-a57', '-fno-strict-aliasing', '-ffp-contract=off',
                                    *extra, '-S', src, '-o', asm], capture_output=True, text=True)
                check(r.returncode == 0, 'Switch compile %s: %s' % (extra, r.stderr[-400:]))
                if r.returncode:
                    continue
                s = open(asm).read()
                q = len(re.findall(r'^\s+(?:ldr|str|ldp|stp)\s+q', s, re.M))
                sp = len(re.findall(r'\[sp', s))
                ab = 'g_ab_off_plain' in s
                print('aarch64 %-24s q loads/stores %2d, stack accesses %d, reads the A/B word %s' % (extra or '(default)', q, sp, ab))
                if extra == ['-DRENUT_HAND_B16_NEON']:
                    check(q >= 16 and sp == 0 and not ab, 'NEON build: q registers, no stack, no A/B (%d, %d, %s)' % (q, sp, ab))
                elif extra == ['-DRENUT_HAND_B16_AB']:
                    check(q >= 16 and ab, 'A/B build: the NEON form and the A/B word (%d, %s)' % (q, ab))
                else:
                    check(not ab, 'default build: no A/B word')
        else:
            print('hand_b16_test: no devkitA64 g++ (set DEVKITA64_GXX): the Switch compile left out')
        host = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
        if host and (os.path.exists(host) or shutil.which(host)):
            main_src = os.path.join(tmp, 'm.cpp')
            open(main_src, 'w').write(prog + r'''
#include <cstdio>
int banjo::renut_gpu::g_ab_off_plain = 0;
int main() {
  int bad = 0;
  for (uint32_t n = 1; n <= 128; ++n)
    for (int so = 0; so < 40; ++so)
      for (int dd = -8; dd <= 0; ++dd) {  // dst <= src: the natives' overlap case
        uint8_t a[512], b[512];
        for (int i = 0; i < 512; ++i) a[i] = b[i] = (uint8_t)(i * 37 + 11);
        uint8_t* s1 = a + 128 + so; uint8_t* d1 = s1 + dd;
        uint8_t* s2 = b + 128 + so; uint8_t* d2 = s2 + dd;
        copy_any(d1, s1, n); std::memmove(d2, s2, n);
        if (std::memcmp(a, b, 512)) ++bad;
      }
  for (uint32_t n = 1; n <= 64; ++n) {
    uint8_t a[256], b[256];
    for (int i = 0; i < 256; ++i) a[i] = b[i] = (uint8_t)i;
    fill_any(a + 64, 0xA5, n); std::memset(b + 64, 0xA5, n);
    if (std::memcmp(a, b, 256)) ++bad;
  }
  std::printf("host byte checks: %d bad\n", bad);
  return bad != 0;
}
''')
            exe = os.path.join(tmp, 'm.exe')
            r = subprocess.run([host, '-O2', '-std=c++20', '-static', main_src, '-o', exe], capture_output=True, text=True)
            check(r.returncode == 0, 'host compile: ' + r.stderr[-300:])
            if r.returncode == 0:
                r = subprocess.run([exe], capture_output=True, text=True)
                print(r.stdout.strip())
                check(r.returncode == 0, 'host byte checks')
    print('hand_b16_test:', 'FAILED' if fails else 'OK')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
