"""Batch 9, ideas 5701 to 5703 and 5705 to 5707 (tools/reg_liveness.py) and 5700 (tools/direct_calls.py): what reads no register, what does not
come back, and which lists replace no function. Small functions made by hand, through the tools' own passes.

    python tools/tests/liveness_more_facts_test.py
"""
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import direct_calls as dc  # noqa: E402
import leaf_dead_stores as lds  # noqa: E402
import reg_liveness as rl  # noqa: E402

R, CR = rl.R, rl.CR
bad = []


def check(name, got, want):
    if got != want:
        bad.append('%s: %s, not %s' % (name, got if isinstance(got, (set, dict, bool)) else rl.reg_names(got),
                                       want if isinstance(want, (set, dict, bool)) else rl.reg_names(want)))


def lines(text):
    """'mnemonic operands [| statement]' a line; a label ends with ':'"""
    out = []
    for l in text.strip().split('\n'):
        l = l.strip()
        if l.endswith(':'):
            out.append(l)
            continue
        guest, _, code = l.partition('|')
        out.append('\t// ' + guest.strip())
        if code:
            out.append('\t' + code.strip())
    return out


def comments_of(body):
    found = (lds.COMMENT.match(l) for l in body)
    return [(c.group(1).rstrip('.'), [o.strip() for o in c.group(2).split(',')]) for c in found if c]


def parse(text):
    body = lines(text)
    nodes = rl.parse_function(body)
    return nodes, comments_of(body)


def entry_reads(nodes):
    """the registers the function reads as they came in (no calls inside)"""
    state = rl.lds_forward(nodes)
    out = 0
    for n, s in zip(nodes, state):
        out |= n.use & s
    return out


