#!/usr/bin/env python3
"""renut-ultimate (2026-12-09, game-code idea 8): tools/store_cards.py's frame pointers. A local register written once,
as r1 (plus a constant), before its function's first label, and never named without a field, makes the stores through
it stack stores (no card); anything else keeps the cards.
  python tools/tests/store_cards_frame_pointer_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import store_cards as sc  # noqa: E402

failures = 0


def run(text):
    lines = text.split('\n')
    sc._frame = sc.frame_pointers(lines)
    counts = {k: 0 for k in ('REX_STORE_D', 'REX_STORE', 'REX_STVLX', 'REX_STVRX', 'REX_MM_STORE', 'BANJO_HOT',
                             'vector', 'dcbz', 'cas', 'stack')}
    return '\n'.join(sc.apply_line(lines, k, counts) for k in range(len(lines)))


def check(name, text, carded, plain):
    global failures
    out = run(text)
    for s in carded:
        if s + '_C(' not in out:
            failures += 1
            print('FAIL (%s): expected a card on %s' % (name, s))
    for s in plain:
        if s + '_C(' in out:
            failures += 1
            print('FAIL (%s): expected no card on %s' % (name, s))


HEAD = 'DEFINE_REX_FUNC(sub_82000000) {\n\tPPCRegister r30{};\n\tPPCRegister r31{};\n'

# the prologue's frame pointer: no card after its write; a comment naming it does not count
check('prologue', HEAD +
      '\t// addi r31,r1,-224\n\tr31.s64 = r1l.s64 + -224;\n\tREX_STORE_D_U32(r31.u32, 8, r30.u32);\n'
      'loc_82000010:\n\tREX_STORE_D_U64(r31.u32, 16, r30.u64);\n\tif (cr6.eq) goto loc_82000010;\n}\n',
      [], ['REX_STORE_D_U32', 'REX_STORE_D_U64'])
# the copies' names (l_r1), mr r31,r1, and an ea from it
check('copy', 'static void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, S& s) {\n'
      '\tPPCRegister r31{};\n\tr31.u64 = l_r1.u64;\nloc_1:\n\tBANJO_HOT_STORE_D_U32(r31.u32, 4, x);\n'
      '\tea = (r31.u32 + 16) & ~0xF;\n\tREX_STORE_U32(ea, y);\n}\n',
      [], ['BANJO_HOT_STORE_D_U32', 'REX_STORE_U32'])
# written after the first label: not known
check('after label', HEAD + 'loc_1:\n\tr31.s64 = r1l.s64 + -224;\n\tREX_STORE_D_U32(r31.u32, 8, r30.u32);\n}\n',
      ['REX_STORE_D_U32'], [])
# written twice
check('two writes', HEAD + '\tr31.s64 = r1l.s64 + -224;\nloc_1:\n\tREX_STORE_D_U32(r31.u32, 8, r30.u32);\n'
      '\tr31.u64 = REX_LOAD_D_U32(r30.u32, 0);\n}\n', ['REX_STORE_D_U32'], [])
# a compound write and an increment
check('compound', HEAD + '\tr31.s64 = r1l.s64 + -224;\n\tr31.u64 += 4;\n\tREX_STORE_D_U32(r31.u32, 8, r30.u32);\n}\n',
      ['REX_STORE_D_U32'], [])
check('indexed', HEAD + '\tr31.s64 = r1l.s64 + -224;\n\tr31.u8[0] = 1;\n\tREX_STORE_D_U32(r31.u32, 8, r30.u32);\n}\n',
      ['REX_STORE_D_U32'], [])
# handed on by reference (a closure member)
check('reference', HEAD + '\tr31.s64 = r1l.s64 + -224;\n\tf_sub_82000100(ctx, base, s, r31);\n'
      '\tREX_STORE_D_U32(r31.u32, 8, r30.u32);\n}\n', ['REX_STORE_D_U32'], [])
# a store before the write keeps its card (r31 is still the caller's value there)
check('before', HEAD + '\tREX_STORE_D_U16(r31.u32, 8, r30.u32);\n\tr31.s64 = r1l.s64 + -224;\n'
      '\tREX_STORE_D_U32(r31.u32, 8, r30.u32);\n}\n', ['REX_STORE_D_U16'], ['REX_STORE_D_U32'])
# set from another register: not the stack
check('other', HEAD + '\tr31.s64 = r30.s64 + -224;\n\tREX_STORE_D_U32(r31.u32, 8, r30.u32);\n}\n',
      ['REX_STORE_D_U32'], [])
# one function's frame pointer does not reach the next function
check('next function', HEAD + '\tr31.s64 = r1l.s64 + -224;\n}\n' +
      'DEFINE_REX_FUNC(sub_82000100) {\n\tPPCRegister r31{};\n\tREX_STORE_D_U32(r31.u32, 8, x);\n}\n',
      ['REX_STORE_D_U32'], [])
# game-code idea 13: a save helper's vector store through r11 + r12 is the caller's stack; the same store elsewhere is not
VEC_STORE = ('\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), '
             'REX_BSWAP128(simde_mm_load_si128((simde__m128i*)l_v123.u8)));\n')


def vec_carded(text):
    lines = text.split('\n')
    sc._frame = sc.frame_pointers(lines)
    sc._save_helper = sc.save_helper_lines(lines) if sc.SAVE_HELPERS else set()
    counts = {k: 0 for k in ('REX_STORE_D', 'REX_STORE', 'REX_STVLX', 'REX_STVRX', 'REX_MM_STORE', 'BANJO_HOT',
                             'vector', 'dcbz', 'cas', 'stack')}
    out = '\n'.join(sc.apply_line(lines, k, counts) for k in range(len(lines)))
    return 'REX_CARD(ea), simde_mm_store_si128' in out


HELPER = ('template <class S>\n[[gnu::always_inline]] static inline void f___savevmx_123(PPCContext& __restrict ctx, '
          'uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_r11, PPCRegister& l_r12) {\n'
          '\tl_r11.s64 = -80;\n\tea = (l_r11.u32 + l_r12.u32) & ~0xF;\n' + VEC_STORE + '}\n')
OTHER = ('template <class S>\nstatic void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, '
         '[[maybe_unused]] S& s) {\n\tl_r11.s64 = -80;\n\tea = (l_r11.u32 + l_r12.u32) & ~0xF;\n' + VEC_STORE + '}\n')
GEN = 'DEFINE_REX_FUNC(__savevmx_64) {\n\tuint32_t ea{};\n\tea = (r11.u32 + r12.u32) & ~0xF;\n' + VEC_STORE + '}\n'
for name, text, want in (('save helper member', HELPER, False), ('generated save helper', GEN, False),
                         ('other function', OTHER, True)):
    if vec_carded(text) != want:
        failures += 1
        print('FAIL (%s): expected %s card' % (name, 'a' if want else 'no'))
sc.SAVE_HELPERS = False
if not vec_carded(HELPER):
    failures += 1
    print('FAIL (save helper, RENUT_CARDS_SAVE_HELPERS=0): expected a card')
sc.SAVE_HELPERS = True

# the switch
sc.FRAME_POINTERS = False
check('off', HEAD + '\tr31.s64 = r1l.s64 + -224;\n\tREX_STORE_D_U32(r31.u32, 8, r30.u32);\n}\n',
      ['REX_STORE_D_U32'], [])

print('store_cards_frame_pointer_test: %s' % ('OK' if failures == 0 else '%d FAILED' % failures))
sys.exit(1 if failures else 0)
