"""Game-code ideas 80 and 81 (tools/localize_native.py): the strict r1 proof read for the real calls (and an absent or
broken one read as proving nothing), the rule's guards (a direct call, no hook, not a member call), the busiest PGO
copies pinned to shard 0 behind their switch, and tools/post_codegen.py making the proof before the copies.

    python tools/tests/localize_batch1_test.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import localize_native as ln  # noqa: E402


def main():
    bad = []
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'r1_preserve.json')
        json.dump({'preserving': ['sub_82000000'], 'delta': {}, 'not': {}}, open(p, 'w'))
        ln.R1_PROOF, ln._r1_preserving = p, None
        if ln.r1_preserving() != frozenset({'sub_82000000'}):
            bad.append('the proof is not read')
        ln.R1_PROOF, ln._r1_preserving = os.path.join(d, 'missing.json'), None
        if ln.r1_preserving():
            bad.append('a missing proof proves something')
        open(p, 'w').write('{broken')
        ln.R1_PROOF, ln._r1_preserving = p, None
        if ln.r1_preserving():
            bad.append('a broken proof proves something')
    text = open(os.path.join(ROOT, 'tools', 'localize_native.py'), encoding='utf-8').read()
    if ("if R1_KEEP and not closed and b and 'r1' in in_regs and b in r1_preserving() and not hooks.replaced(b):"
            not in text):
        bad.append('the r1 rule lost a guard')
    if "shard = shards[0] if k_order < len(pinned) else min(shards, key=lambda s: s[0])" not in text or \
            "RENUT_LOCALIZE_PGO_SHARD" not in text:
        bad.append('the shard pinning')
    pc = open(os.path.join(ROOT, 'tools', 'post_codegen.py'), encoding='utf-8').read()
    early = pc.index("run(tool('r1_preserve.py'), '--gen', gen, '--out', os.path.join(ROOT, 'out', 'cpu_aggressive_proofs', 'strict')")
    if not early < pc.index("run(tool('localize_native.py'), '--gen', gen, '--list', '--bulk')"):
        bad.append('the proof is made after the copies')
    # Every indirect-call form tools/indirect_calls.py writes is a call to the copies (flushed before, reloaded after).
    # Game-code ideas 63 / 72 added REX_CALL_INDIRECT_FUNC_AT_NC, which CALL and ONLY_CALL missed at first (found
    # 2026-12-09 in sub_82288400's copy: its locals were not written to ctx before the tail call).
    ic = open(os.path.join(ROOT, 'tools', 'indirect_calls.py'), encoding='utf-8').read()
    import re
    forms = sorted(set(re.findall(r"'(REX_CALL_INDIRECT_FUNC\w*)'", ic)) |
                   {'REX_CALL_INDIRECT_FUNC', 'REX_CALL_INDIRECT_FUNC_AT', 'REX_CALL_INDIRECT_FUNC_AT_NC'})
    for form in forms:
        args = 'ctr.u32' if form == 'REX_CALL_INDIRECT_FUNC' else '0x82288400, 1000, ctr.u32'
        line = '\t\t%s(%s);' % (form, args)
        if not ln.CALL.search(line) or not ln.ONLY_CALL.match(line):
            bad.append('%s is not seen as a call' % form)
    # Game-code idea 95: the closures' PGO order is switchable and absent without a run (the text's order).
    ln.CLOSURE_PGO, ln._pgo_callee_activity = False, None
    if ln.pgo_callee_activity() != {}:
        bad.append('RENUT_LOCALIZE_CLOSURE_PGO=0 still orders the closures')
    ln.CLOSURE_PGO, ln._pgo_callee_activity = True, None
    saved = ln.PGO_DIR
    ln.PGO_DIR = os.path.join(ROOT, 'no-such-pgo-run')
    if ln.pgo_callee_activity() != {}:
        bad.append('a missing PGO run orders the closures')
    ln.PGO_DIR, ln._pgo_callee_activity = saved, None
    # Game-code idea 94's closure rule: a callee that is not a generated function is refused with its reason (the first
    # form read its record before the check and stopped the tool), a plain indirect call comes along, a promoted one
    # keeps M-25's rule.
    class Index:
        funcs = {'sub_82000000': {'unknown': 1, 'promoted': 0, 'special': [], 'lines': 10, 'callees': []},
                 'sub_82000100': {'unknown': 1, 'promoted': 1, 'special': [], 'lines': 10, 'callees': []}}

    class Hooks:
        def replaced(self, name):
            return False
    if ln.closed_tree(Index(), Hooks(), 'sub_8200FFFF', 1000, {}) != 'not a generated function':
        bad.append('a callee outside the tree is not refused with its reason')
    if ln.closed_tree(Index(), Hooks(), 'sub_82000000', 1000, {}) != ['sub_82000000']:
        bad.append('a plain indirect call keeps its function out of a closure (idea 94)')
    saved_101 = ln.PROMOTED_CALL_MEMBERS
    ln.PROMOTED_CALL_MEMBERS = False  # (idea 101 off: M-25's rule)
    if ln.PROMOTED_MEMBERS or isinstance(ln.closed_tree(Index(), Hooks(), 'sub_82000100', 1000, {}), list):
        bad.append('a promoted call no longer keeps its function out of a closure (M-25 parked)')
    ln.PROMOTED_CALL_MEMBERS = saved_101
    # Game-code idea 96: a listed kernel import inside a member's tree is a real call there, with its host code's reach;
    # another import still refuses the closure.
    Index.funcs['sub_82000200'] = {'unknown': 0, 'promoted': 0, 'special': [], 'lines': 10,
                                   'callees': ['__imp__RtlEnterCriticalSection']}
    Index.funcs['sub_82000300'] = {'unknown': 0, 'promoted': 0, 'special': [], 'lines': 10,
                                   'callees': ['__imp__sprintf']}
    if ln.closed_tree(Index(), Hooks(), 'sub_82000200', 1000, {}) != ['sub_82000200']:
        bad.append('a critical section call keeps its function out of a closure (idea 96)')
    if isinstance(ln.closed_tree(Index(), Hooks(), 'sub_82000300', 1000, {}), list):
        bad.append('an unlisted import no longer keeps its function out of a closure')
    if ln.import_reach('__imp__RtlEnterCriticalSection') != (('r3', 'r13'), ('r3',)) or \
            ln.import_reach('__imp__KeTlsSetValue') != (('r3', 'r4'), ('r3',)) or ln.import_reach('sub_82000000'):
        bad.append('the imports\' reach')
    # Game-code idea 97: a call of a pure D3D hook inside a member's tree is a real call there; another hooked function
    # still refuses the closure.
    class HookSet:
        def replaced(self, name):
            return name in ('sub_82000400', 'sub_82000500')
    Index.funcs['sub_82000600'] = {'unknown': 0, 'promoted': 0, 'special': [], 'lines': 10, 'callees': ['sub_82000400']}
    Index.funcs['sub_82000700'] = {'unknown': 0, 'promoted': 0, 'special': [], 'lines': 10, 'callees': ['sub_82000500']}
    Index.funcs['sub_82000400'] = Index.funcs['sub_82000500'] = {'unknown': 0, 'promoted': 0, 'special': [],
                                                                 'lines': 10, 'callees': []}
    saved_pure = ln._PURE_HOOK_REACH
    ln._PURE_HOOK_REACH = {'sub_82000400': (['r3', 'r4'], ['r3'])}
    if ln.closed_tree(Index(), HookSet(), 'sub_82000600', 1000, {}) != ['sub_82000600']:
        bad.append('a pure hook keeps its caller out of a closure (idea 97)')
    if isinstance(ln.closed_tree(Index(), HookSet(), 'sub_82000700', 1000, {}), list):
        bad.append('another hooked function no longer keeps its caller out of a closure')
    ln._PURE_HOOK_REACH = saved_pure
    # Game-code ideas 95 and 98 through closure_of: the busiest callee first, and one at least a quarter as busy as its
    # root brings a tree over the member cap (a quiet one does not).
    Index.funcs['sub_82001000'] = {'unknown': 0, 'promoted': 0, 'special': [], 'lines': 10,
                                   'callees': ['__imp__sub_82001100', '__imp__sub_82001200']}
    Index.funcs['sub_82001100'] = {'unknown': 0, 'promoted': 0, 'special': [], 'lines': 1500, 'callees': []}
    Index.funcs['sub_82001200'] = {'unknown': 0, 'promoted': 0, 'special': [], 'lines': 1500, 'callees': []}
    ln._pgo_callee_activity = {'sub_82001000': 100, 'sub_82001200': 60, 'sub_82001100': 1}
    saved_hmf, ln.HOT_MEMBER_FACTOR = ln.HOT_MEMBER_FACTOR, 4  # (idea 98 on for its rule; port 709: off by default)
    members, left = ln.closure_of(Index(), Hooks(), 'sub_82001000', 6000, 1200)
    if members != ['sub_82001000', 'sub_82001200'] or '__imp__sub_82001100' not in left:
        bad.append('closure_of with ideas 95 / 98: %s, %s' % (members, left))
    ln.HOT_MEMBER_FACTOR = 1  # off (the default): the busy callee's 1500-line tree stays out too
    members, left = ln.closure_of(Index(), Hooks(), 'sub_82001000', 6000, 1200)
    if members != ['sub_82001000'] or '__imp__sub_82001200' not in left:
        bad.append('closure_of with idea 98 off: %s, %s' % (members, left))
    ln.HOT_MEMBER_FACTOR = saved_hmf
    ln._pgo_callee_activity = None
    # Game-code idea 101 (off by default): with it on, a function with a promoted call joins a closure and the target it
    # calls only through promoted sites stays out of the tree (a real call).
    Index.funcs['sub_82002000'] = {'unknown': 1, 'promoted': 1, 'special': [], 'lines': 10,
                                   'callees': ['sub_82002100'], 'promoted_only': ['sub_82002100']}
    Index.funcs['sub_82002100'] = {'unknown': 0, 'promoted': 0, 'special': [], 'lines': 10, 'callees': []}
    if not ln.PROMOTED_CALL_MEMBERS:
        bad.append('idea 101 is off by default')
    ln.PROMOTED_CALL_MEMBERS = False
    if isinstance(ln.closed_tree(Index(), Hooks(), 'sub_82002000', 1000, {}), list):
        bad.append('a promoted call joins a closure with idea 101 off')
    ln.PROMOTED_CALL_MEMBERS = True
    if ln.closed_tree(Index(), Hooks(), 'sub_82002000', 1000, {}) != ['sub_82002000']:
        bad.append('idea 101: %s' % ln.closed_tree(Index(), Hooks(), 'sub_82002000', 1000, {}))
    ln.PROMOTED_CALL_MEMBERS = True
    # Game-code ideas 94 and the tail-call guard fix: their switches exist and are on by default.
    if not (ln.INDIRECT_MEMBERS and ln.TAIL_REFS):
        bad.append('idea 94 or the tail-call write-back fix is off by default')
    # Game-code idea 104: a member's temporary is left unloaded and not stored back only for a register the call site's
    # mask names (the callee's tree does not read it before writing it, nothing reads it after the call).
    f2 = 1 << 34  # (f2's bit: r0-31, then f0-31)
    if not ln.MEMBER_TEMPS_LIVE:
        bad.append('idea 104 is off by default')
    if ln.member_temp('f2', 'PPCRegister', True, f2) != ('PPCRegister t_f2; ', ''):
        bad.append('idea 104: a dead temporary is still loaded or stored: %s' % (ln.member_temp('f2', 'PPCRegister', True, f2),))
    if ln.member_temp('f3', 'PPCRegister', True, f2) != ('PPCRegister t_f3 = ctx.f3; ', 'ctx.f3 = t_f3; '):
        bad.append('idea 104: a register the mask does not name lost its load or store')
    if ln.member_temp('f2', 'PPCRegister', False, 0) != ('PPCRegister t_f2 = ctx.f2; ', ''):
        bad.append('idea 104: an unknown site changed a temporary')
    if ln.member_temp('xer', 'PPCXERRegister', True, ln.REG_ALL) != ('PPCXERRegister t_xer = ctx.xer; ', 'ctx.xer = t_xer; '):
        bad.append('idea 104: a register the masks do not hold was left unloaded')
    ln.MEMBER_TEMPS_LIVE = False
    if ln.member_temp('f2', 'PPCRegister', True, f2) != ('PPCRegister t_f2 = ctx.f2; ', 'ctx.f2 = t_f2; '):
        bad.append('idea 104: its switch does not turn it off')
    ln.MEMBER_TEMPS_LIVE = True
    # Game-code idea 106: port 121's call-site mask at closed calls (context-form members, hand natives) too, its
    # callee still matched against the site's.
    if not ln.CLOSED_CALL_LIVENESS:
        bad.append('idea 106 is off by default')
    if ("if (not closed or CLOSED_CALL_LIVENESS) and site is not None and written_name:" not in text or
            "row = site_row(int(fm.group(1), 16), int(mm.group(1), 16), site)" not in text):
        bad.append('idea 106 lost its condition or the callee match')
    # (the callee's match is site_row's since game-code idea 252: a site's row, or its second or third target's, and no other's)
    keep = ln._reg_liveness
    ln._reg_liveness = {'sites': {1: {7: (100, 5, 6)}}, 'extra': {(1, 7, 200): (200, 9, 10)}}
    if (ln.site_row(1, 100, 7), ln.site_row(1, 200, 7), ln.site_row(1, 300, 7), ln.site_row(1, 100, 8), ln.site_row(2, 100, 7)) != \
            ((100, 5, 6), (200, 9, 10), None, None, None):
        bad.append('idea 252: a call gets the masks of another')
    ln._reg_liveness = keep
    # Game-code idea 110: the added pure hooks are found in the hook sources (a missing one stops the tool), and every
    # pure hook's call hands over r1 (the original runs below ctx.r1 when Renut's renderer is off).
    ln._PURE_HOOK_REACH = None
    reach = ln.pure_hook_reach()
    if not ln.PURE_HOOKS_MORE or reach.get('sub_824DB5C8') != (['r1', 'r3'], ['r3']):
        bad.append('idea 110: D3DResource_Release %s' % (reach.get('sub_824DB5C8'),))
    if any('r1' not in m for m, _ in reach.values()):
        bad.append('idea 110: a pure hook without r1 in its hand-over')
    # Game-code idea 115: every typed Renut hook, not a raw or shared one, reaches its parameters, r1, r3 and f1.
    if not ln.PURE_HOOKS_ALL or reach.get('sub_824E0298') != (['f1', 'r1', 'r3'], ['r3', 'f1']):
        bad.append('idea 115: KickOff_hook %s' % (reach.get('sub_824E0298'),))
    import glob as _g
    src = '\n'.join(open(f, encoding='utf-8', errors='replace').read() for f in
                    _g.glob(os.path.join(ROOT, 'app', 'src', '**', '*.cpp'), recursive=True))
    raw = set(re.findall(r'\b(?:REX_HOOK_RAW|BANJO_RENUT_HOOK_RAW|BANJO_RENUT_HOOK_SHARED)\(\s*(sub_[0-9A-F]{8})', src))
    # (Idea 5332, 2026-12-27: a raw one only by its own text: raw_hook_reach, tools/tests/raw_hook_reach_test.py.)
    by_text = ln.raw_hook_reach(src)
    raw -= {k for k in raw if k in by_text and reach.get(k) == by_text[k]}
    if raw & set(reach) - {k for k, (m, c) in reach.items() if 'f1' not in m}:
        bad.append('idea 115: a raw or shared hook taken as typed: %s' % sorted(raw & set(reach))[:4])
    # Game-code idea 113: a register named only on unexecuted instructions stays in ctx; one a by-reference member called
    # on an executed line takes does not; r1 never; a file whose lines are not the function's gives no claim.
    numbered = [(10, '\tctx.r1.u64 = ctx.r1.u64 + 16;'), (11, '\tctx.r5.u64 = ctx.r3.u64;'),
                (12, '\tsub_82000500(ctx, base);'), (13, '\tctx.r7.u64 = 0;')]
    where = {10: ('sub_82000400', 0), 11: ('sub_82000400', 1), 12: ('sub_82000400', 2), 13: ('sub_82000400', 3)}
    regs = ['r1', 'r3', 'r5', 'r6', 'r7']
    got = ln.cold_registers('sub_82000400', numbered, regs, {0, 2}, {'sub_82000500': ['r6']}, where)
    if got != {'r3', 'r5', 'r7'}:
        bad.append('idea 113: cold %s' % sorted(got))
    if ln.cold_registers('sub_82000400', numbered, regs, {0}, {}, {10: ('sub_82000999', 0)}):
        bad.append('idea 113: a claim from lines that are not the function\'s')
    if not ln.COLD_REGS or "l = REG.sub(lambda m: m.group(0) if m.group(1) in cold else 'l_' + m.group(1), l)" not in text:
        bad.append('idea 113 is off or its statements still localize cold registers')
    # Game-code idea 116: an import the scanner reads reaches its reads, r1, r3 and f1; a variadic or context one does not.
    if not ln.IMPORTS_ALL or ln.import_reach('__imp__XamInputGetState') != (('f1', 'r1', 'r3', 'r4', 'r5'),
                                                                           ('f1', 'r3', 'r4', 'r5')):
        bad.append('idea 116: XamInputGetState %s' % (ln.import_reach('__imp__XamInputGetState'),))
    if ln.import_reach('__imp__sprintf') is not None or ln.import_reach('__imp__ExCreateThread') is not None:
        bad.append('idea 116: a variadic or thread-making import got a reach')
    # Game-code idea 117: functions without PGO activity take the counted run's entries times the median ratio.
    import types
    fake = types.ModuleType('pgo_activity')
    fake.activity = lambda d, g: ({'sub_A': 100, 'sub_B': 200, 'sub_C': 0}, None)
    saved = (sys.modules.get('pgo_activity'), ln._pgo_callee_activity, ln.CLOSURE_PGO, ln.PGO_DIR, ln.HOT_ENTRIES_JSON)
    with tempfile.TemporaryDirectory() as d:
        sys.modules['pgo_activity'] = fake
        ln._pgo_callee_activity, ln.CLOSURE_PGO, ln.PGO_DIR = None, True, d
        ln.HOT_ENTRIES_JSON = os.path.join(d, 'hot_entries.json')
        json.dump({'sub_A': 10, 'sub_B': 10, 'sub_C': 5, 'sub_D': 7}, open(ln.HOT_ENTRIES_JSON, 'w'))
        got = ln.pgo_callee_activity()
        if not ln.ACTIVITY_FILL or got != {'sub_A': 100, 'sub_B': 200, 'sub_C': 100, 'sub_D': 140}:
            bad.append('idea 117: %s' % got)
    if saved[0] is None:
        sys.modules.pop('pgo_activity', None)
    else:
        sys.modules['pgo_activity'] = saved[0]
    ln._pgo_callee_activity, ln.CLOSURE_PGO, ln.PGO_DIR, ln.HOT_ENTRIES_JSON = saved[1:]
    # Game-code idea 119: a member's call sites in its closure give the union of what is live after them; a site with no
    # row (or another callee's) makes it unknown.
    class FakeIndex:
        files = {'x.cpp': ['DEFINE_REX_FUNC(sub_82000800) {', '\t// bl 0x82000900', '\tsub_82000900(ctx, base);',
                           '\t// bl 0x82000A00', '\tsub_82000A00(ctx, base);', '\t// blr', '\treturn;', '}']}
        funcs = {'sub_82000800': {'file': 'x.cpp', 'at': (1, 7)}}

        def body(self, name):
            return [(3, '\tsub_82000900(ctx, base);'), (5, '\tsub_82000A00(ctx, base);'), (7, '\treturn;')]
    saved_rl = ln._reg_liveness
    ln._reg_liveness = {'sites': {0x82000800: {0: (0x82000900, 0, 0x8), 1: (0x82000B00, 0, 0x10)}}}
    got = ln.site_after_union(FakeIndex(), ['sub_82000800'], {'sub_82000800', 'sub_82000900', 'sub_82000A00'})
    ln._reg_liveness = saved_rl
    if got != {'sub_82000900': 0x8, 'sub_82000A00': None} or not ln.MEMBER_SITE_KEEP:
        bad.append('idea 119: %s' % got)
    # (pass 5's first run: a save helper member, __savevmx_N, has no address: unknown, no crash)
    FakeIndex.files['x.cpp'][4] = '\t__savevmx_123(ctx, base);'
    FakeIndex.body = lambda self, name: [(3, '\tsub_82000900(ctx, base);'), (5, '\t__savevmx_123(ctx, base);')]
    ln._reg_liveness = {'sites': {0x82000800: {0: (0x82000900, 0, 0x8), 1: (0x82000B00, 0, 0x10)}}}
    got = ln.site_after_union(FakeIndex(), ['sub_82000800'], {'sub_82000800', 'sub_82000900', '__savevmx_123'})
    ln._reg_liveness = saved_rl
    if got != {'sub_82000900': 0x8, '__savevmx_123': None}:
        bad.append('idea 119 with a helper member: %s' % got)
    # Game-code idea 122: a reference member whose tree reaches the unknown: after its call every register not among
    # its references is clean (handed over before, taken back after); its references' changes are dirty.
    lines = ['\tctx.r5.u64 = 1;', '\tctx.r6.u64 = 2;', '\tsub_82000900(ctx, base);', '\treturn;']
    mention_ = lambda l: [('refs', {'r6'}), ('refsctx', {'r6'})] if 'sub_82000900' in l else []
    dirty_, _, _ = ln.dirty_sets('sub_82000600', lines, mention_)
    if set(dirty_[3]) != {'r6'} or not ln.REFS_WITH_CTX:
        bad.append('idea 122: dirty after the call %s' % sorted(dirty_[3]))
    # Every reach a real call takes (listed imports, pure and typed hooks, the generalized imports): what it can change
    # is handed over too, else a register the callee does not write would be loaded back stale (2026-12-10).
    ln._PURE_HOOK_REACH = None
    reaches = [('import ' + k, v) for k, v in ln.IMPORT_REACH.items()]
    reaches += [('hook ' + k, v) for k, v in ln.pure_hook_reach().items()]
    ln.import_reach('__imp__KeTlsGetValue')
    reaches += [('import* ' + k, v) for k, v in (ln._IMPORTS_ALL_REACH or {}).items()]
    leaky = [k for k, (mention, change) in reaches if not set(change) <= set(mention)]
    if leaky or len(reaches) < 3000:
        bad.append('a reach takes back what it does not hand over: %s (%d reaches)' % (leaky[:5], len(reaches)))
    # Game-code idea 118: a shared exit writes back what every edge left dirty and what it writes itself; the edge that
    # changed r5 writes r5 back on its way in.
    lines = ['\tif (ctx.cr6.eq) goto loc_82000010;', '\tctx.r5.u64 = 1;', '\tgoto loc_82000010;', 'loc_82000010:',
             '\tctx.r3.u64 = 0;', '\treturn;']
    dirty_, writes_, _ = ln.dirty_sets('sub_82000600', lines, lambda l: [])
    at_ret, on_edge = ln.shared_returns(lines, dirty_, writes_, ln.dirty_sets.outs)
    if at_ret != {5: {'r3', 'cr6'}} or on_edge != {(2, 'loc_82000010'): {'r5'}}:
        bad.append('idea 118: %s %s' % (at_ret, on_edge))
    lines[4] = '\tsub_82000700(ctx, base);'  # (a call in the block: left alone)
    dirty_, writes_, _ = ln.dirty_sets('sub_82000600', lines, lambda l: [])
    if ln.shared_returns(lines, dirty_, writes_, ln.dirty_sets.outs) != ({}, {}):
        bad.append('idea 118: a block with a call was planned')
    if not ln.SHARED_RETURNS:
        bad.append('idea 118 is off by default')
    # Game-code idea 120: a join running straight into one call: its edges with their dirty sets (a goto from above and
    # the line before falling in); a goto from below, or two calls, gives no plan.
    lines = ['\tif (ctx.cr6.eq) goto loc_82000020;', '\tctx.r5.u64 = 1;', 'loc_82000020:', '\tsub_82000700(ctx, base);',
             '\treturn;']
    dirty_, writes_, _ = ln.dirty_sets('sub_82000600', lines, lambda l: [])
    plan = ln.call_joins(lines, dirty_, writes_, ln.dirty_sets.outs)
    want = {3: ('loc_82000020', [((0, 'loc_82000020'), frozenset({'cr6'})), ((1, None), frozenset({'cr6', 'r5'}))], set())}
    if plan != want or not ln.CALL_JOINS:
        bad.append('idea 120: %s' % plan)
    lines.append('\tgoto loc_82000020;')
    dirty_, writes_, _ = ln.dirty_sets('sub_82000600', lines, lambda l: [])
    if ln.call_joins(lines, dirty_, writes_, ln.dirty_sets.outs):
        bad.append('idea 120: a join with a goto from below was planned')
    # Game-code idea 123: a call of a member sharing the card run has no flush in front (its tree flushes at its own
    # sync points: fences and real calls, checked here by their rules).
    if ln.MEMBER_RUN_FLUSH or "if not MEMBER_RUN_FLUSH and flush:" not in text:
        bad.append('idea 123 is off or lost its rule')
    if 'REX_CARD_FLUSH' not in ln.atomic_stop('	REX_GUEST_LWSYNC();') and ln.ATOMICS and ln.CARD_FLUSH:
        bad.append('idea 123: a fence in a member no longer flushes the shared run')
    # Game-code idea 125: a by-reference member's dirty set starts from its callers' (dirty_sets' entry), the
    # functions callers first, and a member's real call stores only the references `here` holds.
    if not ln.MEMBER_ENTRY_DIRTY or "entry_dirty.setdefault(b_, set()).update((h_ & refs_b) | (refs_b - caller_regs))" not in text:
        bad.append('idea 125 is off or lost its entry rule')
    lines125 = ['\tctx.r3.u64 = 1;', '\tsub_82000000(ctx, base);', '\treturn;']
    d125, w125, _ = ln.dirty_sets('t', lines125, lambda l: [{'r3', 'r13'}] if 'sub_' in l else [], entry={'r13', 'r31'})
    if set(d125[0]) != {'r13', 'r31'} or set(d125[1]) != {'r3', 'r13', 'r31'} or set(d125[2]) != {'r31'}:
        bad.append('idea 125: dirty_sets with an entry set: %s' % [sorted(x) if x is not None else None for x in d125])
    # Game-code idea 127: busy members inlined (an inlining decision only), with its limits; port 709: off by default
    if ln.HOT_INLINE or ln.HOT_INLINE_MIN < 1 or ln.HOT_INLINE_SITES < 1 or ln.HOT_INLINE_FACTOR < 1 or             "hot_entries().get(m, 0) >= HOT_INLINE_MIN and calls_to[m] <= HOT_INLINE_SITES" not in text:
        bad.append('idea 127 is on by default or lost its rule')
    # Game-code idea 135: MMIO accesses in copies, the guard stopping (and the card run flushing) in front
    mm = ln.atomic_stop('	REX_MM_STORE_U32_C(r11.u32 + 20, l_r4.u32);')
    if not ln.MMIO_COPIES or not mm.startswith('	{ if (s.Open()) return; ') or (ln.CARD_FLUSH and 'REX_CARD_FLUSH' not in mm):
        bad.append('idea 135: an MMIO store is not stopped in front: %s' % mm)
    if not ln.MMIO_LINE.match('	ctx.r10.u64 = __builtin_bswap32(REX_MM_LOAD_U32(ctx.r7.u32));') or             ln.MMIO_LINE.match('	if (x) REX_MM_STORE_U32(a, b);'):
        bad.append('idea 135: the MMIO statement forms')
    if "'ppc_trap(' in l or 'REX_MM_' in l:" not in text:
        bad.append('idea 135: a callee tree with MMIO no longer counts as synchronising')
    # Game-code idea 136: a callee that calls its root back joins the closure; the call back stays a real call
    if not ln.CALL_BACK or "if b in member_set and not (CALL_BACK and b == members[0]):" not in text or             "elif root in tree and not CALL_BACK:" not in text:
        bad.append('idea 136 is off or lost its rules')
    # Game-code idea 137: a member's only call site inside a loop counts as two for idea 58's own locals
    if not ln.MEMBER_LOCALS_LOOPS or 'sites == 1 and in_loop_call(nm, b)' not in text:
        bad.append('idea 137 is off or lost its rule')
    # Game-code idea 138: a changed temporary dead after the call is loaded but not stored back
    bit5 = ln.reg_bit('r5')
    b138, a138 = ln.member_temp('r5', 'PPCRegister', True, 0, 0)
    if not ln.TEMP_DEAD_STORE or 'ctx.r5' not in b138 or a138:
        bad.append('idea 138: dead temporary stored back or not loaded: %r %r' % (b138, a138))
    b138, a138 = ln.member_temp('r5', 'PPCRegister', True, 0, 1 << bit5)
    if 'ctx.r5 = t_r5' not in a138:
        bad.append('idea 138: a live temporary lost its store back')
    b138, a138 = ln.member_temp('r5', 'PPCRegister', True, 0, None)
    if 'ctx.r5 = t_r5' not in a138:
        bad.append('idea 138: an unknown after mask lost the store back')
    # Game-code idea 140: imports that cannot synchronise need no card flush; the release sides still do
    if (not ln.NO_FLUSH_IMPORTS_ON or ln.syncing_import('\tr3 = __imp__KeTlsGetValue(ctx, base);') or
            not ln.syncing_import('\t__imp__RtlLeaveCriticalSection(ctx, base);') or
            not ln.syncing_import('\t__imp__sub_82000000(ctx, base);') or
            'RtlLeaveCriticalSection' in ln.NO_FLUSH_IMPORTS or 'KfReleaseSpinLock' in ln.NO_FLUSH_IMPORTS):
        bad.append('idea 140: the import flush rule')
    # Game-code idea 142: a busy callee may take a full closure up to HOT_CLOSURE_FACTOR times its budget
    # (port 709: off by default, as idea 98; idea 70's card mark inline unless RENUT_CARD_MARK_OUTLINE)
    if ln.HOT_CLOSURE_FACTOR > 1 or ln.HOT_MEMBER_FACTOR > 1 or \
            'total + size <= max_lines * HOT_CLOSURE_FACTOR' not in text:
        bad.append('idea 142 or 98 is on by default, or 142 lost its rule')
    cm = open(os.path.join(ROOT, 'app', 'CMakeLists.txt'), encoding='utf-8').read()
    hd = open(os.path.join(ROOT, 'app', 'src', 'cpu', 'banjo_hot_card_runs.h'), encoding='utf-8').read()
    if ('option(RENUT_CARD_MARK_OUTLINE' not in cm or 'add_compile_definitions(REX_CARD_MARK_COLD)' not in cm or
            '" OFF)' not in cm.split('option(RENUT_CARD_MARK_OUTLINE', 1)[1].split('\n', 1)[0] or
            '#if defined(REX_CARD_MARK_COLD)' not in hd):
        bad.append('port 709: idea 70\'s card mark is not inline by default')
    # The guard's skip set (b3poison's fix): every register dead after the root, each with a RegSkip bit.
    if not ln.GUARD_SKIP_ALL_DEAD or len(ln.GUARD_REGS) != 32 + 32 + 128 + 8 + 2:  # (+ xer: game-code idea 124)
        bad.append('the dead-register skip is off or its register list changed')
    ln.skip_literal(set(ln.GUARD_REGS))  # (stops the tool on a register without a bit)
    if "skip |= {r for r in GUARD_REGS if not root_keep(r)}" not in text:
        bad.append('the guard does not skip every dead register')
    # Game-code idea 111: the copies take the r1 proof made under the generated code's assumption, made before them.
    if not ln.R1_PROOF_ASSUMED.endswith(os.path.join('assumed_early', 'r1_preserve.json')):
        bad.append('idea 111: the assumed proof path')
    a_run = pc.find("'--out-indirect', os.path.join(ROOT, 'out', 'cpu_aggressive_proofs', 'assumed_early')]")
    if a_run < 0 or not a_run < pc.index("run(tool('localize_native.py'), '--gen', gen, '--list', '--bulk')"):
        bad.append('idea 111: the assumed proof is not made before the copies')
    if "'assumed_early', 'r1_preserve.json')]" not in pc:
        bad.append('idea 111: r1_same_returns does not take the assumed proof')
    if bad:
        sys.exit('FAIL: ' + '; '.join(bad))
    print('localize_batch1_test: OK')


if __name__ == '__main__':
    main()
