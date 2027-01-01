#!/usr/bin/env python3
"""renut-ultimate (port 655, pgr4-nx's card groups, renut_card_groups): every writer that zeroes a store card in a
build that turns the groups on also zeroes the card's group, and the groups stay off where one may not.

A group still 1 tells Renut that none of its 64 cards was written since it set the group: a card zeroed without its
group reads as clean, and a cached vertex or index copy is drawn stale. Checks, on the tree's text:
  - tools/store_cards.py's macros: the views-only rex_card_gen_ zeroes the group after the card on the Switch and
    defines REX_CARD_GROUPS there (and only there: the plain and census forms define none);
  - app/src/cpu/banjo_hot_prelude.h: with the card runs, rex_card_mark_ zeroes the group (both of its card stores),
    the compare-and-swap goes through rex_card_mark_ (it zeroed its card alone before port 655), and the all-pages
    forms (BLUR_CARD_RUN_ALL_PAGES, cards alone) are the ones banjo_hot_guest.cpp excludes;
  - app/src/cpu/banjo_hot_common.h: CardPage zeroes the group;
  - sdk/include/rex/system/xmemory.h: MarkStoreCardsAt zeroes the groups of the cards it wrote (the Switch);
  - app/src/cpu/banjo_hot_guest.cpp: g_banjo_card_groups needs REX_CARD_GROUPS, the views-only cards, no census, no
    all-pages forms, the Switch;
  - render/draw.cpp: CardGroupsOn needs g_banjo_card_groups;
  - no other card writer in app/src or sdk (a store of 0 through a card pointer or the card array).
  python tools/tests/card_groups_writers_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import store_cards  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


def read(rel):
    return open(os.path.join(ROOT, rel), encoding='utf-8').read().replace('\r\n', '\n')


def branch(text, start, end):
    """The text from the line starting with 'start' to the next line starting with 'end' (exclusive)."""
    i = text.index(start)
    j = text.index(end, i + len(start))
    return text[i:j]


GROUP_ASM = 'strb wzr, [%1]'

# --- tools/store_cards.py
m = store_cards.MACROS
views = branch(m, '#elif defined(REX_CARD_VIEWS_ONLY)', '#define REX_CARD(ea) rex_card_gen_')
check('#if defined(__SWITCH__)' in views and '#define REX_CARD_GROUPS 1' in views,
      'store_cards: REX_CARD_GROUPS is defined in the views-only branch on the Switch')
gen = views[views.index('rex_card_gen_'):]
check('*card = 0;' in gen and GROUP_ASM in gen and 'dmb ishst' in gen,
      'store_cards: rex_card_gen_ zeroes the group behind a store barrier after the card')
check(gen.index('*card = 0;') < gen.index(GROUP_ASM), 'store_cards: the card before its group')
check(m.count('#define REX_CARD_GROUPS') == 1, 'store_cards: REX_CARD_GROUPS defined in one place only')
census = branch(m, '#elif defined(REX_NX_CENSUS_ON)', '#elif defined(REX_CARD_VIEWS_ONLY)')
check('REX_CARD_GROUPS' not in census, 'store_cards: the census form (cards alone) defines no REX_CARD_GROUPS')

# --- app/src/cpu/banjo_hot_card_runs.h (the card runs, port 74; in their own header since game-code idea 4, included
# by banjo_hot_prelude.h and, with RENUT_HAND_CARD_RUNS, by banjo_hot_guest.cpp)
p = read('app/src/cpu/banjo_hot_card_runs.h')
check('#include "cpu/banjo_hot_card_runs.h"' in read('app/src/cpu/banjo_hot_prelude.h'),
      'prelude: includes the card runs\' header')
runs = branch(p, '#if !defined(BLUR_CARD_RUN_ALL_PAGES)', '#else\n#define REX_CARD_RUN_DECL [[maybe_unused]] u32 rex_card_run = 0xFFFFFu;')
mark = runs[runs.index('rex_card_mark_(uint8_t* base, u32 page)'):runs.index('#define REX_CARD_RUN_DECL')]
check(mark.count(GROUP_ASM) == 2, 'card runs: ssasr-nx\'s asm form and the plain form of rex_card_mark_ zero the group '
      '(%d)' % mark.count(GROUP_ASM))
cas =re.search(r'#define REX_GUEST_CAS_C\(ea, p, e, d\) \\\n(.*)\n', runs)
check(cas is not None and 'rex_card_mark_(base' in cas.group(1) and '= 0' not in cas.group(1),
      'prelude: the card runs\' compare-and-swap marks through rex_card_mark_ (with its group)')
check('extern "C" unsigned char rex_card_groups[];' in p, 'card runs: declares the groups itself (an older renut_pch.h '
      'does not)')
allp = p[p.index('#define REX_CARD_RUN_DECL [[maybe_unused]] u32 rex_card_run = 0xFFFFFu;'):]
check('rex_card_groups' not in allp[:allp.index('#endif\n#endif')],
      'card runs: the all-pages forms write cards alone (so banjo_hot_guest.cpp must exclude them)')

# --- app/src/cpu/banjo_hot_guest.cpp: the hand-picked copies take the runs (game-code idea 4) only through that header,
# only with RENUT_HAND_CARD_RUNS, which CMake sets only with SASRT_HOT_CARD_RUNS
gh = read('app/src/cpu/banjo_hot_guest.cpp')
hand = re.search(r'#if defined\(RENUT_HAND_CARD_RUNS\)\n(.*?)\n#endif\n#include "hot/banjo_hot_all.h"', gh, re.S)
check(hand is not None and '#include "cpu/banjo_hot_card_runs.h"' in hand.group(1),
      'banjo_hot_guest.cpp: the card runs\' header right before the copies, under RENUT_HAND_CARD_RUNS')
cm = read('app/CMakeLists.txt')
check(re.search(r'if\(SASRT_HOT_CARD_RUNS AND RENUT_HAND_CARD_RUNS\)\n\s+set_property\(SOURCE src/cpu/banjo_hot_guest\.cpp '
                r'APPEND PROPERTY COMPILE_DEFINITIONS RENUT_HAND_CARD_RUNS\)', cm) is not None,
      'CMakeLists.txt: RENUT_HAND_CARD_RUNS only with SASRT_HOT_CARD_RUNS, for banjo_hot_guest.cpp')

# --- app/src/cpu/banjo_hot_common.h
c = read('app/src/cpu/banjo_hot_common.h')
cp = c[c.index('inline void CardPage(uint8_t* base, uint32_t page)'):]
cp = cp[:cp.index('\n}\n')]
check('*card = 0;' in cp and GROUP_ASM in cp, 'hot_common: CardPage zeroes the group after the card')

# --- sdk/include/rex/system/xmemory.h
x = read('sdk/include/rex/system/xmemory.h')
ms = x[x.index('inline void MarkStoreCardsAt('):]
ms = ms[:ms.index('\n}\n')]
check('MarkCardGroupsAfterCards(' in ms and '#if REX_PLATFORM_SWITCH' in ms,
      'xmemory.h: MarkStoreCardsAt zeroes the groups of the cards it wrote on the Switch')
mg = x[x.index('inline void MarkCardGroupsAfterCards('):]
mg = mg[:mg.index('\n}\n')]
check('dmb ishst' in mg and 'rex_card_groups[g] = 0' in mg, 'xmemory.h: the groups after a store barrier')

# --- app/src/cpu/banjo_hot_guest.cpp
g = read('app/src/cpu/banjo_hot_guest.cpp')
cond = re.search(r'#if (defined\(REX_CARD\)[^\n]*(?:\\\n[^\n]*)*)\nextern "C" const bool g_banjo_card_groups = true;', g)
check(cond is not None, 'banjo_hot_guest.cpp: g_banjo_card_groups is set under one condition')
if cond:
    want = ['defined(REX_CARD_GROUPS)', 'defined(REX_CARD_VIEWS_ONLY)', '!defined(REX_STORE_CARDS_OFF)',
            '!defined(REX_NX_CENSUS_ON)', '!defined(BLUR_CARD_RUN_ALL_PAGES)', 'defined(__SWITCH__)']
    for w in want:
        check(w in cond.group(1), 'banjo_hot_guest.cpp: g_banjo_card_groups needs ' + w)

# --- render/draw.cpp
d = read('app/src/renut_engine/gpu/render/draw.cpp')
# (Port 658, pgr4-nx's inlining pass: a hot table switch, its answer filled by CardGroupsOn_slow_.)
check(re.search(r'RENUT_SWITCH_HOT\(CardGroupsOn, ::banjo::renut_gpu::kDsCardGroups\)', d) is not None,
      'draw.cpp: CardGroupsOn is the table switch kDsCardGroups')
on = d[d.index('bool CardGroupsOn_slow_()'):]
on = on[:on.index('\n}\n')]
check('g_banjo_card_groups' in on, 'draw.cpp: CardGroupsOn (its fill) needs g_banjo_card_groups')

# --- no other card writer
known = {
    os.path.normpath('app/src/cpu/banjo_hot_prelude.h'),
    os.path.normpath('app/src/cpu/banjo_hot_card_runs.h'),
    os.path.normpath('app/src/cpu/banjo_hot_common.h'),
    os.path.normpath('sdk/include/rex/system/xmemory.h'),
}
writer = re.compile(r'(?:\*\s*card\s*=\s*0\b|\bcards\s*\[[^\]]+\]\s*=\s*0\b|g_store_cards\s*\[[^\]]+\]\s*=\s*0\b|'
                    r'\(base\s*\+\s*[^;]*>>\s*12\)\)\s*=\s*0\b|\bbase_?\s*\[[^\]]*>>\s*12\s*\]\s*=\s*0\b|memset\([^;]*(?:g_store_cards|cards)\b)')
# Port 1052 (tekken6-nx F7, 2026-12-26): `base[ea >> 12] = 0;`, a hand native's own mark without the card's group: the renderer kept the
# old vertices (Switch only). MarkCardGroupsAfterCards (xmemory.h) is what follows a card marked by hand.
for form in ('base[ea >> 12] = 0;', 'base_[(at + 16) >> 12] = 0;', '*card = 0;', '(base + (ea >> 12)) = 0;'):
    if form[0] != '(':
        check(writer.search(form) is not None, 'the search finds ' + form)
check(writer.search('x = base[ea >> 12];') is None and writer.search('base[ea >> 12] == 0') is None, 'and no read of a card')
others = []
for top in ('app/src', 'sdk/src', 'sdk/include'):
    for dirpath, _, names in os.walk(os.path.join(ROOT, top)):
        for name in names:
            if not name.endswith(('.h', '.hpp', '.cpp', '.inl')):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.normpath(os.path.relpath(path, ROOT))
            if rel in known:
                continue
            try:
                text = open(path, encoding='utf-8', errors='replace').read()
            except OSError:
                continue
            for n, line in enumerate(text.splitlines(), 1):
                code = line.split('//', 1)[0]
                if writer.search(code):
                    others.append('%s:%d: %s' % (rel, n, line.strip()[:120]))
check(not others, 'no other card writer in app/src or sdk:\n  ' + '\n  '.join(others))

print('card_groups_writers_test: %s' % ('OK' if failures == 0 else '%d FAILED' % failures))
sys.exit(1 if failures else 0)
