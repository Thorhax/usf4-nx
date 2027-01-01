#!/usr/bin/env python3
"""Port 920 (evil_within-nx dbd9f88a): banjo_renut_dynamic_texture_rows_blocks (default false).
Source checks of textures.cpp (the key, the dispatch, the validation before anything is recorded) and a model of the run
building for one level: dirty pages -> block-row runs, runs less than 8 rows apart joined, a level (0) with more than 3/4
of its rows dirty falls back to the whole upload.
Run: python tools/tests/peers_tew_920_dirty_block_rows_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
s = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/render/textures.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
fails = 0


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


check('REXCVAR_DEFINE_BOOL(banjo_renut_dynamic_texture_rows_blocks, false, "Banjo/Renut"' in s, 'key default false')
old = s[s.index('bool UploadDirtyRowsLocked('):]
old = old[:old.index('\n}\n')]
check('REXCVAR_GET(banjo_renut_dynamic_texture_rows_blocks)' in old and 'return UploadDirtyBlockRowsLocked(t, fetch);' in old, 'dispatch inside the old function after its guards')
check(old.index('StoreCardsOn()') < old.index('UploadDirtyBlockRowsLocked'), 'the old guards come first')
check('t.mip_levels != 1' in old, 'the old rule stays for the key off')
new = s[s.index('bool UploadDirtyBlockRowsLocked('):]
new = new[:new.index('\n}\n')]
check(new.index('Port 920 hardening') < new.index('auto &s = State();'), 'validation before anything is allocated or recorded')
check(new.index('Port 920 hardening') < new.index('copyTextureRegion'), 'validation before the copy')
check('c.b0 * bs >= level_alloc_h' in new, 'run inside its level')
check('REXCVAR_GET' not in new, 'no cvar read inside (the dispatcher read them once)')


def runs(dirty_pages, rows, pitch_bytes, base=0, gap=8):
    out = []
    for page in sorted(dirty_pages):
        p0, p1 = page * 4096, page * 4096 + 4096
        y0 = max(0, (p0 - base) // pitch_bytes) if p0 > base else 0
        y1 = min(rows, (p1 - base + pitch_bytes - 1) // pitch_bytes)
        if y1 <= y0:
            continue
        if out and y0 <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], y1)
        else:
            out.append([y0, y1])
    return out


r = runs({0}, 256, 1024)
check(r == [[0, 4]], 'one 4 KB page of 1 KB rows = 4 rows')
r = runs({0, 1}, 256, 1024)
check(r == [[0, 8]], 'adjacent pages join')
r = runs({0, 10}, 256, 1024)
check(len(r) == 2 and r[1][0] == 40, 'far pages stay apart')
r = runs({0, 2}, 256, 1024)
check(r == [[0, 12]], 'a gap of 4 rows joins (< 8)')
rows = 256
check(sum(b - a for a, b in runs(set(range(0, 50)), rows, 1024)) * 4 > rows * 3, 'most written: whole-upload fallback')
check(all(0 <= a < b <= rows for a, b in runs({3, 40, 63}, rows, 1024)), 'runs stay inside the level')
if not fails:
    print('peers_tew_920_dirty_block_rows_test: ok')
sys.exit(1 if fails else 0)
