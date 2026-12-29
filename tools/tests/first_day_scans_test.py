#!/usr/bin/env python3
"""Port 1274: tools/data_code_ptrs.py and tools/nonvolatile_clobber_scan.py on a made image and a made tree.
Run: python tools/tests/first_day_scans_test.py
"""
import os
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import data_code_ptrs as dcp  # noqa: E402
import nonvolatile_clobber_scan as ncs  # noqa: E402

BASE = 0x82000000
fails = 0


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


# --- the image: headers, .rdata at 0x400, .text at 0x1000, .reloc at 0x2000
image = bytearray(0x2100)
struct.pack_into('<I', image, 0x3C, 0x80)
struct.pack_into('<H', image, 0x80 + 6, 3)
struct.pack_into('<H', image, 0x80 + 20, 0)
for i, (name, va, size, flags) in enumerate(((b'.rdata', 0x400, 0x200, 0x40000040), (b'.text', 0x1000, 0x400, 0x60000020),
                                             (b'.reloc', 0x2000, 0x100, 0x42000040))):
    head = 0x80 + 24 + 40 * i
    image[head:head + len(name)] = name
    struct.pack_into('<II', image, head + 8, size, va)
    struct.pack_into('<I', image, head + 36, flags)


def word(offset, *values):
    struct.pack_into('>%dI' % len(values), image, offset, *values)


NOP, BLR, B = 0x60000000, 0x4E800020, 0x48000100
word(0x1000, *([NOP] * 0x100))
T = BASE + 0x1000
registered = {T, T + 0x100, T + 0x200, T + 0x300}
word(0x101C, B)          # a tail b, and the merged initializer at +0x20
word(0x113C, BLR)        # two case labels of the function at +0x100
word(0x114C, BLR)
word(0x121C, BLR)        # an __except target
word(0x131C, BLR)        # a state map's address
word(0x400, T, T + 0x20, 0)                                   # the initializer table: a registered one and the merged one
word(0x420, T + 0x140, T + 0x150)                             # a jump table
word(0x440, T + 0x204, T + 0x210, 1, T + 0x220)               # a scope table's entry
word(0x460, T + 0x304, 0xFFFFFFFF, T + 0x320, 0, T + 0x340, 1)  # a state map
word(0x4A0, T + 0x24)                                         # the middle of a function: nothing ends before it
word(0x2010, T + 0x20)                                        # .reloc is not data
hits, known = dcp.candidates(bytes(image), BASE, (0x1000, 0x400), dcp.code_sections(bytes(image)), registered)
check(hits.get(T + 0x20) == [BASE + 0x404] and T + 0x20 not in known, f'the merged initializer ({hits})')
check(known.get(T + 0x140) == 'table' and known.get(T + 0x150) == 'table', 'the case labels')
check(known.get(T + 0x220) == 'scope' and known.get(T + 0x320) == 'states', f'the exceptions\' tables ({known})')
check(set(hits) == {T + 0x20, T + 0x140, T + 0x150, T + 0x220, T + 0x320}, 'nothing else')

# --- the tree. The helper __savegprlr_14 at +0x380: std r14,-152(r1)
word(0x1380, 0xF9C1FF68)
SAVE = T + 0x380
helpers = ncs.save_helpers(bytes(image), BASE)
check(helpers.get(SAVE + 4 * 15) == sum(ncs.live.R(n) for n in range(29, 32)), 'the helper of r29 to r31')


def body(*code, local=()):
    return ('x.cpp', [f'\tPPCRegister {r}{{}};' for r in local] + [f'\t// {c}' if not c.startswith('=') else '\t' + c[1:] for c in code])


SETS, SAVES, HELPED, SHARED = T, T + 0x100, T + 0x200, T + 0x300
READER, WRITER, OTHER = T + 0x40, T + 0x50, T + 0x60
tree = {
    SETS: body('li r29,1', 'blr', local=('r29',)),
    SAVES: body('std r31,-8(r1)', 'stfd f31,-16(r1)', 'mr r31,r3', 'fmr f31,f1', 'ld r31,-8(r1)', 'blr', local=('r31', 'f31')),
    HELPED: body('mflr r12', f'bl 0x{SAVE + 4 * 15:08x}', 'mr r29,r3', 'mr r30,r4', 'b 0x82001000', local=('r29', 'r30')),
    SHARED: body('lwz r30,80(r31)', '=ctx.r30.u64 = REX_LOAD_D_U32(ctx.r31.u32, 80);', 'blr'),
    READER: body(f'bl 0x{SETS:08x}', 'cmpwi cr6,r29,0', f'bl 0x{SHARED:08x}', 'mr r3,r30', 'blr'),
    WRITER: body(f'bl 0x{SETS:08x}', 'li r29,0', 'mr r3,r29', 'blr'),
    OTHER: body(f'bl 0x{SAVES:08x}', 'mr r3,r31', f'bl 0x{HELPED:08x}', 'mr r3,r29', 'blr'),
}
rows, marked = ncs.scan(tree, helpers, set())
by = {a: (ncs.names(mask), readers) for a, mask, readers in rows}
check(by.get(SETS, ('',))[0] == 'r29', f'a function that sets r29 ({by})')
check(set(by[SETS][1]) == {READER}, 'its caller that reads it, not the one that writes it first')
check(SAVES not in by and HELPED not in by, 'saved by a store, by a helper')
check(SHARED not in by and marked == 1, 'one that shares its registers is only counted')
rows, marked = ncs.scan(tree, helpers, {SETS})
check(not [r for r in rows if r[0] == SETS] and marked == 2, 'and one the toml marks')
no_option = {a: (path, [line for line in lines if not line.startswith('\tPPCRegister')]) for a, (path, lines) in tree.items()}
check({r[0] for r in ncs.scan(no_option, helpers, set())[0]} >= {SETS, SHARED}, 'a tree without the option: all of them')

# --- the command lines
with tempfile.TemporaryDirectory() as folder:
    path = os.path.join(folder, 'image.bin')
    open(path, 'wb').write(image)
    open(os.path.join(folder, 'renut_init.cpp'), 'w').write(''.join('{ 0x%08X, x },\n' % a for a in sorted(registered)))
    open(os.path.join(folder, 'renut_recomp.0.cpp'), 'w').write(
        ''.join('DEFINE_REX_FUNC(sub_%08X) {\n%s\n}\n' % (a, '\n'.join(lines)) for a, (_, lines) in tree.items()))
    for tool, expect in (('data_code_ptrs.py', '0x%08X inside %08X' % (T + 0x20, T)),
                         ('nonvolatile_clobber_scan.py', 'sub_%08X writes r29 unsaved' % SETS)):
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', tool), '--image', path, '--gen', folder],
                           capture_output=True, text=True)
        check(r.returncode == 0 and r.stdout.startswith(expect), f'{tool}: {r.stdout[:200]} {r.stderr[-300:]}')

print('first_day_scans_test:', 'FAILED' if fails else 'ok')
sys.exit(1 if fails else 0)
