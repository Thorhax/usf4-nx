#!/usr/bin/env python3
"""Port 937 (mua2-nx d16a208d): mua2_renut_lut_readback, a colour resolve whose memory the game samples as a texture of another dimension
(a 1024x32 colour-grading LUT read as 32x32x32) is also copied back to guest memory.

A model of the copy-back's per-texel rule (the rows' pitch in the readback buffer, the red/blue exchange, the guest's byte order) and
source checks: the key (on), the page set capped and lock-free while empty, the small-readback destination test (the old 16x16 rule and
the LUT rule 1024x64), the hand-over refusing a LUT destination, textures.cpp noting only a 2D resolve read as 3D, the guest pages' store
cards marked, and the 1x1 float path untouched.

    python tools/tests/lut_readback_test.py
"""
import os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print('FAIL:', what)


def texel(v, swap_red_blue, endian):
    """The source's per-texel rule for one 32-bit value read from the readback buffer."""
    if swap_red_blue:
        v = (v & 0xFF00FF00) | ((v & 0xFF) << 16) | ((v >> 16) & 0xFF)
    if endian == 1:
        v = ((v & 0x00FF00FF) << 8 | (v >> 8) & 0x00FF00FF) & 0xFFFFFFFF
    elif endian == 2:
        v = int.from_bytes(v.to_bytes(4, 'little'), 'big')
    elif endian == 3:
        v = ((v << 16) | (v >> 16)) & 0xFFFFFFFF
    return v


def pitch_of(width):
    return (width * 4 + 255) & ~255


check(texel(0x11223344, True, 0) == 0x11443322, 'red and blue exchanged')
check(texel(0x11223344, False, 0) == 0x11223344, 'a small ssasr entry keeps its colours')
check(texel(0x11223344, True, 2) == 0x22334411 or texel(0x11223344, True, 2) == int.from_bytes((0x11443322).to_bytes(4, 'little'), 'big'), '8in32 after the exchange')
check(pitch_of(1024) == 4096 and pitch_of(16) == 256 and pitch_of(64) == 256 and pitch_of(65) == 512, 'rows 256-byte aligned: the old 16x16 rows stay 256 bytes')
check(1024 * 4 * 32 <= (1 << 20), 'a 1024x32 LUT fits the 1 MB readback buffer')
# a 1024x64 texture needs 1024 * 4 * 64 = 256 KB: four of them fill the buffer
check(4 * pitch_of(1024) * 64 <= (1 << 20), 'four 1024x64 entries fit')

d = read('app/src/renut_engine/gpu/render/draw.cpp')
check(re.search(r'REXCVAR_DEFINE_BOOL\(mua2_renut_lut_readback, true, "MUA2/GPU"', d), 'the key, on')
check('constexpr size_t kLutAliasPagesMax = 16;' in d and 'g_lut_alias_pages.size() >= kLutAliasPagesMax' in d, 'the page set is capped')
check('if (g_lut_alias_count.load(std::memory_order_acquire) == 0)\n    return false;' in d, 'no lock while no page was noted')
check('return d->width <= 1024 && d->height <= 64 && LutAliasPage(d->base_page);' in d, 'the LUT destination rule')
check('on && d->width <= 16 && d->height <= 16 && !(d->width == 1 && d->height == 1)' in d, 'the old ssasr 16x16 rule kept')
check('if (list.size() >= kSmallReadbackCount || offset + row_pitch * dest->height > kSmallReadbackBytes)' in d, 'the buffer bound is checked before a copy is queued')
check('lut && dest->view_swap_red_blue' in d and 'const bool lut = !(dest->width <= 16 && dest->height <= 16);' in d, 'the exchange only for LUT entries')
check('MarkStoreCardsAt(StoreCards(), 0xA0000000u + (page << kReadbackPageShift), 1u << kReadbackPageShift)' in d and
      d.count('      write.Done();') == 4, 'the written pages are card-marked, by every readback (ports 1251 and 1320)')
check('      ReadbackWrite write(p);\n' in d and '      if (write && guest) {\n' in d, 'and by port 1320\'s, which asks too')
check(d.count('      ReadbackWrite write(r.place);  // port 1251\n      if (!write)\n        continue;') == 3,
      'every readback asks whose memory it is before it writes (port 1251)')
check('!(d->base_page && detail::LutAliasPage(d->base_page));' in d, 'a LUT destination is not handed over')
check('ReadbackDestination(const HostTexture *dest) {\n  return banjo::renut_gpu::ResolveReadbackOn() && dest && dest->width == 1' in d, '1x1 float path untouched')
t = read('app/src/renut_engine/gpu/render/textures.cpp')
check('fetch.Dimension() == TextureDimension::Tex3D && r.dimension == TextureDimension::Tex2D && !r.words' in t and 'NoteLutAliasPage(fetch.BasePage());' in t,
      'only a 2D colour resolve read as 3D is noted')
check('void NoteLutAliasPage(u32 base_page);' in read('app/src/renut_engine/gpu/render/draw.h'), 'draw.h declares it')
if FAILS:
    sys.exit(1)
print('lut_readback_test: OK')
