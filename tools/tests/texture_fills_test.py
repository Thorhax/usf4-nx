"""Port 1628, third part (g_pass_state.texture_fills): the flag a kick asks says whether texture data waits to be read.

    python tools/tests/texture_fills_test.py [textures.cpp textures.h]    (other copies of the two, for a broken one)

Reads the program's own text: the list is added to in one place, which sets the flag; it is emptied in one place, which clears the flag
after it; nothing else touches either; and both ways to a submission ask (a kick's, FinishRecordingLocked)."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT + '/tools')
from key_defaults import closing, strip  # noqa: E402

GPU = ROOT + '/app/src/renut_engine/gpu/'


def read(path):
    return strip(open(path, encoding='utf-8', errors='replace').read())


def body(text, start):
    at = text.index(start)
    i = text.index('{', closing(text, text.index('(', at)))
    return text[i + 1:closing(text, i) - 1]


def faults(textures, header):
    bad = []
    pend = body(textures, 'static void PendTextureFill(')
    now = body(textures, 'void FlushTextureFillsNowLocked(')
    if not re.fullmatch(r'\s*g_pending_fills\.push_back\(fill\);\s*g_pass_state\.texture_fills = true;\s*', pend):
        bad.append('a fill is added without the flag')
    if not re.search(r'g_pending_fills\.clear\(\);\s*g_pass_state\.texture_fills = false;\s*$', now):
        bad.append('the flag does not end with the list')
    rest = textures.replace(pend, '').replace(now, '')
    if len(re.findall(r'\bg_pending_fills\b', rest)) != 1:
        bad.append('the list is used elsewhere')
    if 'texture_fills' in rest.replace('texture_fills_', ''):
        bad.append('the flag is used elsewhere')
    if len(re.findall(r'\bPendTextureFill\(', rest)) < 2:
        bad.append('nothing adds a fill')
    if not re.search(r'inline void FlushTextureFillsLocked\(\) \{\s*if \(g_pass_state\.texture_fills\) \[\[unlikely\]\]\s*'
                     r'FlushTextureFillsNowLocked\(\);\s*\}', header):
        bad.append('the test in line is another')
    return bad


paths = sys.argv[1:3] if len(sys.argv) == 3 else (GPU + 'render/textures.cpp', GPU + 'render/textures.h')
T, H = (read(p) for p in paths)
bad = faults(T, H)
for path, text in ((os.path.join(d, f), None) for d, _, fs in os.walk(GPU) for f in fs if f.endswith(('.cpp', '.h'))):
    if path.replace('\\', '/').endswith(('render/textures.cpp', 'render/textures.h', 'render/pass_state.h')):
        continue
    if re.search(r'\btexture_fills\b|\bg_pending_fills\b', read(path)):
        bad.append('used in ' + os.path.basename(path))
if 'FlushTextureFillsLocked();' not in body(read(GPU + 'render/draw.cpp'), 'void FinishRecordingLocked('):
    bad.append('a submission does not ask')
if 'FlushTextureFillsLocked();' not in body(read(GPU + 'banjo_renut_checks.cpp'), 'void FlushKick('):
    bad.append('a kick does not ask')
# Each fault put in is seen.
for i, (old, new) in enumerate((('g_pass_state.texture_fills = true;', ''), ('g_pass_state.texture_fills = false;', ''),
                                ('PendTextureFill({', 'g_pending_fills.push_back({'), ('g_pending_fills.clear();', ''))):
    if old not in T or not faults(T.replace(old, new, 1), H):
        bad.append('break %d is not seen' % i)
for b in bad:
    print('WRONG ' + b)
print('texture_fills_test: ' + ('ok' if not bad else 'failed'))
sys.exit(bool(bad))
