"""Port 833 (pes13-nx): tools/localize_native.py reads the final tree's store-card runs (gen_card_runs.py, idea 16) as
the code they wrap: `{ REX_CARD_FLUSH_G(); <statement> }` is the statement, the run's own mark lines are no code, and
RENUT_LOCALIZE_CARD_RUNS=0 leaves the lines as they are.

    python tools/tests/localize_card_runs_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_card_runs as gc  # noqa: E402
import localize_native as ln  # noqa: E402


def main():
    bad = []
    wrapped = '\t' + gc.WRAP_OPEN + 'return sub_82000010(ctx, base);' + ' }'
    plain = '\treturn sub_82000010(ctx, base);'
    mark = '\tREX_CARD_FLUSH_G();' + gc.MARK
    two = '\tif (c) ' + gc.WRAP_OPEN + 'sub_82000020(ctx, base);' + ' } else ' + gc.WRAP_OPEN + 'sub_82000030(ctx, base);' + ' }'
    lines = ['\tctx.r3.u64 = 1;', mark, wrapped]
    kept = [ln.plain_calls(l) for l in lines if ln.card_run_line(l) is not None]
    if kept != ['\tctx.r3.u64 = 1;', plain]:
        bad.append('the wrap or the mark line is not taken back: %r' % kept)
    if ln.plain_calls(two) != '\tif (c) sub_82000020(ctx, base); else sub_82000030(ctx, base);':
        bad.append('two wraps on a line: %r' % ln.plain_calls(two))
    if gc.restore([wrapped]) != [plain]:
        bad.append('gen_card_runs.restore disagrees')
    # An unreadable wrap is left as it is, no exception.
    broken = '\t' + gc.WRAP_OPEN + 'return sub_82000010(ctx, base);'
    if ln.plain_calls(broken) != broken:
        bad.append('an unreadable wrap changed: %r' % ln.plain_calls(broken))
    # The key off: everything as it is.
    ln.CARD_RUNS_RESTORE = False
    try:
        if ln.plain_calls(wrapped) != wrapped or ln.card_run_line(mark) != mark:
            bad.append('the key off still changes lines')
    finally:
        ln.CARD_RUNS_RESTORE = True
    if ln.INDEX_FORMAT < 15:
        bad.append('the cached index is not rebuilt')
    for b in bad:
        print('FAIL:', b)
    print('localize_card_runs_test:', 'FAILED' if bad else 'ok')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
