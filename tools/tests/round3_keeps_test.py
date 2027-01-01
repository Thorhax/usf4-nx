#!/usr/bin/env python3
"""renut-ultimate (ports 658-662, pgr4-nx's third render-thread round): the base's hardening holds.
  - port 659: the six keeps that came with an in-run A/B but no key each read renut_draw_round3_keeps
    (DrawRound3KeepsOn) at their site, so the key false gives each as before;
  - the switch is a table entry inside the table (kDsRound3Keeps before kDsCount, kDsCount <= kDsTableOn), declared
    hot once in banjo_renut_tuning.h and filled once (its cold half) in banjo_renut_tuning.cpp;
  - the round's names are the base's: no pgr4_* / PGR4_* / Pgr4* identifier in app/src (round 2's rule).
  python tools/tests/round3_keeps_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


def read(rel):
    return open(os.path.join(ROOT, rel), encoding='utf-8').read().replace('\r\n', '\n')


KEEP = 'DrawRound3KeepsOn()'
draw = read('app/src/renut_engine/gpu/render/draw.cpp')
queued = read('app/src/renut_engine/gpu/backend/queued.cpp')
rt = read('app/src/renut_engine/gpu/backend/render_thread.cpp')
sites = [
    # port 1421: the fast path's three as bits of its switch word (FdlWordMake)
    (draw, r'bit\(kFwAliasedColour, DepthRestoreSw\(\) \|\| ab == 550 \|\| !round3\);', 550),
    (draw, r'g_ab_off_plain == 553 \|\|\s*!::banjo::renut_gpu::DrawRound3KeepsOn\(\)', 553),
    (draw, r'return any \|\| banjo::renut_gpu::g_ab_off_plain == 555 \|\| !::banjo::renut_gpu::DrawRound3KeepsOn\(\)', 555),
    (rt, r'g_ab_off_plain != 556 && ::banjo::renut_gpu::DrawRound3KeepsOn\(\)', 556),
    (draw, r'bit\(kFwVsTextureKept, round3 && ab != 567\);', 567),
    (queued, r'g_ab_off_plain != 570 && ::banjo::renut_gpu::DrawRound3KeepsOn\(\) \? &give_hint', 570),
    (queued, r'DrawRound3KeepsOn\(\) && banjo::renut_gpu::g_ab_off_plain != 570 && !DeltasVerifyOn\(\)', 570),  # port 1416: its usual way
]
for text, pattern, ab in sites:
    check(re.search(pattern, text) is not None, f'A/B {ab}: its site reads renut_draw_round3_keeps')
# each A/B number of the six appears only at the sites above (a second, ungated site would escape the key)
for ab in (550, 553, 556, 567, 570):
    n = sum(len(re.findall(rf'(?:g_ab_off_plain|\bab) [!=]= {ab}\b', t)) for t in (draw, queued, rt))
    want = sum(1 for _, _, site in sites if site == ab)
    check(n == want, f'A/B {ab}: {want} site(s), all of them above ({n})')
word = draw[draw.index('uint64_t FdlWordMake() {'):draw.index('inline uint64_t FdlWord() {')]
check('const bool round3 = DrawRound3KeepsOn();' in word, 'FdlWordMake: round3 is the key')
for name in ('kFwAliasedColour', 'kFwVsTextureKept'):
    check(len(re.findall(rf'Fw\(fw, {name}\)', draw)) >= 1, f'{name}: read by the fast path')

h = read('app/src/renut_engine/gpu/banjo_renut_tuning.h')
enum = h[h.index('kDsRound3Keeps,'):] if 'kDsRound3Keeps,' in h else ''
check(enum and enum.index('kDsCount,') > 0 and 'kDsCount' not in enum[:enum.index('kDsCount,')].replace('kDsRound3Keeps', ''),
      'tuning.h: kDsRound3Keeps right before kDsCount')
check('static_assert(kDsCount <= kDsTableOn);' in h, 'tuning.h: the table holds every switch')
check(h.count('RENUT_SWITCH_HOT(DrawRound3KeepsOn, kDsRound3Keeps)') == 1, 'tuning.h: DrawRound3KeepsOn declared once')
cpp = read('app/src/renut_engine/gpu/banjo_renut_tuning.cpp')
check(cpp.count('bool DrawRound3KeepsOn_slow_()') == 1 and 'REXCVAR_DEFINE_BOOL(renut_draw_round3_keeps, true' in cpp,
      'tuning.cpp: the key (true) and its fill, once')

# round 2's naming rule, for this round too
bad = []
for dirpath, _, names in os.walk(os.path.join(ROOT, 'app', 'src')):
    if os.path.relpath(dirpath, ROOT).replace('\\', '/').endswith('src/cpu/hot/sdk'):
        continue  # (tools/port_natives.py's files name the library they came from: port 907)
    for name in names:
        if not name.endswith(('.h', '.hpp', '.cpp', '.inl', '.inc')):
            continue
        path = os.path.join(dirpath, name)
        for n, line in enumerate(open(path, encoding='utf-8', errors='replace'), 1):
            code = line.split('//', 1)[0]
            for m in re.finditer(r'(?<![A-Za-z0-9])(pgr4_\w+|PGR4_\w+|Pgr4[A-Z]\w*)', code):
                bad.append(f'{os.path.relpath(path, ROOT)}:{n}: {m.group(1)}')
check(not bad, 'no pgr4-nx names in app/src:\n  ' + '\n  '.join(bad[:20]))

print('round3_keeps_test: %s' % ('OK' if failures == 0 else '%d FAILED' % failures))
sys.exit(1 if failures else 0)
