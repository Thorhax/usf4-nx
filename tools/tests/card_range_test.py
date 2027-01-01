"""Game-code idea 55 (2026-12-09; docs/game-code-ideas.md): the card mark's page test with "no run" as page 0
(app/src/cpu/banjo_hot_card_runs.h, rex_card_page_read_) marks the same pages as the form it replaced, over every
20-bit page, and never the "no run" page; the header holds both forms and the switch. Game-code idea 65: the card
group store through base and index (no "m" operand) in the copies, the hand natives and the generated tree, each with
the old form behind REX_CARD_GROUP_PLAIN_ASM.

    python tools/tests/card_range_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HEADER = os.path.join(ROOT, 'app', 'src', 'cpu', 'banjo_hot_card_runs.h')
M = 0xFFFFFFFF


def plain(page):
    return ((page - 0x9FFFF) & M) <= 0x60000 or ((page - 0x7EFFF) & M) <= 0x1000


def one_compare(page):
    return page > 0x9FFFE or ((page - 0x7EFFF) & M) <= 0x1000


def main():
    bad = [p for p in range(1 << 20) if plain(p) != one_compare(p)]
    if bad:
        sys.exit('FAIL: %d pages differ, first %05X' % (len(bad), bad[0]))
    if one_compare(0):
        sys.exit('FAIL: the "no run" page 0 would be marked')
    if plain(0):
        sys.exit('FAIL: page 0 was read before too?')
    text = open(HEADER, encoding='utf-8').read()
    need = [r'#define REX_CARD_NO_RUN 0u', r'page > 0x9FFFEu \|\| page - 0x7EFFFu <= 0x1000u',
            r'#define REX_CARD_NO_RUN 0x100000u', r'REX_CARD_RANGE_PLAIN',
            r'rex_card_run = REX_CARD_NO_RUN', r'u32 rex_card_run = REX_CARD_NO_RUN']
    for n in need:
        if not re.search(n, text):
            sys.exit('FAIL: %s not in %s' % (n, HEADER))
    cards = open(os.path.join(ROOT, 'tools', 'store_cards.py'), encoding='utf-8').read()
    if 'if (page > 0x9FFFEu || page - 0x7EFFFu <= 0x1000u) {' not in cards or 'REX_CARD_RANGE_PLAIN' not in cards:
        sys.exit('FAIL: tools/store_cards.py has not the generated tree\'s form')
    if re.search(r'rex_card_run = 0x100000u', text):
        sys.exit('FAIL: a run still set to 0x100000u')
    for rel in ('app/src/cpu/banjo_hot_card_runs.h', 'app/src/cpu/banjo_hot_common.h', 'tools/store_cards.py'):
        t = open(os.path.join(ROOT, *rel.split('/')), encoding='utf-8').read()
        new = re.search(r'#if defined\(__SWITCH__\) && !defined\(REX_CARD_GROUP_PLAIN_ASM\).*?volatile u(?:int8_t|8)\*\)card = 0;'
                        r'.*?strb wzr, \[%0, %1\].*?#else.*?\*card = 0;.*?"m"\(\*card\)', t, re.S)
        if not new:
            sys.exit('FAIL: %s has not the form of idea 65 with the old one behind REX_CARD_GROUP_PLAIN_ASM' % rel)
    print('OK: the same pages over 2^20, page 0 never marked, both forms in the header; idea 65 in three places')


if __name__ == '__main__':
    main()