def main():
    lds.MID_ASM_HOOKS = rl.parse_function.__globals__['MID_ASM_HOOKS'] = set()
    # 5702: a move of a register into itself; the record form and a move of another register stay reads
    check('mr r8,r8', entry_reads(parse('mr r8,r8 | l;\nblr | return;')[0]), 0)
    check('or r8,r8,r8', entry_reads(parse('or r8,r8,r8 | l;\nblr | return;')[0]), 0)
    check('fmr f2,f2', entry_reads(parse('fmr f2,f2 | l;\nblr | return;')[0]), 0)
    check('mr. r8,r8', entry_reads(parse('mr. r8,r8 | l;\nblr | return;')[0]) & R(8), R(8))
    check('mr r8,r9', entry_reads(parse('mr r8,r9 | l;\nblr | return;')[0]), R(9))
    check('or r8,r8,r9', entry_reads(parse('or r8,r8,r9 | l;\nblr | return;')[0]), R(8) | R(9))
    # 5705: a trap that always fires; one with a condition reads
    check('twi 31', rl.defuse('twi', '31,r0,22')[1] & R(0), 0)
    check('twi 6', rl.defuse('twi', '6,r5,0')[1] & R(5), R(5))

    # 5706: one bit written; a bit read that was written just before; everything else a read
    def bits(text):
        nodes, com = parse(text)
        rl.narrow_cr_bits(nodes, com)
        return entry_reads(nodes) & rl.CR_ALL
    check('cror into cr1', bits('cmpw cr6,r3,r4 | l;\ncmpw r3,r5 | l;\ncror 4*cr1+eq,lt,4*cr6+eq | l;\ncrorc eq,4*cr1+eq,4*cr6+lt | l;\nbne 0x1 | if (!cr0.eq) goto loc_82000001;\n'
                                 'loc_82000001:\nblr | return;'), 0)
    check('another bit of cr1', bits('cmpw cr6,r3,r4 | l;\ncror 4*cr1+eq,4*cr6+lt,4*cr6+eq | l;\ncror 4*cr1+eq,4*cr1+lt,4*cr6+eq | l;\nblr | return;'), CR(1))
    check('the branch behind it reads the field', bits('cmpw cr6,r3,r4 | l;\ncror 4*cr1+eq,4*cr6+lt,4*cr6+eq | l;\nbne cr1,0x1 | if (!cr1.eq) goto loc_82000001;\nloc_82000001:\nblr | return;'), CR(1))
    check('written on one way only', bits('cmpw cr6,r3,r4 | l;\nbeq cr6,0x1 | if (cr6.eq) goto loc_82000001;\ncror 4*cr1+eq,4*cr6+lt,4*cr6+eq | l;\nloc_82000001:\n'
                                          'cror 4*cr6+eq,4*cr1+eq,4*cr6+eq | l;\nblr | return;'), CR(1))
    check('read before', bits('cror 4*cr6+eq,4*cr1+eq,4*cr1+lt | l;\nblr | return;'), CR(1))

    # 5703: the home stores of unnamed arguments, and what looks like them
    home = 'mflr r12 | l;\nstw r12,-8(r1) | l;\n%s\nblr | return;'
    run = ['std r%d,%d(r1) | l;' % (n, 16 + 8 * (n - 3)) for n in range(5, 11)]
    given = lambda t: sum(rl.unnamed_arguments(*parse(t)).values())
    check('unnamed arguments', given(home % '\n'.join(run)), sum(R(n) for n in range(5, 11)))
    check('one missing in the run', given(home % '\n'.join(run[:2] + run[3:])), 0)
    check('one written before', given(home % '\n'.join(['li r7,0 | l;'] + run)), 0)
    check('behind a lowered r1', given(home % '\n'.join(['stwu r1,-96(r1) | l;'] + run)), 0)
    check('another slot', given(home % '\n'.join(run[:-1] + ['std r10,80(r1) | l;'])), 0)

    # 5707: a throw: found by its record, not by its name; what is read behind it is not read; a call that comes back is
    base, img = 0x82000000, bytearray(0x200)
    struct.pack_into('>II', img, 0x100, 0xE06D7363, 1)
    struct.pack_into('>II', img, 0x120, 0xE06D7363, 0)          # (a record that may be continued)
    struct.pack_into('>II', img, 0x140, 0x406D1388, 1)          # (another exception)
    thrower = 'lis r11,-32256 | l;\naddi r4,r11,%d | l;\nbl 0x82000900 | __imp__sub_82000900(ctx, base);\nblr | return;'
    texts = {0x82000900: 'bl 0x829b1e2c | __imp__RtlRaiseException(ctx, base);\nblr | return;',
             0x82000400: thrower % 0x100, 0x82000500: thrower % 0x120, 0x82000600: thrower % 0x140}
    bodies = {a: ('', lines(t)) for a, t in texts.items()}
    gone = rl.throw_functions(bodies, bytes(img), base, comments_of)
    check('the functions that throw', gone, {0x82000400})
    user = ('cmplwi cr6,r4,8 | l;\nble cr6,0x1 | if (!cr6.gt) goto loc_82000001;\nbl 0x82000400 | __imp__sub_82000400(ctx, base);\nloc_82000001:\n'
            'rlwinm r3,r4,3,0,28 | l;\nblr | return;')
    parsed = {0x82000700: parse(user)[0], 0x82000800: parse('bl 0x82000400 | __imp__sub_82000400(ctx, base);\nblr | return;')[0],
              0x82000A00: parse('bl 0x82000800 | __imp__sub_82000800(ctx, base);\nmr r3,r4 | l;\nblr | return;')[0],
              0x82000B00: parse('bl 0x82000800 | sub_82000800(ctx, base);\nmr r3,r4 | l;\nblr | return;')[0]}
    none, cut = rl.cut_no_return(parsed, {0x82000400})
    check('they never come back', none, {0x82000400, 0x82000800, 0x82000A00})
    call = [n for n in parsed[0x82000700] if n.call][0]
    check('nothing behind the throw', call.succ == [] and not call.exit, True)
    check('the other way still reads r4', entry_reads(parsed[0x82000700]) & R(4), R(4))
    hooked = [n for n in parsed[0x82000B00] if n.call][0]
    check('a hookable name comes back', hooked.succ == [1], True)

    # 5700: the lists that only name functions, and a handler nobody registers
    src = lambda *p: os.path.join(ROOT, 'app', 'src', *p)
    check('prefetch_ahead.txt', dc.names_only(src('cpu', 'hot', 'prefetch_ahead.txt')), True)
    check('banjo_renut_shared.txt', dc.names_only(src('me', 'banjo_renut_shared.txt')), True)
    check('localized.txt', dc.names_only(src('cpu', 'hot', 'localized.txt')), False)
    check('a hook file', dc.names_only(src('cpu', 'banjo_hot_guest.cpp')), False)

    tool = open(os.path.join(ROOT, 'tools', 'reg_liveness.py'), encoding='utf-8').read()
    for key in ('EXTRA_HOOKS', 'SELF_MOVE', 'TRAP_ALWAYS', 'CR_BITS', 'NO_RETURN'):
        if "os.environ.get('RENUT_LIVENESS_%s', '1')" % key not in tool:
            bad.append('no switch %s' % key)
    if "os.environ.get('RENUT_LIVENESS_UNNAMED_ARGS', '0')" not in tool:
        bad.append('5703 is not off')
    for b in bad:
        print('FAIL:', b)
    print('liveness_more_facts_test: %s' % ('%d failures' % len(bad) if bad else 'OK'))
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
