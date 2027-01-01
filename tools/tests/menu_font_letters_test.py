#!/usr/bin/env python3
"""Port 1975: every Latin and Cyrillic letter and sign of the menu's texts is in the font that is chosen or in the one that fills it up.
Reads the fonts' character maps (sdk/thirdparty/imgui/misc/fonts) and the texts (app/src/game_menu*). Chinese, Japanese and Korean come from the
console's shared fonts and are not looked at.
  python tools/tests/menu_font_letters_test.py
"""
import glob
import os
import re
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FONTS = {'Pixel': 'ProggyTiny.ttf', 'Roboto': 'Roboto-Medium.ttf', 'Karla': 'Karla-Regular.ttf', 'Cousine': 'Cousine-Regular.ttf'}


def characters(path):
    """The characters a TrueType font has a glyph for (its cmap's formats 4 and 12)."""
    d = open(path, 'rb').read()
    at = next(struct.unpack('>I', d[20 + 16 * i:24 + 16 * i])[0] for i in range(struct.unpack('>H', d[4:6])[0])
              if d[12 + 16 * i:16 + 16 * i] == b'cmap')
    got = set()
    for i in range(struct.unpack('>H', d[at + 2:at + 4])[0]):
        s = at + struct.unpack('>I', d[at + 8 + 8 * i:at + 12 + 8 * i])[0]
        form = struct.unpack('>H', d[s:s + 2])[0]
        if form == 4:
            n = struct.unpack('>H', d[s + 6:s + 8])[0] // 2
            end, start, delta, offset = (struct.unpack(f'>{n}H', d[s + o:s + o + 2 * n]) for o in (14, 16 + 2 * n, 16 + 4 * n, 16 + 6 * n))
            for k in range(n):
                for c in range(start[k], min(end[k], 0xFFFE) + 1):
                    glyph = c
                    if offset[k]:
                        w = s + 16 + 6 * n + 2 * k + offset[k] + 2 * (c - start[k])
                        glyph = struct.unpack('>H', d[w:w + 2])[0]
                        if not glyph:
                            continue
                    if (glyph + delta[k]) & 0xFFFF:
                        got.add(c)
        elif form == 12:
            for k in range(struct.unpack('>I', d[s + 12:s + 16])[0]):
                first, last = struct.unpack('>II', d[s + 16 + 12 * k:s + 24 + 12 * k])
                got.update(range(first, last + 1))
    return got


bad = []
have = {name: characters(os.path.join(ROOT, 'sdk/thirdparty/imgui/misc/fonts', f)) for name, f in FONTS.items()}
if not all(ord('A') in h and 126 in h for h in have.values()) or 0x4E00 in have['Roboto']:
    bad.append('the character maps are read wrongly')
letters = set()
for path in glob.glob(os.path.join(ROOT, 'app/src/game_menu*')):
    if 'fonts' in os.path.basename(path):
        continue
    text = re.sub(r'//[^\n]*', '', open(path, encoding='utf-8').read())
    letters |= {c for s in re.findall(r'"((?:[^"\\\n]|\\.)*)"', text) for c in s if 126 < ord(c) < 0x2070}
if not {'ç', 'œ', 'ł', 'ж', 'ß', '—'} <= letters:
    bad.append('the texts are read wrongly')

source = open(os.path.join(ROOT, 'app/src/game_menu.cpp'), encoding='utf-8').read()
m = re.search(r'if \(((?:is\("\w+"\)(?: \|\| )?)+)\) \{\s*(?://[^\n]*\s*)+RENUT_MENU_FONT\(kMenuFontRoboto\);\s*rest = data, rest_size = size;', source)
filled = set(re.findall(r'is\("(\w+)"\)', m.group(1))) if m else set()
for name, h in have.items():
    lacks = sorted(c for c in letters if ord(c) not in h)
    print(f'{name}: lacks {len(lacks)} of {len(letters)}' + (', from Roboto' if name in filled else ''))
    if lacks and name not in filled:
        bad.append(f'{name} lacks letters and nothing fills it')
    if name in filled and any(ord(c) not in have['Roboto'] for c in lacks):
        bad.append(f'neither {name} nor Roboto has all')

print('menu_font_letters_test:', 'PASS' if not bad else 'FAIL: ' + '; '.join(bad))
sys.exit(1 if bad else 0)
