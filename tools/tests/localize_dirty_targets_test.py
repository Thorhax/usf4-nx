#!/usr/bin/env python3
"""Port 1035 (Enslaved-NX's finding, reworked): what a promoted call line with several targets leaves clean in
tools/localize_native.py's dirty_sets(): only what every target stored.
  python tools/tests/localize_dirty_targets_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import localize_native as ln  # noqa: E402

bad = []


def check(what, ok, seen=''):
    print('%-88s %s' % (what, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(what)


ALL = ln.ALL
PROMOTED = ('\tif (REX_PROMOTED_IS(ctr.u32, 0x82000100u)) [[likely]] { REX_PROMOTED_CALL(0x82000100, sub_82000100); '
            'sub_82000100(ctx, base); } else { REX_CALL_INDIRECT_FUNC_AT(0x82000000, 0, ctr.u32); }')
PLAIN = '\tsub_82000100(ctx, base);'
# A member with a rest: it changes r3, takes r3 and r4 by reference, and its call stores every other dirty register.
REST = [('refs', {'r3'}), ('refsctx', {'r3', 'r4'})]
OTHER_REST = [('refs', {'r5'}), ('refsctx', {'r5', 'r24'})]
REFS = [('refs', {'r5'})]
DIRTY = frozenset({'r3', 'r4', 'r24', 'r26'})


def after(call, mentions):
    """What is dirty after `call`, with DIRTY dirty in front of it."""
    lines = ['\tr3.u64 = 1;', call, '\treturn;']
    dirty, _, _ = ln.dirty_sets('sub_82000000', lines, lambda l: mentions if l == call else [], entry=DIRTY)
    return set(dirty[2])


check('one target with a rest: only its references stay dirty', after(PLAIN, REST) == {'r3', 'r4'}, after(PLAIN, REST))
check('beside the indirect fallback, which stores everything: the same', after(PROMOTED, REST + [ALL]) == {'r3', 'r4'},
      after(PROMOTED, REST + [ALL]))
check('beside a member that stores nothing: everything stays dirty',
      after(PROMOTED, REST + REFS + [ALL]) == DIRTY | {'r5'}, after(PROMOTED, REST + REFS + [ALL]))
check('the same the other way round', after(PROMOTED, REFS + REST + [ALL]) == DIRTY | {'r5'}, after(PROMOTED, REFS + REST + [ALL]))
check('beside a real call that hands r24 over: r26 stays dirty', after(PROMOTED, REST + [{'r3', 'r24'}, ALL]) == {'r3', 'r4', 'r26'},
      after(PROMOTED, REST + [{'r3', 'r24'}, ALL]))
check('two members with a rest: what both store', after(PROMOTED, REST + OTHER_REST + [ALL]) == {'r3', 'r4', 'r5', 'r24'},
      after(PROMOTED, REST + OTHER_REST + [ALL]))
maybe = '\tif (cr6.eq) { sub_82000100(ctx, base); return; }'
check('a call behind a condition of its own stores nothing for the other path', after(maybe, REST) == DIRTY, after(maybe, REST))
check('lines without such a member are untouched: a real call', after(PLAIN, [{'r24'}]) == {'r3', 'r4', 'r26'}, after(PLAIN, [{'r24'}]))
check('... and a member that stores nothing', after(PROMOTED, REFS + [ALL]) == DIRTY | {'r5'}, after(PROMOTED, REFS + [ALL]))

ln.DIRTY_TARGETS = False
check('RENUT_LOCALIZE_DIRTY_TARGETS=0: the old rule, which lost r24 and r26', after(PROMOTED, REST + REFS + [ALL]) == {'r3', 'r4', 'r5'},
      after(PROMOTED, REST + REFS + [ALL]))
check('... and the old rule where it was right', after(PROMOTED, REST + [ALL]) == {'r3', 'r4'})
ln.DIRTY_TARGETS = True

print('localize_dirty_targets_test: %s' % ('ok' if not bad else '%d FAILED' % len(bad)))
sys.exit(1 if bad else 0)
