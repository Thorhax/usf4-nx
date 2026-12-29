"""Game-code idea 89 (tools/reg_liveness.py, tools/localize_native.py): the CR fields and CTR in the whole-program
liveness. The instruction table (compares, record forms, conditional branches and returns, bdnz, bctr, mtctr, the CR
logic and move forms), the exit bound for a function entered through a pointer, the copies' register bits and their
switch.

    python tools/tests/liveness_cr_ctr_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import reg_liveness as rl  # noqa: E402
import localize_native as ln  # noqa: E402

CASES = [  # (mnemonic, operands, written, read): CR fields and CTR only
    ('cmplwi', 'cr6,r11,0', ['cr6'], []),
    ('cmpwi', 'r3,0', ['cr0'], []),
    ('fcmpu', 'cr1,f0,f1', ['cr1'], []),
    ('add.', 'r3,r4,r5', ['cr0'], []),
    ('fadd.', 'f1,f2,f3', ['cr1'], []),
    ('vcmpequw.', 'v0,v1,v2', ['cr6'], []),
    ('stwcx.', 'r3,0,r4', ['cr0'], []),
    ('beq', 'cr6,0x82280000', [], ['cr6']),
    ('bne+', '0x82280000', [], ['cr0']),
    ('bgelr', 'cr7', [], ['cr7']),
    ('beqlr', '', [], ['cr0']),
    ('bnectr', 'cr6', [], ['cr6', 'ctr']),
    ('bdnz', '0x82280000', ['ctr'], ['ctr']),
    ('bdnzf', '4*cr6+eq,0x82280000', ['ctr'], ['cr6', 'ctr']),
    ('bctr', '', [], ['ctr']),
    ('bctrl', '', [], ['ctr']),
    ('mtctr', 'r11', ['ctr'], []),
    ('mfctr', 'r12', [], ['ctr']),
    ('mfocrf', 'r12,2', [], ['cr6']),
    ('mfcr', 'r12', [], ['cr%d' % n for n in range(8)]),
    ('mtcr', 'r12', ['cr%d' % n for n in range(8)], []),
    ('mtcrf', '0x38,r12', ['cr2', 'cr3', 'cr4'], []),
    ('mcrf', 'cr2,cr6', ['cr2'], ['cr6']),
    ('cror', '4*cr6+eq,lt,4*cr6+eq', [], ['cr0', 'cr6']),
    ('bc', '12,26,0x82280000', [], ['cr%d' % n for n in range(8)] + ['ctr']),
    ('blr', '', [], []),
    ('bl', '0x82280000', [], []),
    ('add', 'r3,r4,r5', [], []),
    ('lwz', 'r3,0(r4)', [], []),
]


def names(mask):
    return rl.reg_names(mask >> 192 << 192)


def main():
    bad = []
    if not rl.CR_CTR or rl.NBITS != (202 if rl.XER_LIVE else 201) or not rl.XER_LIVE:  # (202: game-code idea 124)
        sys.exit('FAIL: idea 89 or 124 is off by default (RENUT_LIVENESS_CR_CTR / _XER set to 0 here?)')
    for mn, ops, want_w, want_r in CASES:
        w, r = rl.defuse(mn, ops)
        if names(w) != want_w or names(r) != want_r:
            bad.append('%s %s: wrote %s read %s' % (mn, ops, names(w), names(r)))
    # an instruction the general table does not know still reads every register, the new bits included
    w, r = rl.defuse('frobnicate', 'r3')
    if r != rl.ALL:
        bad.append('an unknown instruction does not read everything')
    # the exit bound of a function entered through a pointer: the volatile fields and CTR dead, cr2-cr4 live
    if names(rl.EXIT_DEAD) != ['cr0', 'cr1', 'cr5', 'cr6', 'cr7', 'ctr'] + (['xer'] if rl.XER else []):
        bad.append('exit bound: %s' % names(rl.EXIT_DEAD))
    # the copies: their names map to the analysis's bits (and back), XER stays outside; only from an analysis that
    # wrote those bits (a 192-bit mask would read as every field dead)
    ln._reg_liveness = {'live_out': {}, 'sites': {}, 'indirect': {}, 'exit_abi': set(), 'cr_ctr': False}
    if ln.reg_bit('cr6') is not None:
        bad.append('cr6 mapped for an analysis without the CR fields')
    ln._reg_liveness['cr_ctr'] = True
    for reg, bit in (('cr0', 192), ('cr6', 198), ('cr7', 199), ('ctr', 200), ('xer', None), ('lr', None)):
        if ln.reg_bit(reg) != bit:
            bad.append('reg_bit(%s) = %s' % (reg, ln.reg_bit(reg)))
    # (game-code idea 124: xer has bit 201 only from an analysis that checked its SO constant)
    ln._reg_liveness['xer'] = True
    if ln.reg_bit('xer') != 201:
        bad.append('idea 124: reg_bit(xer) = %s' % ln.reg_bit('xer'))
    ln._reg_liveness['xer'] = False
    if ln.REG_ALL != rl.ALL:
        bad.append('localize_native.REG_ALL is not the analysis\'s ALL')
    ln.CR_CTR_LIVE = False
    if ln.reg_bit('cr6') is not None:
        bad.append('RENUT_LOCALIZE_CR_CTR=0 still maps cr6')
    ln.CR_CTR_LIVE = True
    # game-code idea 91: the indirect-call assumption settles on what no pointer-reached function reads on entry
    def node(use, indirect=False):
        n = rl.NodeX(use, 0)
        n.indirect = indirect
        if indirect:
            n.own = use
            n.use = use | rl.INDIRECT_USE
        return n

    parsed = {1: [node(rl.CR(6))],                      # P reads cr6 itself on entry (an mfocrf, say)
              2: [node(rl.CTR, indirect=True)],         # Q starts with an indirect call (it reads its own ctr)
              3: [node(rl.CR(0))]}                      # R reads cr0, but no pointer reaches it

    def fake_ue():
        out = {}
        for a, ns in parsed.items():
            m = 0
            for n in ns:
                m |= n.use
            out[a] = m
        return out

    held, _, rounds = rl.settle_indirect_assumption(parsed, {1: ('data word',), 2: ('data word',)}, fake_ue,
                                                   rl.CR_CTR_VOLATILE)
    # P's cr6 leaves; Q's own ctr read (its bctrl) is a read on entry too, so ctr leaves; R is reached by no pointer
    if names(held) != ['cr0', 'cr1', 'cr5', 'cr7'] + (['xer'] if rl.XER else []):  # (xer: game-code idea 124)
        bad.append('idea 91 settled on %s (rounds %d)' % (names(held), rounds))
    # game-code idea 124: XER by its carry bit; its summary-overflow bit never set in the tree
    if rl.XER:
        for mn, ops, want_w, want_r in (('srawi', ['r11', 'r10', '2'], True, False),
                                         ('srawi.', ['r11', 'r10', '2'], True, False),
                                         ('addic.', ['r3', 'r3', '-1'], True, False),
                                         ('subfic', ['r9', 'r9', '0'], True, False),
                                         ('addze', ['r3', 'r3'], True, True),
                                         ('subfe', ['r9', 'r9', 'r9'], True, True),
                                         ('mtxer', ['r6'], True, False),
                                         ('mcrxr', ['cr0'], False, True),
                                         ('cmpwi', ['cr6', 'r3', '0'], False, False),
                                         ('add.', ['r3', 'r3', 'r4'], False, False),
                                         ('subf', ['r3', 'r3', 'r4'], False, False)):
            w, r = rl.cr_ctr_defuse(mn, ops)
            if bool(w & rl.XER) != want_w or bool(r & rl.XER) != want_r:
                bad.append('idea 124: %s writes xer %s reads %s' % (mn, bool(w & rl.XER), bool(r & rl.XER)))
        if rl.reg_names(rl.XER) != ['xer'] or not (rl.CR_CTR_VOLATILE & rl.XER) or not (rl.EXIT_DEAD & rl.XER):
            bad.append('idea 124: xer is not bit 201 / volatile / dead at a pointer-entered exit')
        ok_tree = {0x82000000: (None, ['	// srawi r11,r10,2', '	// addze r11,r11', '	// cmpwi cr6,r11,0', '	// blr']),
                   0x82000010: (None, ['	// lwz r6,284(r4)', '	// mtcr r5', '	// mtxer r6', '	// mtctr r7',
                                       '	// ld r1,32(r4)', '	// blr', '	// cmpwi cr6,r3,0'])}
        if rl.xer_so_constant(ok_tree)[0] is not True:
            bad.append('idea 124: a tree with only a returning mtxer refused: %s' % (rl.xer_so_constant(ok_tree),))
        for lines, what in ((['	// addo r3,r3,r4', '	// blr'], 'an overflow form'),
                            (['	// mtxer r6', '	// cmpwi cr6,r3,0', '	// blr'], 'a compare after mtxer'),
                            (['	// mtxer r6', '	// bl 0x82000000', '	// blr'], 'a call after mtxer'),
                            (['	// mtspr 1,r6', '	// add. r3,r3,r4', '	// blr'], 'mtspr xer then a record form')):
            if rl.xer_so_constant({0x82000020: (None, lines)})[0] is not False:
                bad.append('idea 124: %s accepted' % what)
        src_l = open(os.path.join(os.path.dirname(rl.__file__), 'localize_native.py'), encoding='utf-8').read()
        if "if reg == 'xer' and XER_LIVE and reg_liveness().get('xer'):" not in src_l:
            bad.append('idea 124: localize_native gives xer no bit')
    # game-code idea 126's check: the left / right loads and the listed vector forms write their destination whole;
    # setjmp reads r3, longjmp r3 and r4 (the snapshot is a host copy)
    for mn, ops, want_r in (('lvlx', 'v13,0,r30', {'r30'}), ('lvrx', 'v0,r31,r9', {'r31', 'r9'}),
                            ('vmrghw', 'v13,v12,v11', {'v12', 'v11'}), ('vmrghw', 'v13,v12,v13', {'v12', 'v13'}),
                            ('vslh', 'v9,v9,v12', {'v9', 'v12'}), ('vrlimi128', 'v13,v12,4,3', {'v12', 'v13'})):
        w, r = rl.defuse_rfv(mn, ops)
        if set(rl.reg_names(r)) != want_r or not set(rl.reg_names(w)) & {'v13', 'v0', 'v9'}:
            bad.append('idea 126 check: %s %s writes %s reads %s' % (mn, ops, rl.reg_names(w), rl.reg_names(r)))
    if rl.JMP_ARGS and (rl._ns['SETJMP_USE'] != rl.R(3) or rl._ns['LONGJMP_USE'] != rl.R(3) | rl.R(4)):
        bad.append('idea 126 check: setjmp / longjmp read more than their arguments')
    if 'node.use = SETJMP_USE' not in rl._SRC or 'node.use = LONGJMP_USE' not in rl._SRC:
        bad.append('idea 126 check: the jmp rule was not patched into parse_function')
    # game-code idea 129: the exit bound's margin (r4, f2-f4, v2-v4) is checked against the indirect sites' after-sets
    if rl.EXIT_ABI and sorted(rl.reg_names(rl.EXIT_MARGIN)) != sorted(['r4', 'f2', 'f3', 'f4', 'v2', 'v3', 'v4']):
        bad.append('idea 129: the margin is %s' % rl.reg_names(rl.EXIT_MARGIN))
    if rl.EXIT_MARGIN & rl.EXIT_DEAD or rl.EXIT_MARGIN & (rl.R(3) | rl.F(1) | rl.V(1)):
        bad.append('idea 129: the margin overlaps the bound or holds a result register')
    if "bad = exit_dead & EXIT_MARGIN & read_after" not in open(rl.__file__, encoding='utf-8').read():
        bad.append('idea 129: the margin is no longer checked')
    # game-code idea 130: only a service trap (type 20 / 26) reads r3 / r4; a divide-by-zero check reads its operand
    if rl.TRAP_TYPES:
        for base_, ops_, want in (('twllei', 'r10,0', ['r10']), ('twlgei', 'r9,-1', ['r9']),
                                  ('twi', '31,r0,20', ['r3', 'r4']), ('twi', '31,r0,22', []),
                                  ('tw', '4,r3,r5', ['r3', 'r4', 'r5'])):
            got = sorted(rl.reg_names(rl.defuse_rfv(base_, ops_)[1]))
            if got != sorted(want):
                bad.append('idea 130: %s %s reads %s' % (base_, ops_, got))
        if rl.trap_line_use('if (c) ppc_trap(ctx, base, 0);') or not rl.trap_line_use('ppc_trap(ctx, base, 26);'):
            bad.append('idea 130: the generated-line rule')
        if 'trap_line_use(line)' not in rl._NEW_INDIRECT:
            bad.append('idea 130: parse_function does not use the line rule')
    # game-code idea 133: host-source names take the exit bound; a hooked callee with known hook reads takes its
    # plain call sites' after-sets (not everything); copies stay strict
    src133 = open(rl.__file__, encoding='utf-8').read()
    for needle in ("r.startswith('named in app/src/')", "if not known and hook_exit(callee) is None:",
                   "live_out[node.call[0]] | (ALL & ~exit_dead) | hm)",
                   "all(r in POINTER_REASONS for r in taken.get(addr, ()))}  # (strict"):
        if needle not in src133:
            bad.append('idea 133: lost %r' % needle)
    # game-code idea 100: app/overrides.toml's functions are entered through a pointer (the exit bound)
    src = open(rl.__file__, encoding='utf-8').read()
    if "'named in app/overrides.toml', 'named in app/renut_config.toml'" not in src or 'RENUT_LIVENESS_OVERRIDES_POINTER' not in src:
        bad.append('idea 100: app/overrides.toml is not a pointer reason')
    if bad:
        sys.exit('FAIL:\n  ' + '\n  '.join(bad))
    print('liveness_cr_ctr_test: OK (%d forms)' % len(CASES))


if __name__ == '__main__':
    main()
