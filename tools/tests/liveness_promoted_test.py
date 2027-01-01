"""Game-code idea 66 (tools/reg_liveness.py): a promoted target keeps the exit bound of a function entered through a
pointer, and only because the later targets of a multi-target promotion are call sites of this analysis (their
callers' after-sets reach them); the switch is there.

    python tools/tests/liveness_promoted_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    text = open(os.path.join(ROOT, 'tools', 'reg_liveness.py'), encoding='utf-8').read()
    lds = open(os.path.join(ROOT, 'tools', 'leaf_dead_stores.py'), encoding='utf-8').read()
    if not re.search(r"POINTER_REASONS \+= \('promoted target',\)", text):
        sys.exit('FAIL: promoted targets are not a pointer reason')
    if "RENUT_LIVENESS_PROMOTED_POINTER" not in text:
        sys.exit('FAIL: no switch')
    # the premise: the later targets are call sites here, and leaf_dead_stores.py names the reason this way
    if not re.search(r'for t, kn in node\.extra:', text) or 'further targets of multi-target promoted calls' not in text:
        sys.exit('FAIL: the later targets of a promotion are no longer call sites: the exit bound would miss callers')
    if "taken[int(t, 16)].add('promoted target')" not in lds:
        sys.exit('FAIL: leaf_dead_stores.py no longer names promoted targets this way')
    # the exit bound applies only to pointer-only functions; since game-code idea 133 a name in the app's own sources (a
    # hook's original, a function host code calls) counts as a pointer reason too (host callers follow the convention on
    # return), while the copies' known-call rule keeps the strict reasons
    if not re.search(r"return all\(r in POINTER_REASONS or \(HOOK_EXIT and r\.startswith\('named in app/src/'\)\)", text):
        sys.exit('FAIL: pointer_only changed')
    if not re.search(r"all\(r in POINTER_REASONS for r in taken\.get\(addr, \(\)\)\)\}  # \(strict", text):
        sys.exit('FAIL: the copies no longer use the strict pointer reasons')
    print('liveness_promoted_test: OK')


if __name__ == '__main__':
    main()
