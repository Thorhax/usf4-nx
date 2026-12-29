#!/usr/bin/env python3
"""renut-ultimate (2026-12-10, game-code idea 134): tools/dead_ctx_defs.py takes an import's reads from
tools/reg_liveness.py (import_use, context_import) instead of ABI_IN and its own name pattern; an import import_reads.py
does not know keeps ABI_IN. Run: python tools/tests/dead_ctx_import_reads_test.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import dead_ctx_defs as d  # noqa: E402
import leaf_dead_stores as lds  # noqa: E402


def main():
    bad = []
    if not d.IMPORT_READS:
        sys.exit('FAIL: idea 134 is off by default (BANJO_DEAD_DEFS_IMPORT_READS=0 here?)')
    m = d.import_in(['__imp__KeRaiseIrqlToDpcLevel'])
    if m & lds.R(4) or m & lds.R(10) or m & lds.F(1) or not m & lds.R(13):
        bad.append('KeRaiseIrqlToDpcLevel reads %x' % m)
    if d.context_export('__imp__KeRaiseIrqlToDpcLevel') or not d.context_export('__imp__RtlCaptureContext') or \
            not d.context_export('__imp__RtlUnwind'):
        bad.append('the context test')
    if d.import_in(['__imp__sprintf']) != d.ABI_IN or d.import_in(['__imp__no_such_import_x']) != d.ABI_IN:
        bad.append('an unknown or variadic import lost ABI_IN')
    w = d.import_in(['__imp__KeWaitForSingleObject'])
    if not w & lds.R(31) or not w & lds.R(5):
        bad.append('an alertable wait lost its arguments or the non-volatile registers')
    if bad:
        sys.exit('FAIL:\n  ' + '\n  '.join(bad))
    print('dead_ctx_import_reads_test: OK')


if __name__ == '__main__':
    main()
