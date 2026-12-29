#!/usr/bin/env python3
"""Port 913 (evil_within-nx dbd9f88a): renut_fetch_lead_guard (default true).
Source checks plus a model of the rule: the lead is taken when the buffer's guest address is >= 256 and either the 256 bytes
before it are in its own page (address & 0xFFF >= 256) or the memory there is readable.
Run: python tools/tests/peers_tew_913_fetch_lead_guard_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
s = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/render/draw.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
fails = 0


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


check('REXCVAR_DEFINE_BOOL(renut_fetch_lead_guard, true, "Renut"' in s, 'key default true, kInitOnly')
check('static bool GuestBytesReadable(const u8 *p, size_t len, bool memo);' in s, 'forward declaration')
i = s.index('static const bool lead_guard')
blk = s[i:i + 450]
check('!lead_guard ||' in blk and '(guest & 0xFFFu) >= kFetchLeadBytes' in blk and 'GuestBytesReadable(c.src - kFetchLeadBytes, kFetchLeadBytes, true)' in blk,
      'condition in one place')
check(s.index('static bool GuestBytesReadable(const u8 *p, size_t len, bool memo);') < s.index('static bool GuestBytesReadable(const u8 *p, size_t len, bool memo = true)'),
      'declared before the definition')


def takes_lead(guest, size, readable, guard=True, max_copy=1 << 20):
    if not (guest >= 256 and size + 256 <= max_copy):
        return False
    return (not guard) or (guest & 0xFFF) >= 256 or readable


check(takes_lead(0x1000_0100, 64, False), 'same page: taken whatever the check says')
check(not takes_lead(0x1000_0040, 64, False), 'page start, page before unreadable: not taken')
check(takes_lead(0x1000_0040, 64, True), 'page start, readable: taken')
check(takes_lead(0x1000_0040, 64, False, guard=False), 'key off: as before')
check(not takes_lead(0x80, 64, True), 'below 256: never')
if not fails:
    print('peers_tew_913_fetch_lead_guard_test: ok')
sys.exit(1 if fails else 0)
