#!/usr/bin/env python3
"""Port 1043 (spongebob-nx F10, Street12-NX F7, sims3-nx F3 and F4; 2026-12-26): tools/guest_image.py and its users: a module's image whose PE
header keeps the linker's base, this image's entry point, XEX exports by ordinal, code at 88xxxxxx, a module's file names.
    python tools/tests/guest_image_test.py
"""
import os
import struct
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import direct_calls  # noqa: E402
import flush_mode_flow  # noqa: E402
import fp_env_files  # noqa: E402
import guest_image as gi  # noqa: E402
import leaf_dead_stores as lds  # noqa: E402
import miss_report  # noqa: E402
import ro_constants  # noqa: E402

bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


def pe_image(linker_base, load_base, entry, exports=()):
    """a loaded image: headers, .rdata at 1000h (with an export table), .text at 2000h"""
    im = bytearray(0x3000)
    im[:2] = b'MZ'
    struct.pack_into('<I', im, 0x3C, 0x80)
    im[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<H', im, 0x80 + 6, 2)           # sections
    struct.pack_into('<H', im, 0x80 + 20, 0xE0)       # the optional header's size
    struct.pack_into('<I', im, 0x80 + 24 + 16, entry)
    struct.pack_into('<I', im, 0x80 + 24 + 28, linker_base)
    table = 0x80 + 24 + 0xE0
    for i, (name, va, flags) in enumerate(((b'.rdata', 0x1000, 0x40000040), (b'.text', 0x2000, 0x60000020))):
        struct.pack_into('<8sIIIIIIHHI', im, table + 40 * i, name, 0x1000, va, 0x1000, va, 0, 0, 0, 0, flags)
    if exports:
        im[0x1100:0x110C] = gi.XEX_EXPORT_MAGIC
        struct.pack_into('>3I', im, 0x1120, load_base >> 16, len(exports), 1)
        struct.pack_into('>%dI' % len(exports), im, 0x112C, *exports)
    return bytes(im)


module = pe_image(0x88000000, 0x88200000, 0x2010, exports=(0x2020, 0, 0x2040))
check(gi.image_base(module) == 0x88000000 and gi.image_base(module, 0x88200000) == 0x88200000, "the generated header's base comes before the PE header's")
check(gi.image_base(pe_image(0x00400000, 0, 0)) == 0x82000000, "a PE header with the linker's 00400000: 82000000, as before (pgr3-nx)")
check(gi.entry_point(module, 0x88200000) == 0x88202010, 'the entry point at the load base')
check(gi.entry_point(b'\0' * 0x100) is None and gi.entry_point(pe_image(0x82000000, 0x82000000, 0)) is None, 'none without a PE header or an entry')
check(gi.xex_exports(module, 0x88200000) == [0x88202020, 0x88202040], 'the XEX exports, the empty ordinal left out')
check(gi.xex_exports(module) == [], 'not at another base')
cut = bytearray(module)
struct.pack_into('>I', cut, 0x1124, 0x4000)
check(gi.xex_exports(bytes(cut), 0x88200000) == [], 'a count that runs out of the image: no table')
check(ro_constants.read_only_ranges(module, 0x88200000) == ([(0x88201000, 0x88202000)], 0x88200000), 'ro_constants: .rdata at the load base')

with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, 'image.bin')
    open(path, 'wb').write(module)
    check(flush_mode_flow.addresses_in_image(path, {0x88202010, 0x88002010}, 0x88200000) == {0x88202010}, "flush_mode_flow: the module's entry point")

    def tree(name, entries):
        gen = os.path.join(d, name)
        os.makedirs(gen)
        open(os.path.join(gen, 'x_init.cpp'), 'w').write(''.join('  { 0x%08X, sub_%08X },\n' % (a, a) for a in entries))
        open(os.path.join(gen, 'x_pch.h'), 'w').write('#define REX_IMAGE_BASE 0x88200000ull\n#define REX_CODE_BASE 0x88202000ull\n#define REX_CODE_SIZE 0x1000ull\n')
        return gen

    import re
    text = '0x82001000 0x83001000 0x88202020 0x80000000'
    found = [re.findall(gi.code_address_re(tree('g%d' % i, e)), text) for i, e in enumerate(((0x82001000,), (0x82001000, 0x83001000), (0x88202020,)))]
    check(found == [['82001000'], ['82001000', '83001000'], text.replace('0x', '').split()], 'the addresses read follow the function table: %s' % found)
    check(direct_calls.code_address_re is gi.code_address_re and gi.gen_image_base(os.path.join(d, 'g2')) == 0x88200000, 'direct_calls asks it; the base of a folder')
    lds.ROOT = d  # no sources there
    taken = lds.address_taken(os.path.join(d, 'g2'), path, {0x88202010, 0x88202020, 0x88202040, 0x88202060}, {})
    check({a: sorted(r) for a, r in taken.items()} == {0x88202010: ['entry point'], 0x88202020: ['XEX export'], 0x88202040: ['XEX export']},
          'leaf_dead_stores: the entry point and the exports are entered from outside')

    fp_env_files.APP = d
    for folder in ('generated', 'generated/mod', 'copy'):
        os.makedirs(os.path.join(d, folder))
        open(os.path.join(d, folder, 'x_recomp.0.cpp'), 'w').write('ctx.fpscr.storeFromGuest(x);')
    check([fp_env_files.scan(os.path.join(d, f)) for f in ('generated', 'generated/mod', 'copy')] ==
          [['generated/x_recomp.0.cpp'], ['generated/mod/x_recomp.0.cpp'], ['generated/x_recomp.0.cpp']], "fp_env_files: a module's file with its folder")
    main, mod = os.path.join(d, 'generated'), os.path.join(d, 'generated', 'mod')
    check([miss_report.other_module(p, g) for p, g in (('C:\\a\\generated\\x_recomp.0.cpp', main), ('/a/generated/mod/x_recomp.0.cpp', main),
                                                       ('/a/generated/x_recomp.0.cpp', mod), ('/a/generated/mod/x_recomp.0.cpp', mod),
                                                       ('/a/generated/x_recomp.0.cpp', os.path.join(d, 'copy')))] ==
          [False, True, True, False, False], "miss_report: another module's lines are left out")
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
