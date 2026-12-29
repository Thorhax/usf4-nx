#!/usr/bin/env python3
"""Port 1612, second part: a texture slot's four words in the draws' block, the usual change in line (render/draw.cpp SetDrawSlotWords),
against the general way it stands beside (SetSlotWords and SlotWordsChanged), all three compiled from the source: random changes of
every kind; the words, the marked lines and the lines the spec answers need not read again must be the same after each.
  python tools/tests/slot_words_test.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
src = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/render/draw.cpp'), encoding='utf-8').read()
parts = [re.search(p, src, re.S) for p in (
    r'\nconstexpr u32 kDefaultTextureWords\[3\][^\n]*\n', r'\nconstexpr u32 kSpecTextureBits = [^\n]*\nconstexpr u32 kSpecSamplerBits = [^\n]*\n',
    r'\n[^\n]*void SlotWordsChanged\(.*?\n}\n', r'\n[^\n]*void SetSlotWords\(.*?\n}\n', r'\n[^\n]*void SetDrawSlotWords\(.*?\n}\n')]
if not all(parts):
    sys.exit('slot_words_test: FAIL: the functions are not found in the source')

CPP = r'''
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
using u32 = uint32_t;
constexpr u32 kNullTextureSlot = 0, kNullTexture3DSlot = 1, kNullTextureCubeSlot = 2;
constexpr u32 SharedLinesOf(size_t offset, size_t size) {
  const u32 first = u32(offset / 64), last = u32((offset + size - 1) / 64);
  return ((2u << last) - 1u) & ~((1u << first) - 1u);
}
struct SharedConstants { u32 texture_indices[3][32], sampler_indices[32], rest[16]; };
static SharedConstants g_draw_sc;
static u32 g_sc_dirty, g_sc_spec_exempt;
static bool SlotSizeOk(u32 slot) { return slot % 5 != 0; }  // (any answer that hangs on the slot alone)
@CODE@
struct Kept { SharedConstants sc; u32 dirty, exempt; };
static Kept Now() { return {g_draw_sc, g_sc_dirty, g_sc_spec_exempt}; }
static void Back(const Kept &k) { g_draw_sc = k.sc, g_sc_dirty = k.dirty, g_sc_spec_exempt = k.exempt; }
int main() {
  std::mt19937 rng(7);
  const auto pick = [&](u32 n) { return u32(rng() % n); };
  for (u32 r = 0; r < 32; ++r)
    g_draw_sc.texture_indices[0][r] = 0, g_draw_sc.texture_indices[1][r] = 1, g_draw_sc.texture_indices[2][r] = 2, g_draw_sc.sampler_indices[r] = r << 20;
  uint64_t usual = 0, other = 0, same = 0;
  for (int i = 0; i < 3000000; ++i) {
    const u32 r = pick(26), dim = pick(12) ? 0 : pick(3);
    u32 index = 3 + pick(60);
    if (!pick(6)) index |= pick(1024) << 20;  // a scale code, an exponent
    if (!pick(9)) index = g_draw_sc.texture_indices[dim][r];
    const u32 sampler = pick(8) ? g_draw_sc.sampler_indices[r] : r << 20 | pick(4) << pick(20);
    if (!pick(5)) g_sc_dirty = 0, g_sc_spec_exempt = 0;  // a push
    if (!pick(7)) g_sc_dirty |= 1u << pick(24);          // another write
    const Kept before = Now();
    SetSlotWords(g_draw_sc, r, dim, index, sampler);
    const Kept want = Now();
    Back(before);
    SetDrawSlotWords(r, dim, index, sampler);
    const Kept got = Now();
    if (std::memcmp(&want, &got, sizeof(want)) != 0) {
      std::printf("change %d: slot %u, dimension %u, word %08X, sampler %08X: marks %08X %08X, not %08X %08X\n", i, r, dim, index, sampler,
                  got.dirty, got.exempt, want.dirty, want.exempt);
      return 1;
    }
    if (std::memcmp(&before.sc, &want.sc, sizeof(want.sc)) == 0) ++same;
    else if (dim == 0 && want.exempt & ~before.exempt) ++usual;
    else ++other;
  }
  std::printf("%llu changes the spec answers do not read, %llu others, %llu the same words", (unsigned long long)usual, (unsigned long long)other,
              (unsigned long long)same);
  return usual > 100000 && other > 100000 && same > 100000 ? 0 : 1;
}
'''
msys = 'C:/devkitPro/msys2/clang64/bin'
if os.path.isdir(msys):
    os.environ['PATH'] = msys + os.pathsep + os.environ['PATH']
cxx = shutil.which('clang++') or shutil.which('g++')
if not cxx:
    print('slot_words_test: no C++ compiler: not run')
    sys.exit(0)
code = ''.join(p.group(0) for p in parts)
fill = re.search(r'\n[^\n]*void FillTextures\(const GuestDevice &device, u32 fetch_mask, SharedConstants &sc, BindEffects \*slot_fx = nullptr,.*?\n}\n', src, re.S)
if not fill or fill.group(0).count('SetDrawSlotWords(r, m.dim, m.index, m.sampler);') != 1 or '&sc != &g_draw_sc' not in fill.group(0):
    sys.exit('slot_words_test: FAIL: the short fill does not set its slots by it, or not for the draws\' block alone')


def run(text):
    tmp = tempfile.mkdtemp(prefix='slot_words_')
    try:
        cpp, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
        open(cpp, 'w').write(CPP.replace('@CODE@', text))
        subprocess.run([cxx, '-std=c++20', '-O1'] + (['-static'] if os.name == 'nt' else []) + [cpp, '-o', exe], check=True)
        r = subprocess.run([exe], stdout=subprocess.PIPE, text=True)
        return r.returncode, r.stdout.strip()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


bad, said = run(code)
print('slot_words_test: %s: %s' % ('FAIL' if bad else 'ok', said))
# Broken forms the test must find.
for what, old, new in (('the sampler not compared', 'w[96] == sampler &&', ''), ('the scale code not asked', ' | (index >> 26 & 7u)', ''),
                       ('the other bits not compared', '((old ^ index) & kSpecTextureBits)', '0u'),
                       ('the sizes not asked', 'SlotSizeOk(old & 0xFFFFFu) == SlotSizeOk(index & 0xFFFFFu)', 'true'),
                       ('a line marked before', '|= line & ~g_sc_dirty', '|= line'), ('a cube word left', ' && w[64] == kDefaultTextureWords[2]', '')):
    i = code.index('void SetDrawSlotWords(')
    if code[i:].count(old) != 1:
        sys.exit('slot_words_test: FAIL: "%s" has no place in the source' % what)
    found = run(code[:i] + code[i:].replace(old, new))[0] != 0
    print('%s the broken form is found: %s' % ('ok   ' if found else 'FAIL ', what))
    bad |= not found
sys.exit(1 if bad else 0)
